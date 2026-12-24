"""OSAS Alpha 7.1 · test_replay71.py · 离线重验的原子状态转换"""
import unittest
from copy import deepcopy
from hashlib import sha256

from replay71 import replay


class TestReplay(unittest.TestCase):
    def check(self, src, dst, ok=True, **changes):
        q = dict(phase=src)
        s = dict(phase=src, status='RECONCILE', pending=q, receipts=[],
                 notice='x', notification='y', nextCheck=9, requestsLeft=3)
        r = dict(session='s', reply={'z': [], 'a': 1})
        old = deepcopy((s, r))
        calls = []

        def accept(x, req, reply):
            calls.append(deepcopy((x, req, reply)))
            req.clear()
            reply['z'].append(1)
            x.update(phase=dst or 'REVIEW', **changes)
            if dst is None:
                raise RuntimeError('private')
            return False

        if ok:
            out = replay(s, r, 7, accept)
        else:
            with self.assertRaises(ValueError):
                replay(s, r, 7, accept)
        self.assertEqual((s, r), old)
        h = sha256(b'{"a":1,"z":[]}').hexdigest()
        receipt = dict(q, session='s', outputSha=h, end=7)
        run = dict(s, status='RUNNING', pending=None, receipts=[receipt],
                   notice='', notification='')
        self.assertEqual(calls, [(run, q, r['reply'])])
        if ok:
            run.update(phase=dst, **changes)
            run.update(status='PAUSED', ticket=None, nextCheck=0)
            self.assertEqual(out, run)

    def test_success(self):
        self.check('WORK', 'REVIEW')
        self.check('REVIEW', 'GATE')
        self.check('REVIEW', 'GATE', ticket=dict(kind='execute'))
        self.check('REVIEW', 'PLAN', review={'a': dict(verdict='REVISE')})

    def test_reject(self):
        self.check('WORK', None, False)
        self.check('WORK', 'GATE', False)
        self.check('REVIEW', 'GATE', False, ticket=dict(kind='ask'))
        self.check('REVIEW', 'PLAN', False, review={})
        self.check('WORK', 'REVIEW', False, result={})
