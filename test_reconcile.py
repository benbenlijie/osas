"""Synthetic Linux trial: no live threads, model, queue writes or user home."""
import json
import os
from datetime import datetime, timedelta, timezone
from pathlib import Path
import sqlite3
import subprocess
import sys
import unittest
from unittest.mock import patch
import uuid

import audit31
import test_channel as fixture


class Reconcile(unittest.TestCase):
    def setUp(self):
        env = fixture.Channel()
        env.setUp()
        self.addCleanup(env.doCleanups)
        self.root = env.root
        self.log = self.root/'trial31'
        self.cli = env.run_cli
        self.home = self.root.parent/'home'
        (self.home/'sessions').mkdir(parents=True)
        home = patch.dict(os.environ, CODEX_HOME=str(self.home))
        home.start()
        self.addCleanup(home.stop)
        self.paths = {uid: self.home/'sessions'/uid for uid in (fixture.SID, fixture.MID)}
        self.clock = datetime(2026,12,21,tzinfo=timezone.utc)
        clock = patch('runtime.time.time_ns',side_effect=lambda: int(self.clock.timestamp()*1000)*1_000_000)
        clock.start()
        self.addCleanup(clock.stop)
        profile = dict(type='managed', network='restricted', file_system=dict(
            type='restricted', entries=[dict(access='read')]))
        db = sqlite3.connect(self.home/'state_5.sqlite')
        db.execute('create table threads(id, cwd, rollout_path, sandbox_policy, archived)')
        for uid, file in self.paths.items():
            db.execute('insert into threads values(?,?,?,?,0)',
                       (uid, str(self.root), str(file), json.dumps(profile)))
            self.event(uid, 'session_meta', id=uid, cwd=str(self.root))
        db.commit()
        db.close()
        self.queue = sqlite3.connect(self.home/'queue_1.sqlite')
        self.addCleanup(self.queue.close)
        self.queue.execute('create table queued_items(id, thread_id)')
        env.initialize()

        def handshake(cmd, **kwargs):
            proc = env.fake(cmd, **kwargs)
            if '--help' not in cmd:
                uid = fixture.SID if len(env.calls)%2 else fixture.MID
                prompt = kwargs['input'].decode()
                self.turn(uid, prompt, prompt.splitlines()[-1])
            return proc

        with patch('channel.subprocess.run', side_effect=handshake):
            self.cli('bootstrap', confirm=env.instance)
        self.calls = []
        self.routes = {fixture.SID:'queue', fixture.MID:'exec'}

    def event(self, uid, kind, **payload):
        self.clock += timedelta(milliseconds=10)
        stamp = self.clock.isoformat(timespec='milliseconds').replace('+00:00','Z')
        with self.paths[uid].open('a') as f:
            f.write(json.dumps(dict(timestamp=stamp, type=kind, payload=payload))+'\n')

    def turn(self, uid, prompt, text=None):
        tid = str(uuid.uuid4())
        self.event(uid, 'event_msg', type='task_started', turn_id=tid)
        self.event(uid, 'turn_context', turn_id=tid, cwd=str(self.root), sandbox_policy={'type':'read-only'})
        self.event(uid, 'response_item', type='message', role='user', content=[dict(text=prompt)])
        if text is not None:
            self.event(uid, 'event_msg', type='task_complete', turn_id=tid, last_agent_message=text)

    def trial(self, fault=None):
        def send(cmd, root, log, stdin=None):
            queued = cmd[1]=='queue'
            uid = cmd[-3] if queued else cmd[-2]
            prompt = cmd[-1] if queued else stdin.decode()
            self.calls.append(uid)
            i = len(self.calls)
            text = prompt.splitlines()[-1].replace(' N',' 3' if i<=4 else ' 2')
            if fault=='timeout':
                log('failure',reason='TIMEOUT_UNKNOWN')
                raise subprocess.TimeoutExpired(cmd,120)
            if fault=='active':
                self.turn(uid,prompt)
            elif fault=='pending':
                self.queue.execute('insert into queued_items values(?,?)',(fixture.SID,uid))
                self.queue.commit()
            elif fault!='unknown':
                self.turn(uid,prompt,text)
            if queued:
                qid = fixture.SID if fault=='pending' else str(uuid.uuid4())
                return subprocess.CompletedProcess(cmd,0,f'Queued message {qid} for thread {uid}.'.encode(),b'')
            events = [dict(type='thread.started',thread_id=uid),dict(type='turn.started'),
                      dict(type='item.completed',item=dict(type='agent_message',text=text)),dict(type='turn.completed')]
            return subprocess.CompletedProcess(cmd,0,'\n'.join(map(json.dumps,events)).encode())

        with patch('transport.LocalPair.routes',return_value=self.routes), \
                patch('transport.cli',side_effect=send), patch('runtime.time.sleep'):
            pin = self.cli('trial31',approve=None)['approval']
            if not fault:
                self.cli('trial31',approve=pin)
            else:
                with patch('transport.time.monotonic',side_effect=[0,121]), \
                        self.assertRaises((ValueError,subprocess.TimeoutExpired)):
                    self.cli('trial31',approve=pin)
                self.assertEqual(len(self.calls),1)

    def inspect(self):
        def snapshot():
            return {p:p.read_bytes() for p in self.root.parent.rglob('*') if p.is_file()}
        before = snapshot()
        with patch('subprocess.run', side_effect=AssertionError('must not send')), \
                patch('transport.LocalPair.send', side_effect=AssertionError('must not send')):
            result = self.cli('reconcile31')
        self.assertEqual(snapshot(),before)
        self.assertFalse(result['autoDispatch'])
        self.assertEqual(result['unattended'],'NOT_ASSESSED')
        self.assertNotIn('prompt',json.dumps(result))
        return result

    def test_complete_mixed_routes(self):
        self.trial()
        result = self.inspect()
        self.assertEqual((result['verdict'],result['matchedReplies']),('TRIAL_VERIFIED',7))
        self.assertEqual(len(audit31.audit(self.root)['turns']),7)
        self.assertEqual(self.cli('status')['trialEvidence'],'LEDGER_ONLY')
        (self.root/'STOP').touch()
        self.assertEqual(self.inspect()['localGate'],'STOP')
        self.assertIn('禁止',self.cli('status')['nextStep'])

    def test_pending_then_late_reply(self):
        self.trial('pending')
        self.assertEqual(self.inspect()['observation'],'QUEUED_PENDING')
        self.queue.execute('delete from queued_items')
        self.queue.commit()
        self.assertEqual(self.inspect()['observation'],'QUEUED_UNCONFIRMED')
        prompt = json.loads((self.log/'01-request.json').read_bytes())['prompt']
        self.turn(fixture.SID,prompt,prompt.splitlines()[-1])
        result = self.inspect()
        self.assertEqual((result['observation'],result['verdict']),('TURN_REPLIED','RECONCILE'))
        self.assertFalse((self.log/'01-thread.json').exists())
        with self.assertRaises(ValueError):
            audit31.audit(self.root)
        self.assertIn('禁止',self.cli('status')['nextStep'])

    def test_unrelated_queue_is_not_delivery(self):
        self.trial('pending')
        self.queue.execute('update queued_items set thread_id=?',(fixture.MID,))
        self.queue.commit()
        with self.assertRaisesRegex(ValueError,'QUEUE_CONFLICT'):
            self.inspect()

    def test_no_request(self):
        self.trial('timeout')
        for file in self.log.iterdir():
            if file.name!='plan.json':
                file.unlink()
        result = self.inspect()
        self.assertEqual((result['observation'],result['requests']),('NO_REQUEST',0))

    def test_after_thread_before_reply_receipt(self):
        self.trial()
        (self.log/'complete.json').unlink()
        (self.log/'verified-2.json').unlink()
        (self.log/'07-reply.json').unlink()
        result = self.inspect()
        self.assertEqual((result['observation'],result['matchedReplies']),('TURN_REPLIED',6))
        self.assertEqual(result['missing'],'07-reply')

    def test_active(self):
        self.trial('active')
        self.cli('pause')
        result = self.inspect()
        self.assertEqual((result['observation'],result['localGate']),('TURN_ACTIVE','PAUSED'))

    def test_timeout_no_receipt(self):
        self.trial('timeout')
        self.assertEqual(self.inspect()['observation'],'DELIVERY_UNKNOWN')
        script = Path(__file__).with_name('osas.py').resolve()
        proc = subprocess.Popen([sys.executable,'-B',script,'--dir',self.root,'reconcile31'],
                                stdout=subprocess.PIPE,stderr=subprocess.PIPE)
        out,err = proc.communicate(timeout=10)
        self.assertEqual(proc.returncode,1,err)
        self.assertEqual(json.loads(out)['verdict'],'RECONCILE')

    def test_crash_after_last_reply(self):
        self.trial()
        (self.log/'complete.json').unlink()
        (self.log/'verified-2.json').unlink()
        result = self.inspect()
        self.assertEqual((result['verdict'],result['matchedReplies']),('RECONCILE',7))
        self.assertEqual(result['missing'],'verified-2')

    def test_conflicts_cannot_pass_audit(self):
        self.trial()
        for key,patches in [('complete',{'run':'a'*24}),('complete',{'checks':1}),
                            ('04-queued',{'approval':'b'*64}),('04-queued',{'queueId':json.loads((self.log/'01-queued.json').read_bytes())['queueId']}),
                            ('02-route',{'route':'other'}),('computed-2',{'expected':11}),
                            ('decision-1',{'decision':'stale'}),('wake-2',{'remaining':[]}),
                            ('verified-1',{'supervisor':fixture.MID}),('03-request',{'prompt':'wrong'})]:
            with self.subTest(key=key,fields=list(patches)):
                file = self.log/(key+'.json')
                saved = file.read_bytes()
                file.write_text(json.dumps(dict(json.loads(saved),**patches)))
                with self.assertRaises(ValueError):
                    audit31.audit(self.root)
                file.write_bytes(saved)
        (self.log/'verified-1.json').unlink()
        with self.assertRaises(ValueError):
            self.inspect()

    def test_baseline_drift(self):
        self.trial()
        file = self.root/'bootstrap/01.request'
        file.write_text(file.read_text()+' ')
        with self.assertRaises(ValueError):
            audit31.audit(self.root)

    def test_claimed_receipt_precedes_turn_end(self):
        self.trial()
        file = self.log/'02-thread.json'
        entry = json.loads(file.read_bytes())
        entry['at'] -= 10_000_000
        file.write_text(json.dumps(entry))
        with self.assertRaisesRegex(ValueError,'PREMATURE_RECEIPT'):
            self.inspect()

    def test_wrong_input_unknown_activity(self):
        self.trial('unknown')
        self.turn(fixture.SID,'other input','unrelated')
        with self.assertRaises(ValueError):
            self.inspect()

    def test_extra_turn_after_completion(self):
        self.trial()
        self.turn(fixture.MID,'extra','extra')
        with self.assertRaises(ValueError):
            self.inspect()

    def test_unbound_input_after_completion(self):
        self.trial()
        self.event(fixture.SID, 'response_item', type='message',role='user',content=[dict(text='extra')])
        with self.assertRaisesRegex(ValueError,'TURN_MISMATCH'):
            self.inspect()
