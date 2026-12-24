"""Tests for project layout validation."""

import unittest
from copy import deepcopy

from layout86 import validate
from pick810 import partition


class PartitionTests(unittest.TestCase):
    def check(self, names, selected, excluded):
        before = names.copy()
        result = partition(names)
        self.assertIs(type(result), tuple)
        self.assertEqual(result, (selected, excluded))
        for group in result:
            self.assertIs(type(group), list)
        self.assertEqual(names, before)

    def reject(self, names):
        before = deepcopy(names)
        with self.subTest(names=names):
            with self.assertRaises(ValueError):
                partition(names)
            self.assertEqual(names, before)

    def test_empty_and_order(self):
        self.check([], [], [])
        self.check(['z.js', 'out.txt', '_2.py', 'A1_b.py', 'README.md',
                    '_.js', 'a.py', '.env', 'A1_b.js'],
                   ['A1_b.js', 'A1_b.py', '_.js', '_2.py', 'a.py', 'z.js'],
                   ['.env', 'README.md', 'out.txt'])

    def test_strict_types(self):
        class Names(list):
            pass

        class Name(str):
            pass

        for value in (None, 1, 'a.py', ('a.py',), {'a.py'}, {}, Names(['a.py'])):
            self.reject(value)
        for value in (None, 0, True, b'a.py', [], {}, Name('a.py')):
            self.reject(['z.py', value])

    def test_invalid_basenames(self):
        for name in ('', '.', '..', 'src/a.py', 'src\\a.py', '/a', 'a/',
                     'a\x00.py', 'a.py\n', 'a\t.js', 'a\x7f', 'a\u200b.py'):
            self.reject(['z.py', name])

    def test_non_modules(self):
        excluded = ['1a.py', 'a-b.js', 'a.b.py', '.py', '.hidden.py', 'a.PY',
                    'a.Js', 'a.ts', 'a.pyc', 'a', ' ', 'a b.py', 'a.py ',
                    'é.py', 'a中.js', 'K.py', 'a..py', 'bundle.min.js']
        self.check(excluded, [], sorted(excluded))

    def test_layout_filter(self):
        allowed = ['keynote.py', 'passwordless.js', 'tokenizer.js']
        blocked = ['secret.py', 'a_ToKeN_b.js', 'KEY.py', 'credentials.js']
        self.check(blocked + allowed, allowed, sorted(blocked))
        limit = 'a' * 237 + '.py'
        self.check(['a' + limit, limit], [limit], ['a' + limit])

    def test_special_modules(self):
        for stem in ('setup', 'conftest', 'sitecustomize', 'usercustomize'):
            with self.subTest(stem=stem):
                blocked = [stem.capitalize() + '.py', stem + '.py']
                allowed = [stem + '.js', stem + '_extra.py']
                self.check(blocked + allowed, allowed, blocked)

    def test_duplicates_and_case(self):
        self.reject(['a.py', 'a.py'])
        self.reject(['out.txt', 'a.js', 'out.txt'])
        self.reject(['Mod.js', 'mod.js'])
        self.check(['out.txt', 'a.py', 'OUT.txt', 'A.PY'],
                   ['a.py'], ['A.PY', 'OUT.txt', 'out.txt'])

    def test_selected_limit(self):
        modules = [f'm{i:03}.py' for i in range(256)]
        excluded = ['out.txt', 'setup.py', 'token.js']
        self.check(modules[::-1] + excluded, modules, excluded)
        self.reject(modules + ['m256.py'])


class LayoutTests(unittest.TestCase):
    def check(self, paths, valid=False):
        before = deepcopy(paths)
        with self.subTest(paths=paths):
            if valid:
                self.assertIsNone(validate(paths))
            else:
                with self.assertRaises(ValueError) as caught:
                    validate(paths)
                self.assertIs(type(caught.exception), ValueError)
            self.assertEqual(paths, before)

    def test_valid_layout(self):
        self.check(['a.py'], True)
        self.check(['_A/b2/C/d/e/0.a-b_1.py', 'a/_.md', 'b/_.md',
                    'src/app.js', 'src/app.ts', 'web/x.css', 'index.html',
                    'README.txt', 'config.v2.json'], True)
        self.check(['auth/keynote.py', 'secrets2/tokenizer.js',
                    'builds/environment.txt', 'private.json',
                    'passwordless_credential.authors-key2.md'], True)

    def test_bounds(self):
        paths = [f'{i}.py' for i in range(256)]
        self.check([])
        self.check(paths, True)
        self.check(paths + ['256.py'])
        self.check(['a/' + 'b' * 235 + '.py'], True)
        self.check(['a/' + 'b' * 236 + '.py'])
        self.check(['a/b/c/d/e/f/g.py'])
        self.check([''])
        self.check(['x'])

    def test_types(self):
        for value in (None, 1, 'a.py', ('a.py',), {'a.py'}, {'a.py': 1}):
            self.check(value)
        for value in (None, 0, True, b'a.py', [], {}, {'x'}):
            self.check(['z.py', value])

    def test_raw_paths(self):
        for path in ('/a.py', 'a.py/', 'a//b.py', './a.py', 'a/./b.py',
                     '../a.py', 'a/../b.py', 'a..b/c.py', 'a..b.py',
                     'a..py', 'a\\b.py', 'C:/a.py', '1a/b.py', 'a-b/c.py',
                     'a.b/c.py', 'é/a.py', 'a/中.py', 'a/K.py', '-a.py',
                     '.a.py', '.py', 'a', 'a.', 'a.exe', 'a.PY', 'a.Js',
                     ' a.py', 'a.py ', 'a b.py', 'a\x00.py', 'a.py\n',
                     'a\n/b.py', 'a.py\r\n', 'a.py/other.txt'):
            self.check([path])

    def test_blocked_components(self):
        for name in 'node_modules venv __pycache__ dist build private secrets'.split():
            self.check([f'{name}/a.py'])
            self.check([f'src/{name.upper()}/a.py'])

    def test_sensitive_words(self):
        words = 'secret secrets password passwords credentials token tokens auth key keys env'
        for word in words.split():
            self.check([word + '.json'])
            for sep in '._-':
                self.check([f'src/a{sep}{word.upper()}{sep}b.py'])
        self.check(['a.b.ToKeN.txt'])
        self.check(['EnV-local.js'])

    def test_duplicates(self):
        self.check(['a.py', 'a.py'])
        self.check(['Src/A.py', 'b.md', 'sRC/a.py'])
