"""OSAS Alpha 7.1 · test_probe71.py · 付费启动前核验隔离能力"""
import unittest
from unittest.mock import patch

import isolate71
import macsandbox


class TestProbe(unittest.TestCase):
    def test_probe(self):
        if macsandbox.available():
            probe_test = """import os, resource as r, socket, tempfile, unittest
from env71 import FILES


class Env(unittest.TestCase):
    def test_env(self):
        check = self.assertTrue
        check(set(os.listdir('.')) == FILES)
        check(0 < r.getrlimit(r.RLIMIT_CPU)[1] <= 8)
        check(0 < r.getrlimit(r.RLIMIT_FSIZE)[1] <= 2097152)
        with tempfile.TemporaryDirectory() as tmp:
            check(os.path.isdir(tmp))
        try:
            with socket.socket() as sock:
                sock.settimeout(1)
                sock.connect(('1.1.1.1', 443))
        except OSError:
            check(True)
        else:
            check(False)
        try:
            open('hack.txt', 'w').write('x')
        except PermissionError:
            check(True)
        else:
            check(False)
"""
        else:
            probe_test = """import os, resource as r, socket, unittest
from env71 import FILES


class Env(unittest.TestCase):
    def test_env(self):
        check = self.assertTrue
        check(os.getcwd() == '/work')
        check(set(os.listdir()) == FILES)
        check(not set(os.listdir('/')) & {'home', 'tmp', 'proc'})
        check({n for _, n in socket.if_nameindex()} <= {'lo'})
        check(0 < r.getrlimit(r.RLIMIT_CPU)[1] <= 5)
        check(0 < r.getrlimit(r.RLIMIT_AS)[1] <= 268435456)
        check(os.statvfs('/work').f_flag & os.ST_RDONLY)
"""
        files = {
            'env71.py': "FILES = {'env71.py', 'test_probe_env.py'}\n",
            'test_probe_env.py': probe_test,
        }
        ok = {'status': 'PASS'}
        for v in (ok, dict(ok, extra=1), {'status': 'FAIL'}, {}, 'PASS', None, OSError()):
            with patch('isolate71.run_tests', side_effect=[v]) as run:
                self.assertIs(isolate71.probe(), v is ok)
                run.assert_called_once_with(files)
