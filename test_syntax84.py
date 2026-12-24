"""OSAS 8.4: test_syntax84.py"""
import json
import unittest
from syntax84 import classify

S, P = 'SURVEY', 'PLAN'
v = dict(findings='"},"gaps":[],}\\', gaps=[])
a = dict(tag='t', survey=v, route={}, brief='', memoryUse=0)
b = dict(tag='t', acs=[1], task='x', order=dict(actor='main'))


def fence(s):
    return '```json\n' + s + '\n```'


class Tests(unittest.TestCase):
    def test_forms(self):
        for d, p in ((a, S), (b, P)):
            s = json.dumps(d)
            c = s[:-1] + ' ,\t\r\n}'
            f = fence(s)
            self.assertEqual(classify(' '+f+'\n', 't', p), 'fence')
            self.assertEqual(classify(c.ljust(60000), 't', p), 'comma')
            self.assertEqual(classify(f, 'T', p), '')
            for x in (s, c.ljust(60001), fence(c), fence(f), f.upper(),
                      f.replace('\n', '\r\n'), f.replace('json', 'JSON'),
                      c[:-1]+',}', fence('{"tag":"t",'+s[1:])):
                self.assertEqual(classify(x, 't', p), '')
        e = json.dumps(a).replace(', "gaps"', '\t} \n,\r "gaps"')
        self.assertEqual(classify(e, 't', S), 'early-close')
        for args in ((e,'t',P),(e,'t','X'),(e,'',S),(e,1,S),(e,'t',[]),
                     (None,'t',S),('', 't',S),(e.encode(),'t',S)):
            self.assertEqual(classify(*args), '')

    def test_reject(self):
        for d, p, changes in (
            (a,S,[dict(route=[]),dict(survey=[]),dict(extra=1),dict(survey={}),
                  dict(survey=dict(v,findings=1)),dict(survey=dict(v,gaps=[0]))]),
            (b,P,[dict(acs=[]),dict(acs='x'),dict(task=' \t'),dict(task=1),
                  dict(order=[]),dict(order=dict(actor='other')),dict(extra=1)])):
            for x in changes + [{k: val for k,val in d.items() if k != 'tag'}]:
                bad = dict(d, **x) if x in changes else x
                self.assertEqual(classify(fence(json.dumps(bad)), 't', p), '')
        s = json.dumps(a)
        for x in ('NaN','Infinity','-Infinity','{"x":1,"x":2}',
                  '[{"a":0,"a":1}]'):
            self.assertEqual(classify(fence(s.replace('{}', x)), 't', S), '')
        for x in (s.replace('{}','{"x":1,}'),
                  s.replace('{}','{"findings":"x"},"gaps":[]}'),
                  s.replace('"gaps"','"x":"y"},"gaps"'),
                  s.replace('"gaps"','"gaps":[],"gaps"')[:-1]+',}'):
            self.assertEqual(classify(x, 't', S), '')
