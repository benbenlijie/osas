"""OSAS Alpha 7.1 · test_isolate71.py · 隔离测试执行"""
import subprocess
import unittest
from pathlib import Path
from unittest.mock import patch

from isolate71 import run_tests

PAIR = {'a.py': '#', 'test_a.py': '#'}


@patch('subprocess.run')
class IsolateTests(unittest.TestCase):
    def setUp(self):
        mac = patch('isolate71.macsandbox.available', return_value=False)
        mac.start()
        self.addCleanup(mac.stop)

    def test_command(self, run):
        draft = {**PAIR, '_B2.py': '#', 'z.py': '#' + '文' * 23996}

        def inspect(argv, **kw):
            root = Path(kw['cwd'])
            self.assertTrue(root.is_absolute())
            self.assertEqual(root.stat().st_mode & 0o777, 0o700)
            self.assertEqual({p.name: p.read_text(encoding='utf-8')
                              for p in root.iterdir()}, draft)
            return subprocess.CompletedProcess(argv, 0)

        run.side_effect = inspect
        self.assertEqual(run_tests(draft), {'status': 'PASS'})
        root = run.call_args.kwargs['cwd']
        self.assertFalse(Path(root).exists())
        argv = """/usr/bin/bwrap --unshare-all --unshare-user --die-with-parent
--new-session --cap-drop ALL --clearenv
--ro-bind /usr/lib /usr/lib --ro-bind /usr/lib64 /usr/lib64
--ro-bind /usr/bin/python3.10 /usr/bin/python3.10
--ro-bind /usr/bin/prlimit /usr/bin/prlimit
--symlink usr/lib /lib --symlink usr/lib64 /lib64
--ro-bind {} /work --chdir /work --remount-ro / --
/usr/bin/prlimit --nproc=1:1 --as=268435456:268435456 --cpu=5:5
--fsize=0:0 --core=0:0 -- /usr/bin/python3.10 -ISB -c""".format(root).split()
        argv.append("""import unittest, sys
import os
work = os.environ.get('OSAS_WORK', '/work')
sys.path.append(work)
suite = unittest.defaultTestLoader.discover(work, pattern='test_*.py')
if not suite.countTestCases():
    sys.exit(43)
r = unittest.TextTestRunner().run(suite)
sys.exit(0 if r.wasSuccessful() and not (r.skipped or r.expectedFailures) else 42)
""")
        null = subprocess.DEVNULL
        run.assert_called_once_with(
            argv, cwd=root, env={}, shell=False, close_fds=True, timeout=10,
            stdin=null, stdout=null, stderr=null)

    def test_reject(self, run):
        bad = [None, [], {}, {'test_a.py': '#'}, {'a.py': '#', 'TEST_a.py': '#'},
               {**PAIR, 'b.py': '#', 'c.py': '#', 'd.py': '#'}]
        bad += [{**PAIR, key: '#'} for key in (
            1, '', 'A.py', '../b.py', '/b.py', 'a/b.py', 'a\\b.py', '1.py',
            'a-b.py', 'b.PY', 'b.txt', '文.py', 'b.py\n', 'b.py\x00')]
        bad += [{**PAIR, 'a.py': v} for v in (None, 1, b'x', '', '#' * 24000)]
        for draft in bad:
            with self.assertRaises(ValueError):
                run_tests(draft)
        run.assert_not_called()

    def test_status(self, run):
        for value, expected in (
                (0, 'PASS'), (42, 'FAIL'), (43, 'EMPTY'), (1, 'UNAVAILABLE'),
                (-9, 'UNAVAILABLE'), (OSError('private'), 'UNAVAILABLE'),
                (subprocess.TimeoutExpired('private', 10), 'TIMEOUT')):
            with self.subTest(expected=expected, value=value):
                run.reset_mock()
                run.side_effect = [value if isinstance(value, Exception)
                                   else subprocess.CompletedProcess([], value)]
                self.assertEqual(run_tests(PAIR), {'status': expected})
                run.assert_called_once()
                self.assertFalse(Path(run.call_args.kwargs['cwd']).exists())
