"""OSAS 8.5: test_roadmap85.py"""

import unittest
from copy import deepcopy

from roadmap85 import build


class UnhashableStr(str):
    __hash__ = None


class RoadmapTests(unittest.TestCase):
    def setUp(self):
        self.acs = ['A', 'B', 'C', 'D', 'E']
        self.deps = {'A': [], 'B': ['A'], 'C': ['A'],
                     'D': ['C', 'B'], 'E': ['D']}

    def check(self, passed, next_ac, expected):
        args = (self.acs, self.deps, passed)
        before = deepcopy(args)
        result = build(*args)
        self.assertEqual(args, before)
        rows = [dict(ac=ac, state=state, waiting=waiting)
                for ac, state, waiting in expected]
        self.assertEqual(result, dict(nextAC=next_ac, rows=rows))

    def test_branches_and_waiting_order(self):
        self.check(['A'], 'B', [
            ('A', 'PASS', []), ('B', 'READY', []), ('C', 'READY', []),
            ('D', 'BLOCKED', ['C', 'B']), ('E', 'BLOCKED', ['D'])])
        self.check(['D', 'B', 'A'], 'C', [
            ('A', 'PASS', []), ('B', 'PASS', []), ('C', 'READY', []),
            ('D', 'BLOCKED', ['C']), ('E', 'BLOCKED', ['D'])])

    def test_completion_and_transitive_rollback(self):
        self.check(['E', 'C', 'D', 'B', 'A'], None,
                   [(ac, 'PASS', []) for ac in self.acs])
        self.check(['E', 'C', 'D', 'B'], 'A', [
            ('A', 'READY', []), ('B', 'BLOCKED', ['A']),
            ('C', 'BLOCKED', ['A']), ('D', 'BLOCKED', ['C', 'B']),
            ('E', 'BLOCKED', ['D'])])

    def test_invalid_inputs(self):
        acs = ['A', 'B']
        deps = {'A': [], 'B': ['A']}
        unhashable = UnhashableStr('A')
        cases = [
            ([unhashable, 'B'], deps, []),
            (acs, dict(deps, B=[unhashable]), []),
            (acs, deps, [unhashable]),
            ([], {}, []), (tuple(acs), deps, []), (None, deps, []),
            (['A', 'A'], {'A': []}, []), ([''], {'': []}, []),
            ([' \t'], {' \t': []}, []), ([1], {1: []}, []),
            ([[]], {}, []), (acs, [], []), (acs, None, []),
            (acs, {'A': []}, []), (acs, dict(deps, X=[]), []),
            (acs, {'A': [], 'X': []}, []),
            (acs, {'A': ['B'], 'B': []}, []),
        ]
        for bad in (None, 'A', ('A',), ['A', 'A'], ['X'], [1], [[]], [{}]):
            cases.append((acs, dict(deps, B=bad), []))
            cases.append((acs, deps, bad))
        cases.append((acs, dict(deps, B=['B']), []))
        for args in cases:
            with self.subTest(args=args):
                before = deepcopy(args)
                with self.assertRaises(ValueError):
                    build(*args)
                self.assertEqual(args, before)


if __name__ == '__main__':
    unittest.main()
