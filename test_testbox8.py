"""OSAS Alpha 7.1 · test_testbox8.py · 工作树原生 unittest 测试入口"""

import subprocess
import sys
import tempfile
import unittest
from pathlib import Path
from unittest.mock import Mock, patch

from isolate71 import _HEAD
from testbox8 import _SCRIPT, run_suite


class TestRunSuite(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.root = Path(temp.name).resolve()
        self.snapshot = self.root / 'snapshot'
        self.snapshot.mkdir()
        mac = patch('macsandbox.available', return_value=False)
        mac.start()
        self.addCleanup(mac.stop)
        self.names = ['test_Z2.py', 'test_a_1.py']
        for name in self.names:
            (self.snapshot / name).touch()
        process = patch('testbox8.subprocess.run')
        self.run = process.start()
        self.addCleanup(process.stop)
        self.run.return_value.returncode = 0

    def test_command(self):
        (self.snapshot / 'test_other.py').touch()
        head = list(_HEAD)
        self.assertEqual(run_suite(self.snapshot, self.names), 'PASS')
        expected = head + [
            str(self.snapshot), '/work', '--chdir', '/work',
            '--ro-bind', '/usr/share/zoneinfo', '/usr/share/zoneinfo',
            '--tmpfs', '/tmp', '--remount-ro', '/', '--',
            '/usr/bin/prlimit', '--nproc=1:1',
            '--as=268435456:268435456', '--cpu=8:8',
            '--fsize=2097152:2097152', '--core=0:0', '--',
            '/usr/bin/python3.10', '-ISB', '-c', _SCRIPT,
            'test_Z2', 'test_a_1',
        ]
        self.run.assert_called_once_with(
            expected, timeout=15, env={}, cwd=self.snapshot,
            stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL,
            stderr=subprocess.DEVNULL, close_fds=True, shell=False,
        )
        self.assertEqual(_HEAD, head)

    def test_return_codes(self):
        for code, expected in ((0, 'PASS'), (42, 'FAIL'), (43, 'EMPTY'),
                               (1, 'UNAVAILABLE'), (-9, 'UNAVAILABLE'),
                               (124, 'UNAVAILABLE')):
            with self.subTest(code=code):
                self.run.reset_mock()
                self.run.return_value.returncode = code
                self.assertEqual(run_suite(self.snapshot, self.names), expected)
                self.run.assert_called_once()

    def test_process_errors(self):
        for error, expected in ((subprocess.TimeoutExpired('bwrap', 15), 'TIMEOUT'),
                                (OSError('unavailable'), 'UNAVAILABLE')):
            with self.subTest(error=error):
                self.run.reset_mock()
                self.run.side_effect = error
                self.assertEqual(run_suite(self.snapshot, self.names), expected)
                self.run.assert_called_once()

    def test_count_limits(self):
        names = [f'test_{i}.py' for i in range(9)]
        for name in names:
            (self.snapshot / name).touch()
        for count in (1, 8):
            with self.subTest(count=count):
                self.run.reset_mock()
                self.assertEqual(run_suite(self.snapshot, names[:count]), 'PASS')
                self.run.assert_called_once()
                self.assertEqual(self.run.call_args.args[0][-count:],
                                 [name[:-3] for name in names[:count]])
        self.run.reset_mock()
        with self.assertRaises(ValueError):
            run_suite(self.snapshot, names)
        self.run.assert_not_called()

    def test_invalid_names(self):
        (self.snapshot / 'test_dir.py').mkdir()
        for name in ('test_.py', 'test_bad-name.py', 'test_中文.py',
                     'test_a.py\n', 'other.py', 'test_a.py.py'):
            (self.snapshot / name).touch()
        for names in (None, [], self.names[0], tuple(self.names),
                      [self.names[0]] * 2, [None], [[]], [b'test_Z2.py'],
                      ['test_missing.py'], ['test_dir.py'], ['test_.py'],
                      ['test_bad-name.py'], ['test_中文.py'], ['test_a.py\n'],
                      ['other.py'], ['test_a.py.py'], ['../test_Z2.py'],
                      ['./test_Z2.py'], ['test_a\x00.py'],
                      [str(self.snapshot / self.names[0])]):
            with self.subTest(names=names), self.assertRaises(ValueError):
                run_suite(self.snapshot, names)
        self.run.assert_not_called()

    def test_invalid_snapshots(self):
        for snapshot in (None, str(self.snapshot), Path('snapshot'),
                         self.root / 'missing', self.snapshot / self.names[0],
                         self.snapshot / '..' / 'snapshot'):
            with self.subTest(snapshot=snapshot), self.assertRaises(ValueError):
                run_suite(snapshot, self.names)
        (self.snapshot / '.git').mkdir()
        with self.assertRaises(ValueError):
            run_suite(self.snapshot, self.names)
        self.run.assert_not_called()

    def test_links(self):
        alias = self.root / 'alias'
        alias.symlink_to(self.snapshot, target_is_directory=True)
        parent = self.root / 'parent'
        parent.symlink_to(self.root, target_is_directory=True)
        (self.snapshot / 'test_link.py').symlink_to(self.snapshot / self.names[0])
        (self.snapshot / 'test_broken.py').symlink_to(self.root / 'missing')
        for snapshot, names in ((alias, self.names),
                                (parent / 'snapshot', self.names),
                                (self.snapshot, ['test_link.py']),
                                (self.snapshot, ['test_broken.py'])):
            with self.subTest(snapshot=snapshot, names=names), self.assertRaises(ValueError):
                run_suite(snapshot, names)
        self.run.assert_not_called()

    def test_path_error(self):
        with patch.object(Path, 'resolve', side_effect=OSError('denied')):
            with self.assertRaises(ValueError):
                run_suite(self.snapshot, self.names)
        self.run.assert_not_called()

    def test_script(self):
        cases = ((0, True, [], [], 43), (2, True, [], [], 0),
                 (1, False, [], [], 42), (1, True, ['skip'], [], 42),
                 (1, True, [], ['expected failure'], 42))
        modules = ['test_Z2', 'test_a_1']
        for count, success, skipped, failures, code in cases:
            with self.subTest(count=count, success=success, skipped=skipped, failures=failures):
                fake = Mock()
                load = fake.defaultTestLoader.loadTestsFromNames
                suite = load.return_value
                suite.countTestCases.return_value = count
                suite.__iter__ = Mock(return_value=iter([Mock(countTestCases=lambda: 1) for name in modules]))
                run = fake.TextTestRunner.return_value.run
                result = run.return_value
                result.wasSuccessful.return_value = success
                result.skipped = skipped
                result.expectedFailures = failures
                with patch.dict(sys.modules, {'unittest': fake, **{m: Mock(__file__='/work/'+m+'.py') for m in modules}}), \
                     patch.object(sys, 'argv', ['-c', *modules]), \
                     patch.object(sys, 'path', []):
                    with self.assertRaises(SystemExit) as exit_info:
                        exec(_SCRIPT, {})
                    self.assertEqual(sys.path, ['/work'])
                self.assertEqual(exit_info.exception.code, code)
                load.assert_called_once_with(modules)
                if count:
                    run.assert_called_once_with(suite)
                else:
                    run.assert_not_called()


class TestRunSuiteIsolation(unittest.TestCase):
    def test_zoneinfo_is_available_in_isolated_snapshot(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        snapshot = Path(temp.name).resolve() / 'snapshot'
        snapshot.mkdir()
        (snapshot / 'test_zoneinfo.py').write_text(
            "import unittest\n"
            "from zoneinfo import ZoneInfo\n"
            "\n"
            "class ZoneInfoTest(unittest.TestCase):\n"
            "    def test_los_angeles(self):\n"
            "        self.assertEqual(ZoneInfo('America/Los_Angeles').key, 'America/Los_Angeles')\n"
        )

        self.assertEqual(run_suite(snapshot, ['test_zoneinfo.py']), 'PASS')
