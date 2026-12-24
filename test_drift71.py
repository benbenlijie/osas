"""OSAS Alpha 7.1 · test_drift71.py · 自动纠偏返工"""
import unittest
from copy import deepcopy

from drift71 import try_rework


def state():
    return dict(
        status='RUNNING', phase='REVIEW', deadline=11, calls=4,
        config=dict(target={'kind': 'patch'}, authority='auto',
                    autoRework=True, goal='g', maxCalls=10),
        check=dict(verdict='DRIFT', goal='g', action='fix'),
        draft={'a': '1', 'b': '2'}, history=[1], nextCheck=12,
        assignment={'id': 1}, review={'r': 1}, evidence={'e': 1},
        preview='old', waitingForCheck=True,
    )


class TestGapRework(unittest.TestCase):
    def setUp(self):
        self.s = state()
        self.s['phase'] = 'GATE'
        self.s['config'].update(continuous=True, treeWrite=True,
                                acs={'A': 'first', 'B': 'second'})
        self.s['review'] = {'A': {'verdict': 'PASS'},
                            'B': {'verdict': 'PASS', 'notes': [1]}}
        self.s['draft']['a'] = '前' + '字' * 301 + ' 后'
        self.gap = dict(ac='A', path='a', quote='字' * 300)

    def reject(self, s, gap):
        before = deepcopy((s, gap))
        self.assertIs(try_rework(s, 10, gap), False)
        self.assertEqual((s, gap), before)

    def test_config_authorization(self):
        for key in ('continuous', 'treeWrite'):
            for value in (False, 1, 'true', None):
                with self.subTest(key=key, value=value):
                    s = deepcopy(self.s)
                    s[key] = True
                    if value is None:
                        del s['config'][key]
                    else:
                        s['config'][key] = value
                    self.reject(s, self.gap)

    def test_targeted_once(self):
        s, gap = self.s, self.gap
        original = deepcopy(gap)
        reviews = deepcopy(s['review'])
        want = deepcopy(s)
        want.update(phase='PLAN', assignment=None, evidence={}, preview='',
                    rework=dict(at=10, action='fix', gap=original))
        del want['review']['A'], want['waitingForCheck']
        self.assertIs(try_rework(s, 10, gap=gap), True)
        self.assertEqual(s, want)
        self.assertEqual(gap, original)
        self.assertIsNot(s['rework']['gap'], gap)
        gap['ac'] = 'B'
        self.assertEqual(s['rework']['gap'], original)
        s.update(phase='GATE', review=reviews)
        self.reject(s, original)

    def test_none_matches_default(self):
        s = state()
        other = deepcopy(s)
        self.assertIs(try_rework(s, 10, None), True)
        self.assertIs(try_rework(other, 10), True)
        self.assertEqual(s, other)

    def test_invalid_gap(self):
        g = self.gap
        for bad in [False, [], {}, {'ac': 'A', 'path': 'a'}, dict(g, extra='x'),
                    dict(g, ac=[]), dict(g, path=1), dict(g, quote=None),
                    dict(g, ac='C'), dict(g, path='missing'), dict(g, path='b'),
                    dict(g, quote=''), dict(g, quote=' '), dict(g, quote=' 前'),
                    dict(g, quote='字' * 301)]:
            with self.subTest(gap=bad):
                self.reject(self.s, bad)

    def test_ineligible_gap(self):
        review = self.s['review']
        for path, bad in [
            ('phase', 'REVIEW'), ('status', 'DONE'), ('calls', 5),
            ('deadline', 10), ('ticket', {}), ('config.authority', 'manual'),
            ('config.autoRework', False), ('check.goal', 'other'),
            ('check.verdict', 'PASS'), ('config.acs', None), ('draft.a', []),
            ('review', None), ('review', {'A': review['A']}),
            ('review', dict(review, C={'verdict': 'PASS'})),
            ('review.A', {}), ('review.B', None), ('review.B.verdict', 'FAIL'),
        ]:
            with self.subTest(path=path, bad=bad):
                s = obj = deepcopy(self.s)
                *parents, key = path.split('.')
                for p in parents:
                    obj = obj[p]
                obj[key] = bad
                self.reject(s, self.gap)


class TestRework(unittest.TestCase):
    def reject(self, s):
        before = deepcopy(s)
        self.assertIs(try_rework(s, 10), False)
        self.assertEqual(s, before)

    def test_once(self):
        for phase in ('REVIEW', 'GATE'):
            s = state()
            if phase == 'GATE':
                s.update(phase=phase, pending=None, ticket=None, result=None)
            want = deepcopy(s)
            want.update(phase='PLAN', rework={'at': 10, 'action': 'fix'},
                        assignment=None, review={}, evidence={}, preview='')
            del want['waitingForCheck']
            self.assertIs(try_rework(s, 10), True)
            self.assertEqual(s, want)
            s['phase'] = phase
            self.reject(s)

    def test_ineligible(self):
        for path, bad in [
            ('status', 'DONE'), ('phase', 'PLAN'), ('calls', 5),
            ('deadline', 10), ('deadline', 9), ('draft', {}), ('draft', 'x'),
            ('pending', {}), ('ticket', 0), ('result', ''), ('rework', None),
            ('config', None), ('check', None), ('config.target', {}),
            ('config.target.kind', 'text'), ('config.authority', 'manual'),
            ('config.autoRework', 1), ('config.maxCalls', 9),
            ('config.goal', ''), ('check.verdict', 'PASS'), ('check.goal', 'x'),
            ('check.action', ''), ('check.action', 1),
        ]:
            with self.subTest(path=path, bad=bad):
                s = obj = state()
                *parents, key = path.split('.')
                for p in parents:
                    obj = obj[p]
                if key in obj:
                    del obj[key]
                    self.reject(s)
                obj[key] = bad
                self.reject(s)

        s = state()
        s['config']['goal'] = s['check']['goal'] = ''
        self.reject(s)

    def test_blank_action(self):
        s = state()
        s['check']['action'] = ' \t\n'
        self.reject(s)

    def test_invalid_matching_goal(self):
        for goal in (' \t\n', 1):
            with self.subTest(goal=goal):
                s = state()
                s['config']['goal'] = s['check']['goal'] = goal
                self.reject(s)
