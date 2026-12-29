"""OSAS 8.1: test_evidence81.py"""
import unittest
from copy import deepcopy
from evidence81 import choose_baseline as pick, validate_survey as check
from evidence81 import build_ledger


class Ledger(unittest.TestCase):
    def source(self, *aliases, ac='AC01', candidate='v1', observation='同一观测文本'):
        return dict(ac=ac, candidate=candidate, observation=observation,
                    aliases=list(aliases))

    def claim(self, source, kind='support', candidate='v1'):
        return dict(ac='AC01', candidate=candidate, source=source,
                    kind=kind, interpretation='解释')

    def test_two_worlds(self):
        versions = {'AC01': ['v1']}
        a = ['A1', 'A2', 'A3', 'A4']
        shared = {key: self.source('copy-' + key) for key in a}
        claims = [self.claim(ref) for key in a for ref in (key, 'copy-' + key)]
        claims += [self.claim('report-' + str(i), 'critical') for i in range(1, 7)]
        worlds = [({'B1': self.source('report-1', 'report-3', 'report-5'),
                    'B2': self.source('report-2', 'report-4', 'report-6')},
                   ['B1', 'B2'], (2, 4)),
                  ({'B' + str(i): self.source('report-' + str(i)) for i in range(1, 7)},
                   ['B1', 'B2', 'B3', 'B4', 'B5', 'B6'], (6, 4))]
        for extra, b, counts in worlds:
            with self.subTest(counts=counts):
                sources = {**shared, **extra}
                args = ['AC01', versions, sources, claims]
                saved = deepcopy(args)
                result = build_ledger(*args)
                self.assertEqual(list(result['support']), a)
                self.assertEqual(list(result['critical']), b)
                self.assertEqual(list(result['observations']), a + b)
                self.assertEqual((len(result['critical']), len(result['support'])), counts)
                self.assertEqual(build_ledger(*args), result)
                self.assertEqual(build_ledger(*args, previous=result), result)
                reverse = {k: dict(v, aliases=v['aliases'][::-1])
                           for k, v in reversed(list(sources.items()))}
                other = build_ledger('AC01', versions, reverse, claims[::-1])
                self.assertEqual(repr(other), repr(result))
                self.assertEqual(args, saved)

    def test_observation_and_interpretations(self):
        sources = {'s': self.source('alias')}
        first = self.claim('s')
        other = dict(first, source='alias', interpretation='另一解释')
        rows = [first, other, first, self.claim('alias', 'critical')]
        result = build_ledger('AC01', {'AC01': ['v1']}, sources, rows)
        self.assertEqual(result['observations'], {
            's': dict(ac='AC01', candidate='v1', observation='同一观测文本')})
        self.assertEqual(result['support'], {'s': sorted(['解释', '另一解释'])})
        self.assertEqual(result['critical'], {'s': ['解释']})
        self.assertEqual(result, build_ledger('AC01', {'AC01': ['v1']}, sources, rows[::-1]))

    def test_reject_invalid_references_and_claimed_provenance(self):
        versions = {'AC01': ['v1'], 'AC02': ['v1']}
        sources = {'s': self.source('alias'), 'other': self.source(ac='AC02')}
        row = self.claim('alias')
        for bad in (None, {}, dict(row, ac='missing'), dict(row, ac='AC02'),
                    dict(row, candidate='v2'), dict(row, source='other'),
                    dict(row, source='unknown'), dict(row, source=[]),
                    dict(row, kind='resolved'), dict(row, interpretation=' '),
                    dict(row, observation='伪造'), dict(row, canonical='new'),
                    dict(row, resolved=True)):
            with self.subTest(row=bad):
                self.assertRaises(ValueError, build_ledger, 'AC01', versions, sources, [bad])
        self.assertRaises(ValueError, build_ledger, 'missing', versions, sources, [])
        for bad in ([], ['v1', 'v1'], ['v1', ' '], 'v1'):
            self.assertRaises(ValueError, build_ledger, 'AC01', {'AC01': bad}, {}, [])
        for bad in (self.source('alias'), self.source('s'), self.source('x', 'x'),
                    self.source(' '), self.source(ac='unknown'), self.source(candidate='v2'),
                    self.source(observation=' '), dict(self.source(), aliases='alias'),
                    dict(self.source(), interpretation='伪造')):
            with self.subTest(source=bad):
                self.assertRaises(ValueError, build_ledger, 'AC01', versions,
                                  dict(sources, extra=bad), [row])

    def test_revisions_expire_support_and_preserve_open_critical(self):
        sources = {'s': self.source('copy'), 'c': self.source('warning'),
                   'n': self.source()}
        first = build_ledger('AC01', {'AC01': ['v1']}, sources,
                             [self.claim('s'), self.claim('warning', 'critical'),
                              self.claim('n', 'counter')])
        versions = {'AC01': ['v1', 'v2']}
        sources['fresh'] = self.source(candidate='v2')
        saved = deepcopy((versions, sources, first))
        for stale in (self.claim('s'), self.claim('copy', candidate='v2'),
                      self.claim('fresh'), self.claim('warning', 'critical', 'v2')):
            self.assertRaises(ValueError, build_ledger, 'AC01', versions, sources, [stale], first)
        empty = build_ledger('AC01', versions, sources, [], first)
        self.assertEqual(empty['support'], {})
        self.assertEqual(empty['critical'], {'c': ['解释']})
        fresh = self.claim('fresh', candidate='v2')
        second = build_ledger('AC01', versions, sources, [fresh], first)
        self.assertEqual(second, build_ledger('AC01', versions, sources, [fresh], empty))
        self.assertEqual(second['candidate'], 'v2')
        self.assertEqual(second['support'], {'fresh': ['解释']})
        self.assertEqual(second['counter'], {})
        self.assertEqual(second['critical'], first['critical'])
        self.assertEqual(second['observations']['c'], first['observations']['c'])
        self.assertEqual(set(second['observations']), {'c', 'fresh'})
        third = build_ledger('AC01', {'AC01': ['v1', 'v2', 'v3']}, sources, [], second)
        self.assertEqual(third['support'], {})
        self.assertEqual(third['critical'], {'c': ['解释']})
        self.assertEqual(third['observations']['c']['candidate'], 'v1')
        self.assertEqual((versions, sources, first), saved)
        for bad in (dict(first, ac='AC02'), dict(first, candidate='unknown'),
                    dict(first, critical={}), dict(first, critical={'warning': ['解释']})):
            self.assertRaises(ValueError, build_ledger, 'AC01', versions, sources, [], bad)
        for bad in (dict(sources, c=self.source(observation='篡改')),
                    {k: v for k, v in sources.items() if k != 'c'}):
            self.assertRaises(ValueError, build_ledger, 'AC01', versions, bad, [], first)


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
