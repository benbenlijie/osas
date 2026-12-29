import json
import unittest, tempfile, fcntl, subprocess
from pathlib import Path
from unittest.mock import patch
from transport import LocalPair, locked


class Transport(unittest.TestCase):
    def test_lock(self):
        with tempfile.NamedTemporaryFile() as f:
            path = Path(f.name).resolve()
            self.assertFalse(locked(path))
            fcntl.flock(f,fcntl.LOCK_EX)
            self.assertTrue(locked(path))

    def setUp(self):
        self.p=object.__new__(LocalPair)
        self.uid='11111111-1111-4111-8111-111111111111'
        self.p.seen={self.uid:[]}
        self.p.root=Path.cwd()
        self.p.routes=lambda:{self.uid:'queue'}
        self.p.turns=lambda u:[dict(id='new',inputs=['test'],readonly=True,done=True,reply='yes')]
        self.events=[]

    def send(self):
        return self.p.send('codex',self.uid,'test',lambda k,**v:self.events.append(k),lambda:None)

    def queue(self):
        return patch('transport.cli',return_value=subprocess.CompletedProcess([],0,f'Queued message {self.uid} for thread {self.uid}.'.encode(),b''))

    def test_queue(self):
        with self.queue() as cli:
            self.assertEqual(self.send(),'yes'); cli.assert_called_once()
            self.assertEqual(self.events,['route','queued','thread'])

    def test_wrong_input(self):
        self.p.turns=lambda u:[dict(id='new',inputs=['old'],readonly=True,done=True)]
        with self.queue() as cli,self.assertRaisesRegex(ValueError,'INPUT_MISMATCH'):
            self.send()
        cli.assert_called_once()

    def test_queue_no_delivery(self):
        with self.queue() as cli,patch('transport.time.monotonic',side_effect=[0,121]),self.assertRaisesRegex(ValueError,'DELIVERY_UNKNOWN'):
            self.send()
        cli.assert_called_once()

    def test_pending(self):
        self.p.ids=(self.uid,);self.p.sql=lambda file,*a: [1] if file.startswith('queue') else []
        with self.assertRaisesRegex(ValueError,'PENDING_QUEUE'):LocalPair.routes(self.p)

    def test_resume_without_lock(self):
        self.p.routes=lambda:{self.uid:'exec'}
        raw='\n'.join(map(json.dumps,[dict(type='thread.started',thread_id=self.uid),dict(type='turn.started'),dict(type='item.completed',item=dict(type='agent_message',text='yes')),dict(type='turn.completed')])).encode()
        with patch('transport.cli',return_value=subprocess.CompletedProcess([],0,raw,b'')) as cli:
            self.assertEqual(self.send(),'yes')
            self.assertEqual(cli.call_args.args[0][-3:],['resume',self.uid,'-'])

    def test_route_race(self):
        routes=iter(['queue','exec'])
        self.p.routes=lambda:{self.uid:next(routes)}
        with self.queue() as cli,self.assertRaisesRegex(ValueError,'ROUTE_CHANGED'):self.send()
        cli.assert_not_called()
