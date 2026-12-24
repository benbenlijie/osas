import ast
import unittest
from unittest.mock import patch

from scan86 import analyze


BODY = 'class C(unittest.TestCase):\n def test_x(self): pass\n'
GOOD = 'import unittest\n' + BODY
SHORT = BODY.replace('unittest.', '')


class ScanTests(unittest.TestCase):
    def test_jsx(self):
        self.assertEqual(analyze({'a.jsx': ''}),
                         dict(stacks=['JavaScript'], frameworks=[], tests=[], invalid=[]))

    def test_tsx(self):
        self.assertEqual(analyze({'a.tsx': ''}),
                         dict(stacks=['TypeScript'], frameworks=[], tests=[], invalid=[]))

    def test_mixed_js_ts_suffixes(self):
        files = {'a.tsx': '', 'b.jsx': '', 'c.ts': '', 'd.js': ''}
        self.assertEqual(analyze(files), dict(
            stacks=['JavaScript', 'TypeScript'], frameworks=[], tests=[], invalid=[]))

    def test_mixed(self):
        files = {'z/test_A_2.py': GOOD, 'a/test_1.py': 'from unittest import TestCase\n' + SHORT,
                 'a.js': '', 'b.ts': '', 'c.js': '', 'x.py': 'import pytest as p',
                 'test_mix.py': GOOD + 'from pytest.mark import x',
                 'bad.py': 'if', 'a.py': 'def !'}
        self.assertEqual(analyze(files), dict(
            stacks=['JavaScript', 'Python', 'TypeScript'], frameworks=['pytest', 'unittest'],
            tests=['a/test_1.py', 'z/test_A_2.py'], invalid=['a.py', 'bad.py']))
        self.assertEqual(analyze({'a.PY': GOOD, 'b.JS': '', 'c.TS': ''}),
                         dict(stacks=[], frameworks=[], tests=[], invalid=[]))

    def test_rejections(self):
        files = {name: GOOD for name in ('test_.py', 'test_a-b.py', 'test_中.py', 'other.py')}
        for i, src in enumerate([
            BODY, 'import unittest\n' + SHORT, 'from unittest import TestCase\n' + BODY,
            'from .unittest import TestCase\n' + SHORT, 'import unittest as u\n' + BODY,
            'def f(): import unittest\n' + BODY,
            'import unittest\nif True:\n ' + BODY.replace('\n ', '\n  '),
            GOOD.replace('def test_x', 'def f(self):\n  def test_x'),
            GOOD.replace('test_', 'check_'), GOOD + 'import pytest',
        ]):
            files[f'test_{i}.py'] = src
        result = analyze(files)
        self.assertEqual(result['invalid'], [])
        self.assertEqual(result['tests'], [])
        self.assertEqual(analyze({'x.py': '# import pytest\nfrom .unittest import x\n'
                                          'from other import pytest'})['frameworks'], [])

    def test_isolation(self):
        with patch('scan86.ast.parse', side_effect=[ValueError, RecursionError, ast.parse(GOOD)]):
            result = analyze({'z.py': '', 'a.py': '', 'test_ok.py': GOOD})
        self.assertEqual(result, dict(stacks=['Python'], frameworks=['unittest'],
                                      tests=['test_ok.py'], invalid=['a.py', 'z.py']))

    def test_static_only(self):
        files = {'test_x.py': "open('never')\nraise AssertionError\n" + GOOD}
        before = files.copy()
        with patch('builtins.open') as opened, patch('builtins.__import__', wraps=__import__) as imp:
            result = analyze(files)
        opened.assert_not_called()
        self.assertNotIn('unittest', [c.args[0] for c in imp.call_args_list])
        self.assertEqual(files, before)
        self.assertEqual(result['tests'], ['test_x.py'])
