"""Tests for Main batch decisions."""

import unittest
from copy import deepcopy

from cycle85 import decide
from handover88 import checked, count_turns, report, resumed


class ReportTests(unittest.TestCase):
    def setUp(self):
        self.state = {
            'id': 'job',
            'sessions': {'supervisor': 's', 'main': 'm'},
            'receipts': [
                {'tag': 'job-1', 'role': 'supervisor', 'session': 's'},
                {'tag': 'job-2', 'role': 'main', 'session': 'm'},
                {'tag': 'job-3', 'role': 'main', 'session': 'm'},
            ],
            'calls': 3,
            'testHistory': [
                {'draftSha': 'X', 'end': 1, 'status': 'PASS'},
                {'draftSha': 'X', 'end': 3, 'status': 'PASS'},
                {'draftSha': 'Y', 'end': 5, 'status': 'PASS'},
            ],
            'decisions': [{'body': 'private'}, None, 'note', 7],
            'run85': {
                'handoffs': [
                    {'order': 'one', 'sha': 'X', 'at': 2, 'nextAC': 'B'},
                    {'order': 'two', 'sha': 'X', 'at': 4, 'nextAC': 'C'},
                    {'order': 'three', 'sha': 'Y', 'at': 6, 'nextAC': None},
                ],
                'resumeHistory': [{'order': 'one', 'sha': 'X', 'at': 3}],
            },
        }

    def check(self, expected, state):
        with self.subTest(state=state, expected=expected):
            before = deepcopy(state)
            try:
                if expected is ValueError:
                    with self.assertRaises(ValueError):
                        report(state)
                else:
                    self.assertEqual(report(state), expected)
            finally:
                self.assertEqual(state, before)

    def test_verified_summary(self):
        expected = {'roles': {'supervisor': 1, 'main': 2},
                    'snapshots': 2, 'resumes': 1, 'decisions': 4}
        self.check(expected, self.state)
        extra = dict(self.state, approved=True, body='private', snapshots=99,
                     roles={}, resumes=99)
        self.check(expected, extra)
        run85 = {'handoffs': self.state['run85']['handoffs']}
        self.check(dict(expected, resumes=0), dict(self.state, run85=run85))

    def test_empty_summary(self):
        empty = dict(self.state, receipts=[], calls=0, testHistory=[],
                     decisions=[], run85={'handoffs': []})
        self.check({'roles': {'supervisor': 0, 'main': 0},
                    'snapshots': 0, 'resumes': 0, 'decisions': 0}, empty)
        self.check(ValueError, dict(empty, calls=False))

    def test_invalid_evidence(self):
        tests = self.state['testHistory']
        self.check(ValueError, dict(self.state, testHistory=[]))
        self.check(ValueError, dict(self.state, testHistory=[tests[0], tests[2]]))
        failed = [tests[0], dict(tests[1], status='FAIL'), tests[2]]
        self.check(ValueError, dict(self.state, testHistory=failed))
        receipts = self.state['receipts'].copy()
        receipts[1] = dict(receipts[1], session='s')
        self.check(ValueError, dict(self.state, receipts=receipts))
        run85 = self.state['run85']
        entry = run85['resumeHistory'][0]
        for bad in (dict(entry, sha='Y'), dict(entry, order='unknown'),
                    dict(entry, at=4.5)):
            invalid = dict(run85, resumeHistory=[bad])
            self.check(ValueError, dict(self.state, run85=invalid))

    def test_invalid_calls(self):
        for bad in (-1, 0, 2, 4, True, False, 3.0, '3', None, []):
            self.check(ValueError, dict(self.state, calls=bad))
        one = dict(self.state, receipts=self.state['receipts'][:1], calls=True)
        self.check(ValueError, one)

    def test_missing_fields_and_invalid_containers(self):
        for field in self.state:
            incomplete = self.state.copy()
            del incomplete[field]
            self.check(ValueError, incomplete)
        for bad in (None, [], 'state', 1):
            self.check(ValueError, bad)
            self.check(ValueError, dict(self.state, run85=bad))
        self.check(ValueError, dict(self.state, run85={}))
        self.check(ValueError, dict(self.state, sessions=[]))
        self.check(ValueError, dict(self.state, id=' '))
        for bad in (None, {}, (), '', False):
            for field in ('receipts', 'testHistory', 'decisions'):
                self.check(ValueError, {**self.state, field: bad})
            for field in ('handoffs', 'resumeHistory'):
                run85 = {**self.state['run85'], field: bad}
                self.check(ValueError, dict(self.state, run85=run85))


class ResumedTests(unittest.TestCase):
    def setUp(self):
        self.first = {'order': 'one', 'sha': 'draft-X', 'at': 1, 'nextAC': 'B'}
        self.middle = {'order': 'two', 'sha': 'draft-Y', 'at': 2, 'nextAC': None}
        self.last = {'order': 'three', 'sha': 'draft-X', 'at': 4, 'nextAC': 'C'}
        self.handoffs = [self.first, self.middle, self.last]
        self.start = {'order': 'one', 'sha': 'draft-X', 'at': 1}
        self.finish = {'order': 'three', 'sha': 'draft-X', 'at': 4}

    def check(self, expected, *args):
        with self.subTest(args=args, expected=expected):
            before = deepcopy(args)
            try:
                if expected is ValueError:
                    with self.assertRaises(ValueError):
                        resumed(*args)
                else:
                    self.assertEqual(resumed(*args), expected)
            finally:
                self.assertEqual(args, before)

    def test_ordered_subsequence_and_boundaries(self):
        self.check(0, [], [])
        self.check(0, self.handoffs, [])
        self.check(1, self.handoffs, [self.start])
        self.check(1, self.handoffs, [dict(self.start, at=1.5)])
        self.check(1, self.handoffs, [dict(self.finish, at=10 ** 400)])
        self.check(2, self.handoffs, [dict(self.start, at=2), self.finish])
        tied = [dict(self.first, extra={'notes': []}), dict(self.last, at=1)]
        self.check(2, tied, [self.start, dict(self.finish, at=1.0, extra=True)])

    def test_invalid_correspondence(self):
        self.check(ValueError, [], [self.start])
        self.check(ValueError, self.handoffs, [self.start, self.start])
        tied = [self.first, dict(self.last, at=1)]
        self.check(ValueError, tied, [dict(self.finish, at=1), self.start])
        self.check(ValueError, self.handoffs, [dict(self.start, order='unknown')])
        self.check(ValueError, self.handoffs, [dict(self.start, sha='draft-Y')])
        self.check(ValueError, self.handoffs, [dict(self.start, at=0.9)])
        self.check(ValueError, self.handoffs, [dict(self.start, at=2.1), self.finish])
        self.check(ValueError, self.handoffs, [dict(self.finish, at=3.9)])
        blocked = {'order': 'two', 'sha': 'draft-Y', 'at': 2}
        self.check(ValueError, self.handoffs, [blocked])
        self.check(ValueError, [dict(self.first, nextAC=None)], [self.start])

    def test_invalid_handoffs(self):
        self.check(ValueError, [self.first, dict(self.last, order='one')], [])
        self.check(ValueError, [self.last, self.first], [])
        for field in self.first:
            incomplete = self.first.copy()
            del incomplete[field]
            self.check(ValueError, [incomplete], [])
        for bad in ('', ' \t', False, 1, [], {}):
            invalid = dict(self.last, nextAC=bad)
            self.check(ValueError, [self.first, invalid], [self.start])
        for bad in ('', ' ', None, 1, []):
            self.check(ValueError, [dict(self.first, order=bad)], [])
            self.check(ValueError, [dict(self.first, sha=bad)], [])

    def test_invalid_history_and_types(self):
        for bad in (None, {}, (), 'records', [None], [[]]):
            self.check(ValueError, bad, [])
            self.check(ValueError, self.handoffs, bad)
        for field in self.start:
            incomplete = self.start.copy()
            del incomplete[field]
            self.check(ValueError, self.handoffs, [incomplete])
        for bad in ('', ' ', None, 1, []):
            self.check(ValueError, self.handoffs, [dict(self.start, order=bad)])
            self.check(ValueError, self.handoffs, [dict(self.start, sha=bad)])
        for bad in (True, False, None, '1', [], float('nan'),
                    float('inf'), float('-inf')):
            self.check(ValueError, [dict(self.first, at=bad)], [])
            self.check(ValueError, self.handoffs, [dict(self.start, at=bad)])
        self.check(ValueError, self.handoffs, [self.finish, self.start])


class CheckedTests(unittest.TestCase):
    def setUp(self):
        self.first = {'order': 'one', 'sha': 'draft-X', 'at': 2}
        self.second = {'order': 'two', 'sha': 'draft-Y', 'at': 3}
        self.x = {'draftSha': 'draft-X', 'end': 1, 'status': 'PASS'}
        self.y = {'draftSha': 'draft-Y', 'end': 1, 'status': 'PASS'}

    def check(self, expected, *args):
        with self.subTest(args=args, expected=expected):
            before = deepcopy(args)
            try:
                if expected is ValueError:
                    with self.assertRaises(ValueError):
                        checked(*args)
                else:
                    self.assertEqual(checked(*args), expected)
            finally:
                self.assertEqual(args, before)

    def test_ordered_evidence(self):
        self.check(0, [], [])
        self.check(0, [], [self.x])
        self.check(2, [self.first, self.second], [self.x, self.y])
        repeat = dict(self.first, order='repeat', extra={'notes': []})
        passes = [dict(self.x, end=2), dict(self.x, end=2.0, extra=True)]
        self.check(1, [self.first, repeat], passes)
        tests = [self.y, dict(self.x, status='FAIL'), *passes,
                 dict(self.y, end=2.5), dict(self.x, end=4)]
        self.check(2, [self.first, repeat, self.second], tests)
        self.check(1, [dict(self.first, at=10 ** 400)],
                   [dict(self.x, end=10 ** 400)])

    def test_missing_or_mismatched_evidence(self):
        self.check(ValueError, [self.first], [])
        self.check(ValueError, [self.first], [self.y])
        self.check(ValueError, [self.first], [dict(self.x, end=2.1)])
        for status in ('FAIL', 'pass', 'PASS ', 'PENDING'):
            self.check(ValueError, [self.first], [dict(self.x, status=status)])
        repeat = dict(self.first, order='repeat')
        self.check(ValueError, [self.first, repeat], [self.x])
        self.check(ValueError, [self.first, self.second], [self.y, self.x])
        self.check(ValueError, [self.first, self.second], [self.x, self.x])
        duplicate = dict(self.second, order='one')
        self.check(ValueError, [self.first, duplicate], [self.x, self.y])

    def test_invalid_timeline(self):
        self.check(ValueError, [self.second, self.first], [self.y, self.x])
        self.check(ValueError, [self.first], [self.x, dict(self.y, end=0)])
        for bad in (True, False, None, '1', [], float('nan'),
                    float('inf'), float('-inf')):
            self.check(ValueError, [dict(self.first, at=bad)], [dict(self.x, end=0)])
            self.check(ValueError, [self.first], [dict(self.x, end=bad)])
            self.check(ValueError, [], [dict(self.x, end=bad)])

    def test_invalid_records(self):
        for bad in (None, {}, (), 'records', [None], [[]]):
            self.check(ValueError, bad, [self.x])
            self.check(ValueError, [], bad)
        for field in self.first:
            incomplete = self.first.copy()
            del incomplete[field]
            self.check(ValueError, [incomplete], [self.x])
        for field in self.x:
            incomplete = self.x.copy()
            del incomplete[field]
            self.check(ValueError, [self.first], [self.x, incomplete])
        for bad in ('', ' \t', None, 1, []):
            self.check(ValueError, [dict(self.first, order=bad)], [self.x])
            self.check(ValueError, [dict(self.first, sha=bad)], [self.x])
            self.check(ValueError, [self.first], [self.x, dict(self.y, draftSha=bad)])
        for bad in ('', None, 1, []):
            self.check(ValueError, [self.first], [self.x, dict(self.y, status=bad)])


class CountTurnsTests(unittest.TestCase):
    def setUp(self):
        self.sessions = {'supervisor': 's', 'main': 'm'}
        self.first = {'tag': 'job-1', 'role': 'main', 'session': 'm'}
        self.second = {'tag': 'job-2', 'role': 'main', 'session': 'm'}

    def check(self, expected, *args):
        with self.subTest(args=args, expected=expected):
            before = deepcopy(args)
            try:
                if expected is ValueError:
                    with self.assertRaises(ValueError):
                        count_turns(*args)
                else:
                    self.assertEqual(count_turns(*args), expected)
            finally:
                self.assertEqual(args, before)

    def test_role_counts(self):
        self.check({'supervisor': 0, 'main': 0}, 'job', [], self.sessions)
        receipts = [self.first, self.second]
        self.check({'supervisor': 0, 'main': 2}, 'job', receipts, self.sessions)
        receipts.append({'tag': 'job-3', 'role': 'supervisor', 'session': 's',
                         'extra': {'notes': []}})
        self.check({'supervisor': 1, 'main': 2}, 'job', receipts, self.sessions)

    def test_invalid_tags(self):
        for tag in ('other-1', 'job-0', 'job-01', 'job-1 ', 'job-2', None, 1):
            self.check(ValueError, 'job', [dict(self.first, tag=tag)], self.sessions)
        for receipts in ([self.first, self.first], [self.second, self.first],
                         [self.first, dict(self.second, tag='job-3')]):
            self.check(ValueError, 'job', receipts, self.sessions)

    def test_invalid_receipts(self):
        for field in self.first:
            incomplete = self.first.copy()
            del incomplete[field]
            self.check(ValueError, 'job', [incomplete], self.sessions)
        for role in ('other', 'supervisor', '', None, []):
            self.check(ValueError, 'job', [dict(self.first, role=role)], self.sessions)
        for session in ('s', 'unknown', ' ', None, []):
            bad = dict(self.second, session=session)
            self.check(ValueError, 'job', [self.first, bad], self.sessions)
        for receipts in (None, {}, (self.first,), [None], [[]], ['job-1']):
            self.check(ValueError, 'job', receipts, self.sessions)

    def test_invalid_job_and_sessions(self):
        for bad in ('', ' \t', None, 1, []):
            self.check(ValueError, bad, [], self.sessions)
            for role in self.sessions:
                self.check(ValueError, 'job', [], {**self.sessions, role: bad})
        for sessions in (None, [], {}, {'main': 'm'}, {'supervisor': 's'},
                         dict(self.sessions, extra='x'), dict(self.sessions, main='s')):
            self.check(ValueError, 'job', [], sessions)


A = 'a' * 64
B = 'b' * 64
C = '0123456789abcdef' * 4


class DecideTests(unittest.TestCase):
    def check(self, expected, *args):
        with self.subTest(args=args, expected=expected):
            before = deepcopy(args)
            try:
                if expected is ValueError:
                    with self.assertRaises(ValueError):
                        decide(*args)
                else:
                    self.assertEqual(decide(*args), expected)
            finally:
                self.assertEqual(args, before)

    def test_cycles(self):
        self.check('CYCLE', [A, B, C, C, B, B], A, True, 0, True)
        self.check('CYCLE', [A, B, C], B, True, 1, True)
        self.check('CYCLE', [A], A, True, 0, True)
        self.check('CYCLE', [A] * 4, A, True, 2, True)

    def test_stall_window(self):
        self.check('CONTINUE', [A], A, False, 0, False)
        self.check('CONTINUE', [A] * 3, A, False, 1, False)
        self.check('CONTINUE', [A] * 3, A, False, 0, True)
        self.check('REPLAN', [A] * 4, A, False, 0, False)
        self.check('ESCALATE', [A] * 4, A, False, 1, False)
        self.check('ESCALATE', [B] + [A] * 6, A, False, 3, False)
        self.check('HOLD', [A] * 4, A, False, 0, True)
        self.check('HOLD', [B] + [A] * 4, A, False, 2, True)

    def test_progress_and_interruption(self):
        self.check('CONTINUE', [A, B, B], C, True, 0, True)
        self.check('CONTINUE', [A] * 6, B, True, 2, True)
        self.check('CONTINUE', [A] * 5 + [B] * 3, B, False, 2, False)
        self.check('CONTINUE', [A, A, B, A, A], A, False, 0, True)

    def test_invalid_digests(self):
        for history in ([], (A,), A, None):
            self.check(ValueError, history, A, False, 0, False)
        for bad in (None, 1, [], b'a' * 64, '', A[:-1], A + '0',
                    A.upper(), 'g' * 64, '０' * 64, A + '\n'):
            self.check(ValueError, [A], bad, True, 0, True)
            self.check(ValueError, [B, bad, A], A, True, 0, True)
            self.check(ValueError, [bad] + [A] * 4, A, False, 0, False)

    def test_invalid_state(self):
        for bad in (0, 1, None, 'false'):
            self.check(ValueError, [A], A, bad, 0, True)
            self.check(ValueError, [A], A, False, 0, bad)
        for bad in (-1, True, False, 0.0, '1', None):
            self.check(ValueError, [A], A, True, bad, True)
        self.check(ValueError, [A], A, True, 0, False)
        self.check(ValueError, [A], B, True, 0, False)
        self.check(ValueError, [A], B, False, 0, False)
        self.check(ValueError, [A, B], A, False, 0, True)


if __name__ == '__main__':
    unittest.main()
