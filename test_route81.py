"""OSAS 8.1: test_route81.py"""
import unittest
from copy import deepcopy
from route81 import validate_route


class RouteTests(unittest.TestCase):
    def setUp(self):
        self.acs = {'AC01': '恢复数据', 'AC02': '补充报告'}
        self.a = dict(ac='AC01', criterion='恢复数据', actor='main',
                      issue='restore', depends=[], deliverable='恢复记录',
                      verify='比对哈希', stop='哈希一致')
        self.b = dict(self.a, ac='AC02', criterion='补充报告', issue='report',
                      depends=['AC01'], deliverable='报告', verify='核对条数', stop='条数一致')

    def check(self, steps, deferred=None, acs=None, **extra):
        route = {'goal': '数据交付', 'steps': steps, **extra}
        return validate_route('数据交付', self.acs if acs is None else acs,
                              route, [] if deferred is None else deferred)

    def test_required_and_deferred(self):
        steps = [self.a, self.b]
        before = deepcopy(steps)
        self.assertIsNone(self.check(steps))
        self.assertEqual(steps, before)
        self.assertIsNone(self.check([self.a], ['report'], {'AC01': '恢复数据'}))
        self.assertRaises(ValueError, self.check, steps, ['report'])

    def test_route(self):
        a, b = self.a, self.b
        for steps in ([a], [b, a], [a, a], [a, b, b], (a, b),
                      [dict(a, depends=['AC02']), b]):
            self.assertRaises(ValueError, self.check, steps)
        for change in (dict(goal='恢复数据'), dict(tool='run'), dict(acs={})):
            self.assertRaises(ValueError, self.check, [a, b], **change)

    def test_step(self):
        bad = [dict(criterion='替换'), dict(actor='supervisor'), dict(tool='run')]
        for key, values in [('issue', ['restore', 'A', 'a_', 'a'*49, []]),
                            ('depends', [['AC01']*2, ['AC02'], ['X'], [[]], 'AC01'])]:
            bad.extend({key: v} for v in values)
        for key in ('deliverable', 'verify', 'stop'):
            bad.extend({key: v} for v in (' ', 'x'*501, None))
        for change in bad:
            with self.subTest(change=change):
                self.assertRaises(ValueError, self.check, [self.a, dict(self.b, **change)])
        for key in self.b:
            step = self.b.copy()
            del step[key]
            self.assertRaises(ValueError, self.check, [self.a, step])
