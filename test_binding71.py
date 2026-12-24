"""OSAS Alpha 7.1 · test_binding71.py · 异常恢复之前的身份核验"""
import unittest
from copy import deepcopy
from hashlib import sha256

from binding71 import eligible
from ledger89 import tail


def event(kind, turn_id):
    return dict(kind=kind, id=turn_id)


class TestLedger(unittest.TestCase):
    def test_complete_turns(self):
        first = [event('start', 'a'), event('done', 'a')]
        middle = [event('start', 'b'), event('abort', 'b')]
        last = [event('start', ' c '), event('done', ' c ')]
        for rows, expected in ((first, ('a', 1)),
                               (first + middle + last, (' c ', 3))):
            with self.subTest(rows=rows):
                before = deepcopy(rows)
                result = tail(rows)
                self.assertIsInstance(result, tuple)
                self.assertEqual(result, expected)
                self.assertEqual(rows, before)

    def check_invalid(self, rows):
        with self.subTest(rows=rows):
            before = deepcopy(rows)
            with self.assertRaises(ValueError):
                tail(rows)
            self.assertEqual(rows, before)

    def test_invalid_input(self):
        start, done = event('start', 'a'), event('done', 'a')
        for rows in (None, 1, 'rows', {}, [], (start, done)):
            self.check_invalid(rows)
        for row in (None, 1, 'start', [], {}, {'kind': 'start'}, {'id': 'a'},
                    dict(start, extra=True), {'kind': 'start', 'other': 'a'}):
            self.check_invalid([row, done])
        for kind in (None, 1, [], {}, '', 'finish', 'START'):
            self.check_invalid([event(kind, 'a'), done])
            self.check_invalid([start, event(kind, 'a'),
                                event('start', 'b'), event('done', 'b')])
        for turn_id in (None, 1, True, [], {}, '', ' \t\n'):
            self.check_invalid([event('start', turn_id), event('done', turn_id)])

    def test_invalid_history(self):
        a, b = event('start', 'a'), event('start', 'b')
        da, db = event('done', 'a'), event('done', 'b')
        abort = event('abort', 'a')
        for rows in ([da], [abort], [a], [a, da, b], [a, abort],
                     [b, db, a, abort], [a, db], [b, abort],
                     [a, b, db, da], [a, a, da, da], [a, da, da],
                     [a, abort, da], [a, da, abort], [a, da, a, da],
                     [a, abort, b, db, a, da], [a, da, b, db, a, da],
                     [a, event('done', ' a ')]):
            self.check_invalid(rows)
            if rows[-1] != abort or rows not in ([a, abort], [b, db, a, abort]):
                self.check_invalid(rows + [event('start', 'z'), event('done', 'z')])


class TestBinding(unittest.TestCase):
    def test_work(self):
        self.check('WORK', 'main', 'supervisor')

    def test_review(self):
        self.check('REVIEW', 'supervisor', 'main')

    def check(self, phase, role, other):
        p = dict(phase=phase, role=role, inputSha=sha256(b'"p"').hexdigest())
        d = dict(errorCount=1, completedMessageSha=sha256(b'ok').hexdigest())
        s = dict(status='RECONCILE', phase=phase, deadline=10, pending=p,
                 config={'target': {'kind': 'patch'}, role: 'codex'},
                 sessions=dict(main='m', supervisor='s'), diagnostic=d)
        r = dict(request=p.copy(), session=s['sessions'][role], prompt='p', reply='ok')
        self.assertTrue(eligible(s, r, 9))
        for bad in (dict(session=s['sessions'][other]), dict(prompt='x'),
                    dict(reply='x'), dict(reply=''), dict(request={})):
            with self.subTest(change=bad):
                self.assertFalse(eligible(s, r | bad, 9))
        timeout = dict(s, diagnostic=dict(errorCount=1))
        self.assertFalse(eligible(timeout, r, 9))
        self.assertFalse(eligible(timeout, dict(r, reply=''), 9))
        q = dict(p, phase='REVIEW' if phase == 'WORK' else 'WORK')
        self.assertFalse(eligible(dict(s, pending=q), dict(r, request=q), 9))
        self.assertFalse(eligible(dict(s, diagnostic=dict(d, errorCount=True)), r, 9))
        self.assertFalse(eligible(s, r, 10))
        self.assertFalse(eligible(s, r, 11))
