"""OSAS 8.2: test_learning82.py"""
import unittest
from copy import deepcopy
from learning82 import sources, propose


class Learning(unittest.TestCase):
    def setUp(self):
        self.s = dict(id='a'*24, config=dict(goal=' ab cd ', source='文'*121, extra='x'),
                      decisions=[dict(answer=v) for v in ('仅批准当前派单', 1, ' ', '改正', '仅批准当前派单 ')],
                      review=dict(AC01=dict(reason=' 复核 '), AC02={}, AC03=dict(reason=1),
                                  AC04=dict(reason=' '), OTHER=dict(reason='x')))
        self.a = dict(key='a', kind='preference', text=' 内容 ', ref='GOAL', quote=' ab')

    def test_sources(self):
        before = deepcopy(self.s)
        self.assertEqual(sources(self.s), dict(GOAL=' ab cd ', MATERIAL='文'*121,
                         D4='改正', D5='仅批准当前派单 ', AC01=' 复核 '))
        self.assertEqual(self.s, before)
        self.assertEqual(sources({}), {})
        self.assertEqual(sources(dict(config=dict(goal=1, source=' '),
                                      decisions=[None, {}], review={'AC1': None})), {})

    def test_valid(self):
        a = self.a
        b = dict(a, key='b-1', kind='decision', ref='D4', quote='改正')
        c = dict(a, key='c'*48, text='字'*400, ref='MATERIAL', quote='文'*120)
        for kind in ('fact', 'open'):
            d = dict(a, key='d', kind=kind, ref='AC01', quote='复核')
            for items in ([], [c, a, b], [d]):
                before = deepcopy((self.s, items))
                result = propose(self.s, items)
                self.assertEqual((self.s, items), before)
                self.assertIsNot(result, items)
                self.assertEqual(result, [dict(x, source='a'*24+':'+x['ref']+':'+x['quote']) for x in items])
                for x, y in zip(items, result):
                    self.assertIsNot(x, y)

    def test_invalid(self):
        a = self.a
        bad = [None, {}, (a,), [None], [a, dict(a, text='不同')],
               [dict(a, key=k) for k in 'abcd'], [dict(a, source='x')]]
        for field in a:
            bad.append([{k: v for k, v in a.items() if k != field}])
            for v in ([], '', ' \t', a[field]+'\0'):
                bad.append([{**a, field: v}])
        for key in ('A', '1a', '-a', 'a_', 'a\n', 'a'*49):
            bad.append([dict(a, key=key)])
        for change in (dict(kind='approve'), dict(text='字'*401), dict(quote='ac'),
                       dict(quote='伪造'), dict(quote='文'), dict(ref='D9'),
                       dict(ref='D1', quote='仅批准当前派单'), dict(ref='OTHER', quote='x'),
                       dict(ref='MATERIAL', quote='文'*121)):
            bad.append([dict(a, **change)])
        for kind in ('decision', 'preference'):
            bad.append([dict(a, kind=kind, ref='AC01', quote='复核')])
        for items in bad:
            with self.subTest(items=items):
                before = deepcopy((self.s, items))
                with self.assertRaises(ValueError):
                    propose(self.s, items)
                self.assertEqual((self.s, items), before)
