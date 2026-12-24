import json
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest
from unittest.mock import patch

import channel
import osas

SID = '11111111-1111-4111-8111-111111111111'
MID = '22222222-2222-4222-8222-222222222222'


class Channel(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name).resolve()/'.osas'
        self.calls = []
        self.fault = None
        for mock in (patch('channel.shutil.which',return_value='/mock/codex'),
                     patch('channel.subprocess.run',side_effect=self.fake),
                     patch.object(sys,'argv',['osas.py'])):
            mock.start()
            self.addCleanup(mock.stop)

    def fake(self, cmd, **kwargs):
        if '--help' in cmd:
            return subprocess.CompletedProcess(cmd,0,b'--sandbox read-only --json SESSION_ID')
        self.assertEqual(kwargs['cwd'],self.root)
        self.assertEqual(cmd[1:5],['exec','--sandbox','read-only','--json'])
        self.calls.append(cmd)
        step = len(self.calls)
        uid = SID if step%2 else MID
        self.assertEqual(cmd[5:],['-'] if step<=2 else ['resume',uid,'-'])
        text = kwargs['input'].decode().splitlines()[-1]
        if step==4:
            if self.fault=='wrong': uid=SID
            if self.fault=='stale': text='D-05 已完成'
            if self.fault=='pause': (self.root/'PAUSE').touch()
            if self.fault=='timeout': raise subprocess.TimeoutExpired(cmd,120)
            if self.fault=='429': return subprocess.CompletedProcess(cmd,1,b'',b'429')
        events=[dict(type='thread.started',thread_id=uid),dict(type='turn.started'),
                dict(type='item.completed',item=dict(type='agent_message',text=text)),dict(type='turn.completed')]
        if step==4 and self.fault=='partial': events.pop()
        return subprocess.CompletedProcess(cmd,0,'\n'.join(map(json.dumps,events)).encode())

    def run_cli(self, command, **args):
        return osas.run(type('Args',(),dict(command=command,dir=str(self.root),**args)))

    def initialize(self,ops=channel.PERMIT):
        p={k:k for k in osas.FIELDS}
        p.update(mode='review',sub='no',access='read',allow='',light='1',deep='5',ops=ops)
        seal=osas.digest(json.dumps(list(p.items()),ensure_ascii=False,separators=(',',':')))
        f=self.root.parent/'card.json'
        f.write_text(json.dumps(dict(schema='osas/3',project=p,seal=seal)))
        self.instance=self.run_cli('start',file=f)['instance']

    def test_success(self):
        self.initialize()
        self.assertEqual(self.run_cli('bootstrap',confirm=None)['plan'],'PREVIEW_ONLY')
        with self.assertRaises(ValueError):self.run_cli('bootstrap',confirm='wrong')
        self.assertFalse(self.calls)
        self.run_cli('bootstrap',confirm=self.instance)
        status=self.run_cli('status')
        self.assertEqual((status['channel'],status['mid'],status['sid']),('HANDSHAKE_VERIFIED',MID,SID))
        with self.assertRaises(ValueError):self.run_cli('bootstrap',confirm=self.instance)
        self.assertEqual(len(self.calls),5)
        (self.root/'bootstrap/04.receipt').write_text('{}')
        with self.assertRaises(KeyError):self.run_cli('status')

    def test_manual_only(self):
        self.initialize('人工')
        with self.assertRaises(ValueError):self.run_cli('bootstrap',confirm=self.instance)
        self.assertFalse(self.calls)

    def test_failures_stop_without_retry(self):
        for fault in ['wrong','stale','pause','timeout','429','partial']:
            with self.subTest(fault=fault):
                self.calls.clear()
                self.root=self.root.parent/fault
                self.initialize()
                self.fault=fault
                with self.assertRaises((ValueError,subprocess.TimeoutExpired)):
                    self.run_cli('bootstrap',confirm=self.instance)
                self.assertEqual(self.run_cli('status')['channel'],'INCOMPLETE')
                with self.assertRaises(ValueError):self.run_cli('bootstrap',confirm=self.instance)
                self.assertEqual(len(self.calls),4)
