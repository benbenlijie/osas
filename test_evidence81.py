"""OSAS 8.1: test_evidence81.py"""
import unittest
from copy import deepcopy
from evidence81 import choose_baseline as pick, validate_survey as check


class Evidence(unittest.TestCase):
    def test_versions(self):
        a = dict(id='old', status='verified', rank=1)
        b = dict(a, id='live', rank=2)
        other = [dict(id=s, status=s, rank=9) for s in ('experiment', 'unknown')]
        self.assertEqual(pick(other), '')
        rows = other + [a, dict(a, id='past'), b]
        saved = deepcopy(rows)
        self.assertEqual(pick(rows), 'live')
        self.assertEqual(rows, saved)
        for bad in ((), [b, dict(b, id='tie')], [{}], [dict(a, extra=1)],
                    [dict(a, id=' ')], [dict(a, status='new')], [None]):
            self.assertRaises(ValueError, pick, bad)
        for n in (0, -1, True, 1.0, '2'):
            self.assertRaises(ValueError, pick, [dict(a, rank=n)])

    def test_survey(self):
        s = dict(old='旧方案', live='已生产', extra=' '+ '文'*301)
        q = dict(old='旧', live='生产', extra='文'*300)
        r = dict(goal='根目标', quotes=q, baseline='live', findings='好'*1200, gaps=[])
        args = [r, '根目标', s, ['old'], 'live']
        saved = deepcopy(args)
        self.assertIsNone(check(*args))
        self.assertEqual(args, saved)
        self.assertIsNone(check(dict(r, baseline='', quotes={'old':'旧'}), *args[1:4], ''))
        for i, cases in enumerate((
            [None, {}, dict(r, x=1), dict(r, goal='一次性子任务'),
             dict(r, baseline='old'), dict(r, gaps=['缺证']), dict(r, gaps=()),
             dict(r, findings=' '), dict(r, findings='好'*1201), dict(r, findings=1)],
            ['', None], [[], dict(s, old=''), dict(s, x=1)],
            [[], ['old']*2, ['missing'], [[]], 'old'], [None, 'old'])):
            for bad in cases:
                copy = args.copy()
                copy[i] = bad
                self.assertRaises(ValueError, check, *copy)
        for bad in ([], {}, {'live':'已'}, {'old':'旧'}, dict(q, x='旧'),
                    dict(q, old='生产'), dict(q, old='编造'), dict(q, old=1),
                    dict(q, extra=' '), dict(q, extra='文'*301)):
            self.assertRaises(ValueError, check, dict(r, quotes=bad), *args[1:])
