"""OSAS 8.5: test_roadmap85.py"""

import unittest
from copy import deepcopy

from roadmap85 import build, choose_ready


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


class ChooseReadyTests(unittest.TestCase):
    def setUp(self):
        self.acs = ['P', 'Z', 'B', 'A', 'D']
        self.deps = {'P': [], 'Z': ['P'], 'B': ['P'],
                     'A': ['P'], 'D': ['Z']}
        self.route = build(self.acs, self.deps, ['P'])

    def check_choice(self, route, failures, revisions, expected):
        args = (route, failures, revisions)
        before = deepcopy(args)
        result = choose_ready(*args)
        self.assertEqual(args, before)
        self.assertEqual(result, expected)

    def test_revision_beats_zero_failure_ordinary_ac(self):
        self.check_choice(self.route, {'Z': 0, 'B': 9, 'A': 0}, {'B'}, 'B')

    def test_fewer_failures_within_each_group(self):
        failures = {'Z': 5, 'B': 2, 'A': 3}
        self.check_choice(self.route, failures, set(), 'B')
        self.check_choice(self.route, failures, {'Z', 'A'}, 'A')

    def test_missing_failures_count_as_zero(self):
        self.check_choice(self.route, {'Z': 1, 'B': 2}, set(), 'A')
        self.check_choice(self.route, {'Z': 1, 'B': 2}, {'Z', 'A'}, 'A')
        self.check_choice(self.route, {'B': 0, 'A': 0}, set(), 'Z')

    def test_ties_preserve_route_order(self):
        failures = {'A': 4, 'B': 4, 'Z': 4}
        self.check_choice(self.route, failures, set(), 'Z')
        self.check_choice(self.route, failures, {'A', 'B'}, 'B')

    def test_pass_and_blocked_revisions_are_excluded(self):
        failures = {'Z': 4, 'B': 3, 'A': 2}
        for revisions in ({'P'}, {'D'}, {'P', 'D'}):
            with self.subTest(revisions=revisions):
                self.check_choice(self.route, failures, revisions, 'A')

    def test_no_ready_ac_after_completion(self):
        route = build(self.acs, self.deps, self.acs)
        self.check_choice(route, {'Z': 1}, set(self.acs), None)


if __name__ == '__main__':
    unittest.main()
