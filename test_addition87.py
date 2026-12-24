import unittest
from copy import deepcopy

import addition87


class InterfaceTests(unittest.TestCase):
    def test_entry(self):
        self.assertTrue(callable(addition87.validate))


class ValidationTests(unittest.TestCase):
    def setUp(self):
        self.existing = ['root.py', 'pkg/Old.js', 'src/lib/readme.md']

    def check(self, create, valid=False, **changes):
        args = dict(create=create, existing=self.existing, edits=[],
                    limit=16, enabled=True)
        args.update(changes)
        before = deepcopy(args)
        with self.subTest(args=before):
            if valid:
                self.assertIsNone(addition87.validate(**args))
            else:
                with self.assertRaises(ValueError):
                    addition87.validate(**args)
            self.assertEqual(args, before)

    def test_permission_and_limits(self):
        self.check([], True, enabled=False, limit=1)
        self.check(['a.py'], True, limit=1)
        self.check(['a.py'], enabled=False)
        four = ['_a2.py', 'pkg/B.js', 'src/lib/c.py', 'd.js']
        self.check(four, True, edits=['root.py'], limit=5)
        self.check(four, edits=['root.py'], limit=4)
        self.check(four + ['e.py'])
        for limit in (17, 100):
            self.check(['a.py'], True, limit=limit)
        edits = [f'edit{i}.py' for i in range(97)]
        existing = self.existing + edits
        self.check(four, True, existing=existing, edits=edits[:96], limit=100)
        self.check(four, existing=existing, edits=edits, limit=100)
        for limit in (0, 101, True, 1.0, '2', None):
            self.check(['a.py'], limit=limit)
        for enabled in (1, 0, 'yes', None):
            self.check([], enabled=enabled)
            self.check(['a.py'], enabled=enabled)

    def test_path_types(self):
        for bad in (None, {}, (), 'a.py', 1, [None], [1], [[]]):
            self.check(bad)
            self.check([], existing=bad)
            self.check([], edits=bad)

    def test_layout_and_module_names(self):
        for path in ('', '../a.py', '/a.py', 'a-b.py', 'a.b.py', '2a.js',
                     'a.ts', 'a.PY', 'é.py', 'a١.js', 'token.py', 'a.py\n'):
            self.check([path])
        self.check(['build/a.py'], existing=['build/b.py'])

    def test_direct_sibling(self):
        for path in ('new/a.py', 'src/a.py', 'pkg/sub/a.py', 'PKG/new.py'):
            self.check([path])
        self.check(['a.py'], existing=['pkg/b.py'])
        self.check(['a.py'], existing=[])

    def test_conflicts(self):
        self.check(['root.py'])
        self.check(['pkg/old.js'])
        self.check(['a.py', 'a.py'])
        self.check(['pkg/A.py', 'pkg/a.py'])
        self.check(['a.py', 'pkg/a.py'], True)

    def test_reserved_names(self):
        for stem in ('__init__', 'conftest', 'setup', 'sitecustomize',
                     'usercustomize'):
            self.check([stem + '.py'])
            self.check(['src/lib/' + stem.upper() + '.py'])
        self.check(['setup.js', 'pkg/setup_extra.py'], True)
