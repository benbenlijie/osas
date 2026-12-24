import json
import subprocess
import unittest
from unittest.mock import patch
import test_channel as fixture


class Runtime(unittest.TestCase):
    def setUp(self):
        self.env = fixture.Channel()
        self.env.setUp()
        self.addCleanup(self.env.doCleanups)
        self.cli = self.env.run_cli
        self.env.initialize()
        self.cli('bootstrap',confirm=self.env.instance)
        self.pin = self.cli('trial',approve=None)['approval']
        self.root = self.env.root
        self.assertFalse((self.root/'trial').exists())
        self.calls = []
        self.fault = ''
        for mock in (patch('runtime.subprocess.run',side_effect=self.fake),patch('runtime.time.sleep')):
            mock.start()
            self.addCleanup(mock.stop)

    def fake(self,cmd,**kw):
        uid = cmd[-2]
        self.calls.append(uid)
        i = len(self.calls)
        self.assertEqual(cmd[1:-2],['exec','--sandbox','read-only','--json','resume'])
        self.assertEqual(uid,fixture.SID if i in (1,4,7) else fixture.MID)
        text=kw['input'].decode().splitlines()[-1]
        if i in (3,4,6,7):
            text=text.replace(' N',' 3' if i<=4 else ' 2')
        if i==1 and self.fault=='owner':text='ESCALATE_OWNER'
        if i==2:
            if self.fault=='pause':self.cli('pause')
            if self.fault=='wrong':uid=fixture.SID
            if self.fault=='stale':text='ACK D-05'
            if self.fault=='429':return subprocess.CompletedProcess(cmd,1,b'',b'429')
            if self.fault=='timeout':raise subprocess.TimeoutExpired(cmd,120)
            if self.fault=='drift':(self.root/'GOAL.md').write_text('wrong')
        if i==3 and self.fault=='calc':text=text[:-1]+'7'
        if i==4 and self.fault=='review':text=text.replace(' 3 ',' 9 ')
        events=[dict(type='thread.started',thread_id=uid),dict(type='turn.started'),
                dict(type='item.completed',item=dict(type='agent_message',text=text)),dict(type='turn.completed')]
        return subprocess.CompletedProcess(cmd,0,'\n'.join(map(json.dumps,events)).encode())

    def test_success(self):
        with self.assertRaises(ValueError):self.cli('trial',approve='wrong')
        self.assertFalse(self.calls)
        self.assertEqual(self.cli('trial',approve=self.pin)['state'],'TRIAL_VERIFIED')
        self.assertEqual(len(list((self.root/'trial').glob('verified-*'))),2)
        with self.assertRaises(ValueError):self.cli('trial',approve=self.pin)
        self.assertEqual(len(self.calls),7)

    def failure(self,fault,count):
        self.fault=fault
        with self.assertRaises((ValueError,subprocess.TimeoutExpired)):self.cli('trial',approve=self.pin)
        self.assertEqual(len(self.calls),count)
        self.assertTrue((self.root/'trial/owner.json').is_file())
        self.assertFalse((self.root/'trial/complete.json').exists())

    def test_wrong_thread(self):self.failure('wrong',2)
    def test_pause(self):self.failure('pause',2)
    def test_stale(self):self.failure('stale',2)
    def test_calc(self):self.failure('calc',3)
    def test_review(self):self.failure('review',4)
    def test_timeout(self):self.failure('timeout',2)
    def test_limit(self):self.failure('429',2)
    def test_drift(self):self.failure('drift',2)
    def test_owner(self):self.failure('owner',1)
