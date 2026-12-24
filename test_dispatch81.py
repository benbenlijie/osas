"""OSAS 8.1: test_dispatch81.py"""
import unittest
from copy import deepcopy

from dispatch81 import validate_dispatch


class DispatchTests(unittest.TestCase):
    def setUp(self):
        self.step = dict(ac='AC01', issue='timing', number=1)
        self.order = dict(ac='AC01', issue='timing', actor='main',
                          method='trace', basis=['old'], impact='定位延迟')
        self.closed = {}
        self.failed = []

    def check(self, valid, **changes):
        args = (dict(self.order, **changes), self.step, self.closed,
                ['old', 'new'], self.failed)
        before = deepcopy(args)
        if valid:
            self.assertIsNone(validate_dispatch(*args))
        else:
            self.assertRaises(ValueError, validate_dispatch, *args)
        self.assertEqual(args, before)

    def test_closed(self):
        self.closed['timing'] = ['old']
        self.check(False)
        self.step['number'] = 2
        self.check(False, method='sample', impact='重新定位')
        self.check(False, number=2)
        self.check(False, basis=['old', 'unknown'])
        self.check(True, basis=['old', 'new'])

    def test_change_method(self):
        self.failed = ['trace']
        self.check(True)
        self.failed.append('trace')
        self.check(False)
        self.check(True, method='sample-2')
        self.failed.insert(1, 'sample')
        self.check(False)

    def test_fields(self):
        self.check(True)
        self.check(True, method='a', impact='x')
        self.check(True, method='a' * 48, impact='x' * 500)
        bad = {'actor': ['supervisor', None], 'ac': ['AC02', 1],
               'issue': ['timing ', []], 'method': [None, '', 'A', '1a',
               '-a', 'a_b', 'a\n', 'a' * 49], 'impact': [1, '', ' \t', 'x' * 501],
               'basis': [None, [], 'old', ('old',), [[]], [1], ['unknown'],
                         ['old', 'old']]}
        for key, values in bad.items():
            for value in values:
                with self.subTest(key=key, value=value):
                    self.check(False, **{key: value})
        del self.order['impact']
        self.check(False)
        self.assertRaises(ValueError, validate_dispatch, [], self.step, {}, [], [])
