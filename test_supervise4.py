"""Alpha 4 offline and fault-injected trials. Never start real agents."""
import argparse
import json
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

import osas


EXAMPLE = Path(__file__).resolve().with_name('example4.json')


def setup_card(root, **changes):
    data = json.loads(EXAMPLE.read_bytes())
    p = data['project']
    p.update(changes)
    data['seal'] = osas.digest(json.dumps(list(p.items()),ensure_ascii=False,separators=(',',':')))
    file = root.parent/'input.json'
    file.write_text(json.dumps(data))
    return osas.run(argparse.Namespace(command='start', dir=str(root), file=file))


class Supervision(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name).resolve()/'.osas'
        self.events = self.root/'alpha4/events.jsonl'
        self.no_send = patch('subprocess.run',side_effect=AssertionError('external call'))
        self.no_send.start()
        self.addCleanup(self.no_send.stop)

    def cli(self, command='supervise4', approve=None, steps=None, live=False, **kw):
        return osas.run(argparse.Namespace(command=command,dir=str(self.root),approve=approve,
                                           steps=steps,live=live,**kw))

    def init(self, **changes):
        setup_card(self.root,**changes)
        preview = self.cli()
        self.assertEqual(preview['state'],'PREVIEW_ONLY')
        self.assertFalse(self.events.parent.exists())
        return preview['approval']

    def rows(self):
        return list(map(json.loads,self.events.read_bytes().splitlines()))

    def test_three_tasks_restart_and_no_replay(self):
        pin = self.init()
        with self.assertRaises(ValueError):
            self.cli(approve='wrong')
        self.assertFalse(self.events.parent.exists())
        one = self.cli(approve=pin,steps=3)
        self.assertEqual((one['state'],one['calls'],one['verified']),('CHECKPOINT',3,{}))
        two = self.cli(approve=pin,steps=1)
        self.assertEqual(two['verified'],{'AC01':16})
        final = self.cli(approve=pin)
        self.assertEqual((final['mode'],final['state'],final['calls']),('SIMULATION','DONE',10))
        self.assertEqual(final['verified'],{'AC01':16,'AC02':4,'AC03':-1})
        self.assertEqual(final['unattended'],'NOT_ASSESSED')
        saved = self.events.read_bytes()
        self.assertEqual(self.cli('status4')['state'],'DONE')
        self.assertEqual(self.cli(approve=pin)['calls'],10)
        self.assertEqual(self.events.read_bytes(),saved)
        with self.assertRaises(ValueError):
            self.cli(approve=pin,live=True)
        with self.assertRaises(ValueError):
            self.cli('bootstrap',confirm=None)

    def test_pause_resume_stop(self):
        pin = self.init(ac='MIN -3 8')
        self.cli(approve=pin,steps=2)
        self.cli('pause')
        saved = self.events.read_bytes()
        self.assertEqual(self.cli(approve=pin)['state'],'PAUSED')
        self.assertEqual(self.events.read_bytes(),saved)
        self.cli('resume')
        self.assertEqual(self.cli(approve=pin,steps=1)['calls'],3)
        (self.root/'STOP').touch()
        self.assertEqual(self.cli(approve=pin)['state'],'STOP')
        self.assertEqual(self.cli('status4')['calls'],3)

    def test_persistent_budget_and_owner_receipt(self):
        pin = self.init(budget='maxCalls=4')
        self.cli(approve=pin,steps=3)
        out = self.cli(approve=pin)
        self.assertEqual((out['state'],out['calls']),('ESCALATE_OWNER',4))
        ticket = out['owner']
        self.assertEqual(ticket['reason'],'BUDGET_OR_RESOURCE_CHANGE')
        self.assertTrue(ticket['blocker'] and ticket['reopen'])
        self.assertFalse(ticket['acknowledged'])
        with self.assertRaises(ValueError):
            self.cli('ack4',ticket='wrong')
        self.assertTrue(self.cli('ack4',ticket=ticket['id'])['owner']['acknowledged'])
        saved = self.events.read_bytes()
        self.cli('ack4',ticket=ticket['id'])
        self.assertEqual(self.cli(approve=pin)['calls'],4)
        self.assertEqual(self.events.read_bytes(),saved)

    def test_goal_drift_latches_before_next_request(self):
        pin = self.init()
        self.cli(approve=pin,steps=1)
        goal = self.root/'GOAL.md'
        saved = goal.read_bytes()
        goal.write_text('wrong')
        self.assertEqual(self.cli(approve=pin)['owner']['reason'],'GOAL_CHANGE')
        goal.write_bytes(saved)
        self.assertEqual(self.cli(approve=pin)['calls'],1)

    def test_revoke(self):
        pin = self.init()
        self.cli(approve=pin,steps=2)
        (self.root/'REVOKE').touch()
        result = self.cli(approve=pin)
        self.assertEqual(result['owner']['reason'],'AUTHORIZATION_REQUIRED')
        self.assertEqual(result['calls'],2)

    def test_invalid_card(self):
        setup_card(self.root,ac='SUM 1 2\nEXEC echo BAD')
        with self.assertRaises(ValueError):
            self.cli()

    def test_manual_owner_boundary(self):
        pin = self.init(ac='MIN 4 2\nOWNER')
        out = self.cli(approve=pin)
        self.assertEqual(out['verified'],{'AC01':2})
        self.assertEqual(out['owner']['reason'],'AUTHORIZATION_REQUIRED')
        self.assertEqual(out['remaining'],['AC02'])

    def test_corrupt_history_never_restarts(self):
        pin = self.init()
        self.cli(approve=pin,steps=3)
        with self.events.open('ab') as f:
            f.write(b'{')
        saved = self.events.read_bytes()
        with self.assertRaises(ValueError):
            self.cli(approve=pin)
        self.assertEqual(self.events.read_bytes(),saved)

    def test_idle_once_then_correct(self):
        import supervise4
        pin = self.init(ac='SUM 1 2')
        real = supervise4.simulate
        def answer(flow,req):
            return 'IDLE' if req['n']==1 else real(flow,req)
        with patch('supervise4.simulate',side_effect=answer):
            first = self.cli(approve=pin,steps=1)
            self.assertEqual((first['phase'],first['corrections']),('CORRECT',1))
            result = self.cli(approve=pin)
            self.assertEqual((result['state'],result['calls']),('DONE',5))

    def test_two_idle_no_main_dispatch(self):
        pin = self.init()
        with patch('supervise4.simulate',side_effect=['ESCALATE_OWNER','IDLE']):
            self.cli(approve=pin,steps=1)
            out = self.cli(approve=pin)
        self.assertEqual(out['owner']['code'],'STALLED')
        self.assertEqual([e['data']['role'] for e in self.rows() if e['type']=='request'],['sup','sup'])
        self.assertEqual(out['owner'],self.cli(approve=pin)['owner'])

    def test_no_accept_on_bad_review(self):
        pin = self.init(ac='SUM 3 -3')
        self.cli(approve=pin,steps=3)
        with patch('supervise4.simulate',return_value='DONE old'):
            out = self.cli(approve=pin)
        self.assertEqual(out['owner']['code'],'MISMATCH')
        self.assertFalse(out['verified'])

    def test_bad_result_is_not_progress(self):
        pin = self.init(ac='COUNT 100 100')
        self.cli(approve=pin,steps=2)
        import supervise4
        compute = supervise4.simulate
        def mismatch(flow,req):
            return compute(flow,req)[:-1]+'1'
        with patch('supervise4.simulate',side_effect=mismatch):
            out = self.cli(approve=pin)
        self.assertEqual((out['owner']['code'],out['calls'],out['verified']),('MISMATCH',3,{}))

    def test_status_is_read_only_during_writer(self):
        import supervise4
        pin = self.init()
        self.cli(approve=pin,steps=1)
        before = self.events.read_bytes()
        with supervise4.exclusive(self.root):
            self.assertEqual(self.cli('status4')['state'],'CHECKPOINT')
        self.assertEqual(self.events.read_bytes(),before)

    def test_symlink_ledger_refused(self):
        pin = self.init()
        self.cli(approve=pin,steps=1)
        aside = self.root.parent/'saved'
        self.events.rename(aside)
        self.events.symlink_to(aside)
        with self.assertRaises(ValueError):
            self.cli(approve=pin)

    def test_lock(self):
        import supervise4
        pin = self.init()
        with supervise4.exclusive(self.root):
            with self.assertRaisesRegex(ValueError,'WRITER_BUSY'):
                self.cli(approve=pin)
        self.assertFalse(self.events.exists())

    def test_simulated_crash_between_request_and_reply(self):
        pin = self.init(ac='SUM 3 -3')
        with patch('supervise4.simulate',side_effect=KeyboardInterrupt), self.assertRaises(KeyboardInterrupt):
            self.cli(approve=pin)
        self.assertEqual(self.cli('status4')['state'],'RECONCILE')
        self.assertEqual(self.cli(approve=pin)['calls'],4)
        self.assertEqual(len([e for e in self.rows() if e['type']=='request']),4)


class Adapter(unittest.TestCase):
    """Use actual transport and SQLite readers, but only a private fixture and fake CLI."""
    def setUp(self):
        import test_channel
        import test_reconcile
        def init(env):
            env.instance = setup_card(env.root,ac='SUM 17 -2')['instance']
        self.env = test_reconcile.Reconcile()
        self.addCleanup(self.env.doCleanups)
        with patch.object(test_channel.Channel,'initialize',init):
            self.env.setUp()
        self.root = self.env.root
        self.events = self.root/'alpha4/events.jsonl'
        self.cli = self.env.cli
        self.sent = []
        self.fault = None
        self.pin = self.cli('supervise4',live=True,approve=None,steps=None)['approval']
        self.replies = []
        for mock in (patch('transport.LocalPair.routes',return_value=self.env.routes),
                     patch('transport.cli',side_effect=self.send)):
            mock.start()
            self.addCleanup(mock.stop)

    def send(self,cmd,root,log,stdin=None):
        import uuid
        import subprocess
        queue = cmd[1]=='queue'
        uid = cmd[-3] if queue else cmd[-2]
        prompt = cmd[-1] if queue else stdin.decode()
        text = prompt.splitlines()[-1].replace(' N',' 15')
        self.sent.append((uid,prompt))
        self.assertEqual(root,self.root)
        self.assertEqual(len(self.sent),len(set(self.sent)))
        if self.fault=='stale' and len(self.sent)==2:
            text = 'ACK OLD'
        self.replies.append(text)
        if self.fault=='timeout':
            log('failure',reason='TIMEOUT_UNKNOWN')
            raise subprocess.TimeoutExpired(cmd,120)
        qid = str(uuid.uuid4())
        if self.fault=='pending':
            self.env.queue.execute('insert into queued_items values(?,?)',(qid,uid))
            self.env.queue.commit()
        elif self.fault=='active':
            self.env.turn(uid,prompt)
        else:
            self.env.turn(uid,prompt,text)
        if queue:
            return subprocess.CompletedProcess(cmd,0,f'Queued message {qid} for thread {uid}.'.encode(),b'')
        events = [dict(type='thread.started',thread_id=uid),dict(type='turn.started'),
                  dict(type='item.completed',item=dict(type='agent_message',text=text)),dict(type='turn.completed')]
        return subprocess.CompletedProcess(cmd,0,'\n'.join(map(json.dumps,events)).encode(),b'')

    def execute(self,steps=None):
        return self.cli('supervise4',live=True,approve=self.pin,steps=steps)

    def test_approved_pair_reuse(self):
        self.assertFalse(self.events.exists())
        with self.assertRaises(ValueError):
            self.cli('supervise4',live=False,approve=self.pin,steps=None)
        self.assertFalse(self.sent)
        self.assertEqual(self.execute(1)['phase'],'ACK')
        self.assertEqual(self.execute()['verified'],{'AC01':15})
        self.assertEqual(self.cli('status4')['state'],'DONE')
        self.assertEqual(self.execute()['state'],'DONE')
        self.assertEqual(len(self.sent),4)
        self.env.turn(self.sent[0][0],'unrelated','bad')
        self.assertNotEqual(self.cli('status4')['state'],'DONE')

    def test_stale_ack_stops(self):
        self.fault = 'stale'
        self.assertEqual(self.execute()['owner']['code'],'MISMATCH')
        self.assertEqual(self.execute()['calls'],2)
        self.assertEqual(len(self.sent),2)

    def test_no_blind_retry_on_timeout(self):
        self.fault = 'timeout'
        self.assertEqual(self.execute()['state'],'RECONCILE')
        self.assertEqual(self.execute()['observation'],'DELIVERY_UNKNOWN')
        self.assertEqual(len(self.sent),1)

    def test_pending_late_reply_and_resume(self):
        self.fault = 'pending'
        with patch('transport.time.monotonic',side_effect=[0,121]):
            self.assertEqual(self.execute()['state'],'RECONCILE')
        self.assertEqual(self.execute()['observation'],'QUEUED_PENDING')
        self.env.queue.execute('delete from queued_items')
        self.env.queue.commit()
        self.assertEqual(self.execute()['observation'],'DELIVERY_UNKNOWN')
        self.env.turn(*self.sent[0],self.replies[0])
        saved = self.events.read_bytes()
        self.assertEqual(self.cli('status4')['observation'],'TURN_REPLIED')
        self.assertEqual(self.events.read_bytes(),saved)
        self.fault = None
        self.assertEqual(self.execute()['state'],'DONE')
        self.assertEqual(len(self.sent),4)

    def test_busy_then_foreign_input(self):
        self.fault = 'active'
        with patch('transport.time.monotonic',side_effect=[0,121]):
            self.assertEqual(self.execute()['state'],'RECONCILE')
        self.assertEqual(self.execute()['observation'],'TURN_ACTIVE')
        self.env.event(self.sent[0][0],'response_item',type='message',role='user',content=[dict(text='wrong')])
        self.assertEqual(self.execute()['owner']['code'],'BINDING')
        self.assertEqual(len(self.sent),1)

    def test_wait_rechecks_then_accepts_late_reply(self):
        self.fault = 'pending'
        def deliver(seconds):
            self.assertEqual(seconds,1)
            self.env.queue.execute('delete from queued_items')
            self.env.queue.commit()
            self.env.turn(*self.sent[0],self.replies[0])
            self.fault = None
        with patch('transport.time.monotonic',side_effect=[0,121]):
            self.assertEqual(self.execute()['state'],'RECONCILE')
        with patch('supervise4.time.sleep',side_effect=deliver):
            result = self.cli('supervise4',live=True,approve=self.pin,steps=None,wait=2)
        self.assertEqual((result['state'],len(self.sent)),('DONE',4))

    def test_wait_stops_on_pause(self):
        self.fault = 'timeout'
        with patch('supervise4.time.sleep',side_effect=lambda _:self.cli('pause')):
            out = self.cli('supervise4',live=True,approve=self.pin,steps=None,wait=2)
        self.assertEqual((out['state'],out['failure']),('PAUSED','TIMEOUT_UNKNOWN'))
        self.assertEqual(len(self.sent),1)

    def test_removed_whole_event(self):
        self.execute(1)
        self.events.write_bytes(b''.join(self.events.read_bytes().splitlines(keepends=True)[:-1]))
        with self.assertRaisesRegex(ValueError,'LEDGER_TRUNCATED'):
            self.execute()
        self.assertEqual(len(self.sent),1)

    def test_guard_changed_role(self):
        self.execute(1)
        (self.root/'main.json').write_text('{}')
        self.assertEqual(self.execute()['owner']['code'],'BINDING')
        self.assertEqual(len(self.sent),1)

    def test_conflicting_cli_reply_not_recovered(self):
        self.execute(1)
        with patch('transport.response',return_value=(None,'ACK STALE')):
            out = self.execute()
        self.assertEqual(out['owner']['code'],'BINDING')
        self.assertEqual(self.execute()['state'],'ESCALATE_OWNER')
        self.assertEqual(len(self.sent),2)


    def test_journal_write_failure_not_retried(self):
        import supervise4
        append = supervise4.Journal.add
        def fail(journal,kind,data):
            if kind=='queued':
                raise OSError('disk full')
            append(journal,kind,data)
        with patch.object(supervise4.Journal,'add',fail), self.assertRaises(supervise4.LedgerError):
            self.execute()
        self.assertEqual(self.execute()['observation'],'MISSING_QUEUE_RECEIPT')
        self.assertEqual(len(self.sent),1)

    def test_paused_during_send_keeps_reply_pending(self):
        def pause(*args):
            proc = self.send(*args)
            self.cli('pause')
            return proc
        with patch('transport.cli',side_effect=pause):
            out = self.execute()
        self.assertEqual((out['state'],len(self.sent)),('PAUSED',1))
        self.assertTrue(out['pending'])
        self.cli('resume')
        self.assertEqual(self.execute()['state'],'DONE')
        self.assertEqual(len(self.sent),4)
