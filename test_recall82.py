"""OSAS 8.2: test_recall82.py"""
import unittest
from copy import deepcopy
from recall82 import recall, validate_usage

P, Q = 'a' * 24, 'b' * 24
A = dict(scope=P, key='x', kind='decision', text='yes', source='owner', at=1, version=1)
B = dict(A, scope=Q, text='no')
G = dict(A, scope='global', kind='preference', text='no')
H = dict(G, key='y')


class RecallTests(unittest.TestCase):
    def bad(self, fn, *args):
        before = deepcopy(args)
        with self.subTest(args=args):
            self.assertRaises(ValueError, fn, *args)
            self.assertEqual(args, before)

    def test_selection(self):
        for rows in ([A, B, G, H], [H, G, B, A]):
            before = deepcopy(rows)
            self.assertEqual(recall(Q, rows, False), {'P:x': B})
            self.assertEqual(recall(P, rows, False), {'P:x': A})
            pool = recall(P, rows, True)
            self.assertEqual(pool, {'P:x': A, 'G:y': H})
            self.assertIsNot(pool['P:x'], A)
            self.assertIsNot(pool['G:y'], H)
            self.assertEqual(rows, before)
        self.assertEqual(recall(P, [B, G], True), {'G:x': G})
        self.assertEqual(recall(P, [B, G], False), {})

    def test_invalid(self):
        for p in (P.upper(), P[1:], P+'0', 'g'*24, None):
            self.bad(recall, p, [], False)
        self.bad(recall, P, (), False)
        self.bad(recall, P, [], 1)
        for r in (A, B, G):
            self.bad(recall, P, [r, r], False)
        for r in (None, {}, dict(B, extra=1), dict(A, scope='global')):
            self.bad(recall, P, [r], False)
        for field, values in dict(scope=['bad', []], key=['', 'X', '1', 'a_', 'a'*49, None],
                                  kind=['bad', []], text=[' ', 1], source=['', None],
                                  at=[True, 0, 1.5], version=[False, -1, '1']).items():
            for v in values:
                self.bad(recall, P, [dict(B, **{field: v})], False)
        for kind in ('fact', 'open'):
            r = dict(A, kind=kind, key='a-'+'0'*46)
            self.assertEqual(recall(P, [r], False), {'P:'+r['key']: r})

    def test_usage(self):
        pool = recall(P, [A, H], True)
        for use in ('apply', 'context', 'override'):
            n = dict(use=use, why='据'*240)
            notes = dict.fromkeys(pool, n)
            before = deepcopy((notes, pool))
            self.assertIsNone(validate_usage(notes, pool))
            self.assertEqual((notes, pool), before)
        self.assertIsNone(validate_usage({}, {}))
        for x in ([], {}, {'P:x': n}, dict(notes, fake=n), {'P:x': n, 'G:x': n}):
            self.bad(validate_usage, x, pool)
        for x in (None, {'use': 'apply'}, dict(n, extra=1), dict(n, use='bad'),
                  dict(n, use=[]), dict(n, why=' '), dict(n, why=1), dict(n, why='据'*241)):
            self.bad(validate_usage, {'P:x': n, 'G:y': x}, pool)

    def test_usage_reason(self):
        pool = recall(P, [A], False)
        labels = ('apply', 'context', 'override')
        for use in labels:
            for label in labels:
                for why in (label, ' ' + label + ' ', '\t' + label + '\n'):
                    self.bad(validate_usage, {'P:x': dict(use=use, why=why)}, pool)
            for why in ('\x00依据', '依\x00据', '依据\x00', ' ' + '据'*239 + ' '):
                self.bad(validate_usage, {'P:x': dict(use=use, why=why)}, pool)
            for why in ('采用 apply 对应的规则', ' context 仅提供背景 ',
                        '\t本次要求优先，故选择 override\n', ' ' + '据'*238 + ' '):
                with self.subTest(use=use, why=why):
                    notes = {'P:x': dict(use=use, why=why)}
                    before = deepcopy((notes, pool))
                    self.assertIsNone(validate_usage(notes, pool))
                    self.assertEqual((notes, pool), before)
