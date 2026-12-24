import unittest
from copy import deepcopy
from fault84 import TraceResult, validate


def case(body, path='/work/_A2.py', **env):
    exec(compile('def runTest(self):\n' + body, path, 'exec'), env)
    return type('Demo', (unittest.TestCase,), {'runTest': env['runTest']})()


def row(kind='Other', line=2, path='_A2.py'):
    return dict(path=path, line=line, kind=kind)


class TestFault(unittest.TestCase):
    def test_results(self):
        r = TraceResult()
        case(" self.fail('secret')").run(r)
        case(" raise RuntimeError('secret')").run(r)
        case(""" with self.subTest(): pass
 with self.subTest(data='secret'): self.fail('private')
 with self.subTest(): 1/0
 with self.subTest(): raise KeyError
""").run(r)
        self.assertEqual(r.rows, [row('AssertionError'), row(),
                                 row('AssertionError', 3), row('ZeroDivisionError', 4)])
        self.assertEqual((r.testsRun, len(r.failures), len(r.errors)), (3, 2, 3))
        self.assertFalse(r.wasSuccessful())
        self.assertEqual(TraceResult().rows, [])

    def test_paths(self):
        for p in ('/work/a/b.py', '/work/é.py', '/work/1.py', '/work/a.py\n',
                  '/work/a-b.py', '/tmp/work/a.py', 'a.py', '/work/../a.py'):
            inner = case(' raise ValueError', p)
            self.assertEqual(inner.run(TraceResult()).rows, [])
            outer = case(' inner.runTest()', inner=inner)
            self.assertEqual(outer.run(TraceResult()).rows, [row('ValueError')])
        inner = case('\n raise TypeError', '/work/b.py')
        outer = case(' inner.runTest()', inner=inner)
        self.assertEqual(outer.run(TraceResult()).rows, [row('TypeError', 3, 'b.py')])

    def test_kinds(self):
        for t in (AssertionError, TypeError, ValueError, IndexError, KeyError,
                  NameError, AttributeError, ZeroDivisionError, ImportError, SyntaxError):
            rows = case(' raise t', t=t).run(TraceResult()).rows
            self.assertEqual(rows, [row(t.__name__)])
            self.assertIsNone(validate(rows, {'_A2.py': 'a\nb'}))

    def test_validate(self):
        files = {'_A2.py': 'a\rb\n', 'a/b.py': 'x\ny', 'empty.py': ''}
        good = [row(line=1), row()] * 2
        before = deepcopy((good, files))
        self.assertIsNone(validate(good, files))
        self.assertEqual((good, files), before)
        bad = [None, (), [], [row()] * 5, [None], [{}], [dict(row(), log='x')]]
        bad += [[row(line=n)] for n in (True, 0, -1, 3, 1.0, '1')]
        bad += [[row(path=p)] for p in ('x.py', 'a/b.py', 'empty.py', [])]
        bad += [[row(k)] for k in ('RuntimeError', [], None)]
        for rows in bad:
            before = deepcopy((rows, files))
            with self.assertRaises(ValueError):
                validate(rows, files)
            self.assertEqual((rows, files), before)
