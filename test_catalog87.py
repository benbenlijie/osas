import unittest
import catalog87

class InterfaceTests(unittest.TestCase):
    def test_entry(self):
        self.assertTrue(callable(catalog87.classify))

    def test_python_static(self):
        files = {
            'pkg/a/test_9.py': 'raise RuntimeError()\ndef test_ok(): pass',
            'pkg/_a2_test.py': 'class TestA:\n    def test_x(self): pass',
            'test_bad.py': 'def test_x(: pass',
            'test_async.py': 'async def test_x(): pass',
            'test_method.py': 'class TestA:\n    async def test_x(self): pass',
            'test_inner.py': 'def outer():\n    def test_x(): pass',
            'test_other.py': 'class Other:\n    def test_x(self): pass',
            'test_nested.py': 'class TestA:\n    class B:\n        def test_x(self): pass',
            'test_block.py': 'if True:\n    def test_x(): pass',
            'test_text.py': '# def test_x(): pass',
        }
        self.assertEqual(catalog87.classify(files, []), {
            'pkg/a/test_9.py': 'pytest', 'pkg/_a2_test.py': 'pytest',
        })

    def test_python_names(self):
        names = ['test_.py', '9_test.py', 'test_a-b.py', 'test_文.py',
                 'test_x.py.bak', 'test_dir/plain.py', 'x.y_test.py']
        files = dict.fromkeys(names, 'def test_ok(): pass')
        self.assertEqual(catalog87.classify(files, []), {})

    def test_mixed_priority_and_purity(self):
        cls = 'class TestCase:\n    def test_ok(self): pass\n'
        files = {
            'z/test_class.py': cls,
            'legacy.py': 'class Legacy: pass',
            'test_both.py': cls + 'def test_free(): pass',
            'test_async.py': 'async def test_free(): pass',
            'a/x.test.js': "require('node:test')",
        }
        units = ['z/test_class.py', 'legacy.py', 'test_both.py', 'test_async.py']
        original = files.copy(), units.copy()
        result = catalog87.classify(files, units)
        self.assertEqual(result, {
            'a/x.test.js': 'node', 'legacy.py': 'unittest',
            'test_async.py': 'unittest', 'test_both.py': 'pytest',
            'z/test_class.py': 'unittest',
        })
        self.assertEqual(list(result), sorted(result))
        self.assertEqual((files, units), original)

    def test_node_candidates(self):
        files = {
            'web/9.a-b.spec.js': 'import test from "node:test";',
            '_x.test.js': "require('node:test')",
            'plain.test.js': 'node:test',
            'wrong.spec.js': "'node:test\"",
            'extra.test.js': "'node:test/reporters'",
            'none.test.js': "require('assert')",
        }
        for name in ['.test.js', '-x.test.js', 'x.spec.jsx', 'x.js',
                     'web/x test.spec.js', 'x.test.js.bak']:
            files[name] = "'node:test'"
        self.assertEqual(catalog87.classify(files, []), {
            'web/9.a-b.spec.js': 'node', '_x.test.js': 'node',
        })


class CandidateTests(unittest.TestCase):
    def setUp(self):
        from modelids812 import candidates
        self.candidates = candidates

    def test_strict_arguments(self):
        class Text(str):
            pass

        class Rows(list):
            pass

        for engine in [None, [], 1, 'Codex', 'claude ', 'other', Text('codex')]:
            with self.subTest(engine=engine), self.assertRaises(ValueError):
                self.candidates(engine, [])
        for rows in [None, (), {}, 'model', Rows(['model'])]:
            with self.subTest(rows=rows), self.assertRaises(ValueError):
                self.candidates('codex', rows)
        self.assertEqual(self.candidates('codex', [Text('model')]), [])

    def test_length_and_allowed_characters(self):
        valid = ['a', '9', 'A' * 120, '9x.Y_z-1/v2:tag#3', 'm.', 'a:b']
        rows = ['', 'x' * 121] + valid
        for engine in ['codex', 'claude']:
            with self.subTest(engine=engine):
                self.assertEqual(self.candidates(engine, []), [])
                self.assertEqual(self.candidates(engine, rows), valid)
        longest = 'p/' + 'a' * 118
        self.assertEqual(self.candidates('opencode', [longest, longest + 'b']), [longest])

    def test_invalid_rows_are_skipped_without_trimming(self):
        invalid = [None, 0, True, b'model', [], {}, object(), '', '文', 'a文',
                   '１２', '.a', '_a', '-a', '/a', ':a', '#a', 'a@b', 'a\\b',
                   'https://host', 'a..b', 'a//b', 'a/', ' leading', 'trailing ',
                   'a b', 'a\tb', 'a\n', 'a\rb', 'a\x00b', 'a\x7f', 'a\u00a0b']
        for engine in ['codex', 'claude', 'opencode']:
            with self.subTest(engine=engine):
                self.assertEqual(self.candidates(engine, invalid + ['p/ok']), ['p/ok'])

    def test_opencode_provider(self):
        valid = ['a/b', '9_P-x/m.v:1#x', 'P_1/a/b', 'p/a.b/c']
        ordinary = ['plain', 'a.b/model', 'a:b/model', 'a#b/model']
        invalid = ['/model', '_p/model', '-p/model', '文/model', 'p/',
                   'p//x', 'p/a..b', 'p/a/', 'p/a b', 'p/a\n', 'p/a\x00']
        self.assertEqual(self.candidates('opencode', ordinary + invalid + valid), valid)
        for engine in ['codex', 'claude']:
            self.assertEqual(self.candidates(engine, ordinary), ordinary)

    def test_exact_deduplication_order_and_purity(self):
        rows = ['z/B', 'a/x', 'z/B', None, 'z/b', 'a/x', 'Z/B', 'bad name']
        original = rows.copy()
        for engine in ['codex', 'claude', 'opencode']:
            with self.subTest(engine=engine):
                self.assertEqual(self.candidates(engine, rows), ['z/B', 'a/x', 'z/b', 'Z/B'])
                self.assertEqual(rows, original)

    def test_limit_counts_only_valid_unique_rows(self):
        names = ['p/m' + str(i) for i in range(2050)]
        rows = [row for name in names for row in (None, 'bad name', name, name)]
        original = rows.copy()
        for engine in ['codex', 'claude', 'opencode']:
            with self.subTest(engine=engine):
                self.assertEqual(self.candidates(engine, rows), names[:2048])
                self.assertEqual(rows, original)
