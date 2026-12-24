import unittest
from copy import deepcopy
from memory82 import apply_change as apply, validate_book as check


class Memory(unittest.TestCase):
    def setUp(self):
        self.b = dict(scope='ab12'*6, rev=0, items={})
        self.c = dict(op='add', key='x', rev=0, confirm=True,
                      kind='fact', text='old', source='owner')
        self.f = dict(op='forget', key='x', rev=1, confirm=True)

    def bad(self, *args):
        before = deepcopy(args)
        self.assertRaises(ValueError, check if len(args) == 1 else apply, *args)
        self.assertEqual(args, before)

    def test_changes(self):
        b, c = self.b, self.c
        before = deepcopy((b, c))
        a = apply(b, c, 7)
        self.assertEqual((b, c), before)
        item = dict(kind='fact', text='old', source='owner', at=7, version=1)
        self.assertEqual(a, dict(b, rev=1, items={'x': item}))
        self.assertIsNone(check(a))
        r = apply(a, dict(c, op='replace', rev=1, text='new', source='edit'), 9)
        self.assertEqual(r['items']['x'], dict(item, text='new', source='edit', at=9, version=2))
        self.assertEqual(a['items']['x'], item)
        self.assertEqual(apply(r, dict(self.f, rev=2), 10), dict(b, rev=3))
        self.assertIn('x', r['items'])
        other = apply(a, dict(c, key='y', rev=1), 8)
        self.assertIsNot(other['items']['x'], a['items']['x'])
        self.assertNotIn('y', a['items'])

    def test_rejections(self):
        b, c = self.b, self.c
        a = apply(b, c, 1)
        for k, values in dict(confirm=[False, 1, None], rev=[False, 1, 0.0],
                key=['', 'A', '1a', 'a'*49, [], 'a\n'], kind=['bad', []],
                text=[' ', 'a\0', 'x'*401, None], source=['\t', '\0', 's'*161, 1],
                op=['replace', 'bad', []], extra=[1]).items():
            for v in values:
                self.bad(b, dict(c, **{k: v}), 1)
        for k in c:
            self.bad(b, {n: v for n, v in c.items() if n != k}, 1)
        for n in (True, 0, -1, 1.0):
            self.bad(a, self.f, n)
        self.bad(a, dict(c, rev=1), 2)
        self.bad(b, dict(self.f, rev=0), 1)
        self.bad(a, dict(self.f, text='old'), 2)
        self.bad(a, dict(self.f, rev=True), 2)
        self.bad(a, dict(self.f, confirm=1), 2)

    def test_book(self):
        b, c = self.b, self.c
        for d in (None, {}, dict(b, extra=0), dict(b, rev=True), dict(b, rev=-1),
                  dict(b, items=[]), dict(b, scope='A'*24), dict(b, scope='a'*23)):
            self.bad(d)
        g = dict(b, scope='global')
        apply(g, dict(c, kind='preference'), 1)
        for kind in ('fact', 'decision', 'open'):
            apply(b, dict(c, kind=kind), 1)
            self.bad(g, dict(c, kind=kind), 1)
        a = apply(b, c, 1)
        item = a['items']['x']
        for patch in ({'version': True}, {'version': 2}, {'version': 0},
                      {'at': True}, {'at': 0}, {'extra': 1}, {'source': ''}):
            self.bad(dict(a, items={'x': item | patch}), self.f, 2)
        self.bad(dict(a, items={'x': {}}))
        full = apply(b, dict(c, key='a-'*24, text='x'*400, source='s'*160), 1)
        for i in range(1, 12):
            full = apply(full, dict(c, rev=i, key='k'+str(i)), 1)
        self.bad(full, dict(c, rev=12), 1)
