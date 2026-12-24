"""OSAS 8.5: test_runway85.py"""

import unittest
from copy import deepcopy

from activity88 import measure
from runway85 import budget, capacity, needed


class BudgetTests(unittest.TestCase):
    def test_modes(self):
        self.assertEqual(budget(True), {
            'minutes': 1440, 'maxCalls': 1440, 'interval': 15, 'callCeiling': 4800,
        })
        self.assertEqual(budget(False), {
            'minutes': 480, 'maxCalls': 80, 'interval': 15, 'callCeiling': 80,
        })

    def test_invalid_extended(self):
        for value in (0, 1, 0.0, 'True', None):
            with self.subTest(value=value):
                self.assertRaises(ValueError, budget, value)

    def test_independent_results(self):
        for extended in (True, False):
            with self.subTest(extended=extended):
                first = budget(extended)
                second = budget(extended)
                self.assertIsNot(first, second)
                first['interval'] = 0
                self.assertEqual(second['interval'], 15)
                self.assertEqual(budget(extended)['interval'], 15)


class ActivityTests(unittest.TestCase):
    def test_classification(self):
        cases = (
            (0, 10, [[2, 6], [3, 4]], [[4, 8]], [[-1, 9]], (10, 4, 2, 3, 1)),
            (2, 12, [[9, 15], [5, 5], [-2, 4]], [[6, 10], [3, 7]],
             [[12, 15], [-3, 1]], (10, 5, 5, 0, 0)),
            (0, 10, [[5, 7], [2, 6]], [[1, 9]], [[0, 10]], (10, 5, 3, 2, 0)),
            (0, 10, [], [], [[4, 12], [-1, 6]], (10, 0, 0, 10, 0)),
            (2, 9, [], [], [], (7, 0, 0, 0, 7)),
            (3, 3, [[1, 5]], [], [], (0, 0, 0, 0, 0)),
            (0.25, 1.25, [[0.25, 0.375]], [[0.375, 0.625]],
             [[0.625, 1]], (1, 0.125, 0.25, 0.375, 0.25)),
        )
        keys = ('wallSeconds', 'requestSeconds', 'testSeconds', 'waitSeconds', 'otherSeconds')
        for *args, expected in cases:
            with self.subTest(args=args):
                original = deepcopy(args)
                result = measure(*args)
                self.assertEqual(args, original)
                self.assertEqual(result, dict(zip(keys, expected)))
                self.assertEqual(sum(result[key] for key in keys[1:]), result['wallSeconds'])

    def test_invalid_times(self):
        self.assertRaises(ValueError, measure, 2, 1, [], [], [])
        for value in (True, False, '1', None, float('nan'), float('inf'), -float('inf')):
            with self.subTest(value=value):
                self.assertRaises(ValueError, measure, value, 10, [], [], [])
                self.assertRaises(ValueError, measure, 0, value, [], [], [])
                self.assertRaises(ValueError, measure, 0, 10, [[value, 2]], [], [])
                self.assertRaises(ValueError, measure, 0, 10, [], [[0, value]], [])

    def test_invalid_intervals(self):
        for invalid in (None, (), '12', [1], [(1, 2)], [[]], [[1]], [[1, 2, 3]], [[15, 12]]):
            for index in range(3):
                with self.subTest(invalid=invalid, index=index):
                    groups = [[], [], []]
                    groups[index] = invalid
                    self.assertRaises(ValueError, measure, 0, 10, *groups)


class CapacityTests(unittest.TestCase):
    def test_budget_boundaries(self):
        cases = (
            (0, 3, False, False, 0),
            (6, 3, False, False, 0),
            (7, 3, False, False, 1),
            (7, 3, False, True, 0),
            (8, 3, False, True, 1),
            (20, 3, True, False, 2),
            (21, 3, True, False, 3),
            (70, 10, True, True, 9),
            (71, 10, True, True, 10),
            (80, 2, False, False, 2),
            (81, 10, True, True, 10),
            (240, 3, False, True, 3),
            (1440, 10, True, False, 10),
            (4800, 10, True, True, 10),
        )
        for *args, expected in cases:
            with self.subTest(args=args):
                self.assertEqual(capacity(*args), expected)

    def test_invalid_inputs(self):
        for left in (-1, 4801, True, False, 7.0, '7', None):
            with self.subTest(left=left):
                self.assertRaises(ValueError, capacity, left, 2, False, False)
        for n in (0, 11, True, False, 1.0, '1', None):
            with self.subTest(n=n):
                self.assertRaises(ValueError, capacity, 0, n, False, False)
        for value in (0, 1, None, 'True'):
            with self.subTest(value=value):
                self.assertRaises(ValueError, capacity, 0, 2, value, False)
                self.assertRaises(ValueError, capacity, 0, 2, False, value)


class NeededTests(unittest.TestCase):
    def test_request_counts(self):
        cases = (
            (1, False, False, 7),
            (1, False, True, 8),
            (1, True, False, 7),
            (1, True, True, 8),
            (3, True, False, 21),
            (10, False, False, 61),
            (10, False, True, 62),
            (10, True, False, 70),
            (10, True, True, 71),
        )
        for n, paced, due, expected in cases:
            with self.subTest(n=n, paced=paced, due=due):
                self.assertEqual(needed(n, paced, due), expected)

    def test_invalid_n(self):
        for n in (-1, 0, 11, True, False, 1.0, '1', None):
            with self.subTest(n=n):
                with self.assertRaises(ValueError):
                    needed(n, False, False)

    def test_invalid_flags(self):
        for value in (0, 1, 0.0, 'False', None):
            for paced, due in ((value, False), (True, value)):
                with self.subTest(paced=paced, due=due):
                    with self.assertRaises(ValueError):
                        needed(2, paced, due)


class SnapshotTests(unittest.TestCase):
    def test_timing_boundaries(self):
        from timing813 import snapshot

        cases = (
            (900, 98, None, (700, False, 0, 602, False, None)),
            (900, 399.75, 100, (700, False, 299, 301, False, 100)),
            (900, 400, 400, (700, False, 300, 300, True, 400)),
            (900, 400, None, (700, False, 300, 300, True, None)),
            (900, 400, 99.75, (700, False, 300, 300, True, None)),
            (900, 400, 400.25, (700, False, 300, 300, True, None)),
            (900, 699.75, 699.5, (700, False, 599, 1, True, 699.5)),
            (900, 700, 700, (700, False, 600, 0, True, 700)),
            (900, 701.5, 701, (700, False, 601, 0, True, 701)),
            (350.5, 350.25, 350, (350.5, True, 250, 1, False, 350)),
            (350.5, 350.5, None, (350.5, True, 250, 0, False, None)),
            (700, 400, 250.5, (700, True, 300, 300, True, 250.5)),
        )
        keys = ('cutoff', 'projectLimited', 'elapsed', 'remaining', 'long', 'lastOutput')
        for deadline, now, last_output, expected in cases:
            with self.subTest(deadline=deadline, now=now, last_output=last_output):
                state = {
                    'pending': {'at': 100, 'role': 'main'},
                    'deadline': deadline,
                    'config': {'requestMinutes': 10},
                }
                original = deepcopy(state)
                result = snapshot(state, now, last_output)
                self.assertEqual(state, original)
                self.assertEqual(result, dict(zip(keys, expected)))
