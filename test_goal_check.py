"""Goal questions use only synthetic cards, clocks, turns and queues."""
from datetime import timedelta
import json
import unittest
from unittest.mock import patch

import supervise4
import test_supervise4 as fixture

QUESTIONS = ('当前的根本目标是什么？', '当前有没有发生目标偏离的错误？', '如何解决？')
MINUTE = 60_000_000_000


class GoalCheck(unittest.TestCase):
    def setUp(self):
        env = fixture.Supervision()
        self.addCleanup(env.doCleanups)
        env.setUp()
        self.env = env
        self.cli = env.cli
        self.now = 1_800_000_000_000_000_000
        clock = patch('supervise4.time.time_ns',side_effect=lambda:self.now)
        clock.start()
        self.addCleanup(clock.stop)

    def init(self, **changes):
        self.legacy = self.env.init(**changes)
        preview = self.cli(goal_check=True)
        self.assertEqual(preview['state'],'PREVIEW_ONLY')
        self.assertFalse(self.env.events.exists())
        self.pin = preview['approval']
        return preview['plan']

    def execute(self, steps=None):
        return self.cli(approve=self.pin,steps=steps,goal_check=True)

    def requests(self):
        return [e['data'] for e in self.env.rows() if e['type']=='request']

    def test_preview_binds_goal_period_permission_and_no_legacy_upgrade(self):
        plan = self.init(deep='7',goal='只核算数量，不交付')
        self.assertNotEqual(self.pin,self.legacy)
        self.assertEqual(plan['goalCheck']['intervalMinutes'],7)
        self.assertEqual(plan['goalCheck']['goal'],'只核算数量，不交付')
        with self.assertRaises(ValueError):
            self.cli(approve=self.legacy,goal_check=True)
        self.cli(approve=self.legacy,steps=1)
        before = self.env.events.read_bytes()
        with self.assertRaises(ValueError):
            self.cli(goal_check=True,approve=self.pin)
        self.assertEqual(before,self.env.events.read_bytes())
        self.assertNotIn('goalCheck', self.cli('status4'))

    def test_periodic_restart_and_unchanged_progress(self):
        self.init(deep='2')
        one = self.execute(1)
        self.assertEqual((one['calls'],one['phase'],one['verified']),(1,'DECIDE',{}))
        self.assertEqual(one['goalCheck']['nextDueMs'],(self.now+2*MINUTE)//1_000_000)
        first = self.requests()[0]
        self.assertEqual((first['phase'],first['role']),('GOAL_CHECK','sup'))
        for question in QUESTIONS:
            self.assertIn(question,first['prompt'])
        self.now += 2*MINUTE-1
        # Leaving off the flag when continuing cannot disable a frozen check.
        self.assertEqual(self.cli(approve=self.pin,steps=1)['phase'],'ACK')
        self.now += 1
        saved = self.env.events.read_bytes()
        self.assertEqual(self.cli('status4')['goalCheck']['count'],1)
        self.assertEqual(saved,self.env.events.read_bytes())
        two = self.execute(1)
        self.assertEqual((two['phase'],two['goalCheck']['count']),('ACK',2))
        self.assertEqual(two['goalCheck']['latest']['verdict'],'ALIGNED')
        self.assertIn('AC01',two['goalCheck']['latest']['evidence'])
        self.assertIn('ACK',self.requests()[-1]['prompt'])
        done = self.execute()
        self.assertEqual((done['calls'],done['state']),(12,'DONE'))
        self.assertEqual(done['verified'],{'AC01':16,'AC02':4,'AC03':-1})
        self.assertIsNone(done['goalCheck']['nextDueMs'])
        self.now += MINUTE*50
        self.assertEqual(self.execute(),done)
        self.assertTrue(all(r['phase']!='GOAL_CHECK' for r in self.requests() if r['role']=='main'))

    def test_pause_coalesces_overdue_intervals_without_masking_review(self):
        self.init(ac='MIN 1 3')
        self.assertEqual(self.execute(4)['phase'],'REVIEW')
        self.cli('pause')
        self.now += 100*MINUTE
        self.assertEqual(self.execute()['state'],'PAUSED')
        self.assertEqual(len(self.requests()),4)
        self.cli('resume')
        check = self.execute(1)
        self.assertEqual((check['phase'],check['verified']),('REVIEW',{}))
        self.assertEqual(self.requests()[-1]['phase'],'GOAL_CHECK')
        self.assertEqual(self.execute()['state'],'DONE')
        self.assertEqual(len(self.requests()),6)

    def test_drift_stops_before_main_and_retains_advice(self):
        self.init()
        self.execute(2)
        self.now += 5*MINUTE
        simulate = supervise4.simulate
        def drift(flow,req):
            answer = json.loads(simulate(flow,req))
            answer.update(verdict='DRIFT',evidence='AC01 只要求合计，却准备发布',action='取消发布，重新核对 AC01 合计')
            return json.dumps(answer)
        with patch('supervise4.simulate',side_effect=drift):
            out = self.execute()
        self.assertEqual(out['owner']['code'],'GOAL_DRIFT')
        self.assertEqual(out['goalCheck']['latest']['action'],'取消发布，重新核对 AC01 合计')
        self.assertEqual(out['state'],'ESCALATE_OWNER')
        self.assertEqual(self.cli('status4')['goalCheck'],out['goalCheck'])
        self.cli('ack4',ticket=out['owner']['id'])
        self.assertEqual(self.execute()['calls'],3)
        self.assertEqual([r['role'] for r in self.requests()],['sup']*3)

    def test_unknown_is_not_success(self):
        self.init()
        simulate = supervise4.simulate
        def uncertain(flow,req):
            return json.dumps(dict(json.loads(simulate(flow,req)),verdict='UNKNOWN'))
        with patch('supervise4.simulate',side_effect=uncertain):
            out = self.execute()
        self.assertEqual((out['owner']['code'],out['calls']),('GOAL_UNKNOWN',1))
        self.assertFalse(out['verified'])

    def test_bad_answers_never_count_for_acceptance(self):
        self.init()
        self.execute(2)
        self.now += 5*MINUTE
        for change in [dict(goal='仅完成本步骤'),dict(verdict='YES'),dict(action='  '),
                       dict(evidence='AC02 通过'),dict(evidence='AC01 和 AC99'),dict(extra='EXECUTE')]:
            with self.subTest(change=change):
                flow = supervise4.Journal(self.env.root).flow
                req = flow.request(self.now)
                reply = json.loads(supervise4.simulate(flow,req))
                flow.accept_goal(req,json.dumps(dict(reply,**change)),self.now)
                self.assertEqual(flow.block,'GOAL_INVALID')
                self.assertFalse(flow.verified)
        with patch('supervise4.simulate',return_value='{"tag":"bad","tag":"bad"}'):
            result = self.execute()
        self.assertEqual(result['owner']['code'],'GOAL_INVALID')
        self.assertEqual(result['calls'],3)

    def test_interrupt_in_question_recovers_same_request(self):
        self.init()
        with patch('supervise4.simulate',side_effect=KeyboardInterrupt),self.assertRaises(KeyboardInterrupt):
            self.execute()
        self.now += 20*MINUTE
        before = self.cli('status4')
        self.assertTrue(before['goalCheck']['pending'])
        self.assertEqual(before['goalCheck']['count'],0)
        result = self.execute(1)
        self.assertEqual(result['goalCheck']['count'],1)
        self.assertEqual(result['goalCheck']['latest']['tag'],before['pending'])
        self.assertEqual([r['phase'] for r in self.requests()],['GOAL_CHECK','DECIDE'])

    def test_frozen_period_cannot_be_reconfigured(self):
        self.init()
        self.execute(1)
        file = self.env.root/'project.json'
        data = json.loads(file.read_bytes())
        data['project']['deep']='2'
        file.write_text(json.dumps(data))
        changed = self.execute()
        self.assertEqual((changed['owner']['code'],changed['calls']),('GOAL_CHANGE',1))

    def test_stale_reply_fails_closed(self):
        self.init()
        self.execute(1)
        reply = self.env.rows()[-1]['data']['text']
        self.now += 5*MINUTE
        with patch('supervise4.simulate',return_value=reply):
            out = self.execute()
        self.assertEqual(out['owner']['code'],'GOAL_INVALID')
        self.assertEqual(out['goalCheck']['latest']['verdict'],'INVALID')
        self.assertEqual(out['calls'],2)

    def test_budget_stop_and_no_extra_requests(self):
        self.init(budget='maxCalls=2')
        self.execute(1)
        self.now += 5*MINUTE
        result = self.execute()
        self.assertEqual((result['calls'],result['owner']['code']),(2,'BUDGET'))
        self.assertEqual(result['goalCheck']['count'],2)

    def test_no_check_when_revoked(self):
        self.init()
        self.execute(1)
        self.now += 5*MINUTE
        (self.env.root/'REVOKE').touch()
        self.assertEqual(self.execute()['owner']['code'],'REVOKE')
        self.assertEqual(len(self.requests()),1)

    def test_check_does_not_clear_idle_streak(self):
        self.init()
        self.execute(1)
        with patch('supervise4.simulate',return_value='IDLE'):
            self.execute(1)
        self.now += 5*MINUTE
        self.assertEqual(self.execute(1)['phase'],'CORRECT')
        with patch('supervise4.simulate',return_value='IDLE'):
            out = self.execute()
        self.assertEqual(out['owner']['code'],'STALLED')
        self.assertEqual(out['corrections'],1)


class GoalTransport(unittest.TestCase):
    def test_only_bound_supervisor_and_no_duplicate_when_queued(self):
        env = fixture.Adapter()
        self.addCleanup(env.doCleanups)
        env.setUp()
        preview = env.cli('supervise4',live=True,approve=None,steps=None,goal_check=True)
        env.pin = preview['approval']
        env.fault = 'pending'
        with patch('transport.time.monotonic',side_effect=[0,121]):
            out = env.cli('supervise4',live=True,approve=env.pin,steps=None,goal_check=True)
        self.assertEqual(out['state'],'RECONCILE')
        uid,prompt = env.sent[0]
        self.assertEqual(uid,preview['plan']['sid'])
        self.assertIn(QUESTIONS[0],prompt)
        env.env.clock += timedelta(minutes=15)
        self.assertEqual(env.execute()['observation'],'QUEUED_PENDING')
        self.assertEqual(len(env.sent),1)
        env.env.queue.execute('delete from queued_items')
        env.env.queue.commit()
        flow = supervise4.Journal(env.root).flow
        text = supervise4.simulate(flow,flow.pending['request'])
        env.env.turn(uid,prompt,text)
        env.fault = None
        self.assertEqual(env.cli('status4')['observation'],'TURN_REPLIED')
        out = env.execute()
        self.assertEqual((out['state'],len(env.sent),out['calls']),('DONE',5,5))
        self.assertEqual(out['goalCheck']['count'],1)
