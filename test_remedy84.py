"""OSAS 8.4: test_remedy84.py"""
import unittest
from copy import deepcopy
from remedy84 import validate_plan, validate_fix


class RemedyTests(unittest.TestCase):
    def check(self, valid, fn, *args):
        with self.subTest(args=args):
            saved = deepcopy(args)
            if valid:
                self.assertIsNone(fn(*args))
            else:
                with self.assertRaises(ValueError):
                    fn(*args)
            self.assertEqual(args, saved)

    def test_plan(self):
        rows = [dict(path='a', line=1, kind='error'),
                dict(path='b', line=2, kind='error')]
        fault = dict(id='F', ac='A', issue='I', method='old', rows=rows)
        order = dict(actor='main', ac='A', issue='I', method='new')
        card = dict(fault='F', path='a', line=1, cause='x', change='y', verify='z')
        self.check(True, validate_plan, card, fault, order)
        self.check(True, validate_plan, dict(card, cause='a'*500), fault, order)
        for bad in (None, {}, dict(card, extra=1), dict(card, fault='G'),
                    dict(card, path='b'), dict(card, line=2), dict(card, line=True),
                    dict(card, line=1.0), dict(card, change=' x '),
                    dict(card, verify=' y '), dict(card, cause='z')):
            self.check(False, validate_plan, bad, fault, order)
        for k in ('cause', 'change', 'verify'):
            for v in ('', ' \t', None, 'x\0y', 'a'*501, ' '+k+' '):
                self.check(False, validate_plan, card | {k: v}, fault, order)
            for token in (card['path'], card['fault']):
                for v in (token, ' \t'+token+'\n '):
                    self.check(False, validate_plan, card | {k: v}, fault, order)
                explanation = {
                    'cause': f'Missing input validation at {token}',
                    'change': f'Add input validation for {token}',
                    'verify': f'Run regression tests for {token}',
                }[k]
                self.check(True, validate_plan, card | {k: explanation}, fault, order)
        for patch in (dict(actor='other'), dict(ac='B'), dict(issue='J'),
                      dict(method='old'), dict(method=' '), dict(method=1)):
            self.check(False, validate_plan, card, fault, order | patch)

    def test_fix(self):
        before = dict(src='old', test='fixed')
        after = dict(before, src='new')
        protected = ['test']
        edit = dict(tool='replace_source')
        ok = dict(tool='run_tests', status='PASS')
        fail = dict(ok, status='FAIL')
        args = (before, after, protected)
        self.check(True, validate_fix, *args, [edit, ok])
        self.check(True, validate_fix, *args, [edit, fail, edit, fail, ok,
                                               dict(tool='read_source')])
        for rows in ([], [ok], [edit], [ok, edit], [edit, ok, edit],
                     [edit, ok, fail], [edit, dict(tool='run_tests')],
                     [edit, {}, ok], None):
            self.check(False, validate_fix, *args, rows)
        for files in (before, dict(after, extra=''), dict(test='fixed'),
                      dict(after, test='changed'), dict(before, test='changed')):
            self.check(False, validate_fix, before, files, protected, [edit, ok])
        self.check(False, validate_fix, before, after, ['missing'], [edit, ok])
        self.check(False, validate_fix, {}, {}, [], [edit, ok])
