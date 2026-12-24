"""OSAS 8.1: test_guard81.py"""

import unittest
from copy import deepcopy

from adopt89 import thread_id, validate
from guard81 import validate_checkpoint


class ThreadIdTests(unittest.TestCase):
    def test_valid(self):
        for bare in ('01234567-89ab-cdef-0123-456789abcdef',
                     '00000000-0000-0000-0000-000000000001'):
            self.assertEqual(thread_id(bare), bare)
            self.assertEqual(thread_id('codex://threads/' + bare), bare)

    def test_invalid(self):
        bare = '01234567-89ab-cdef-0123-456789abcdef'
        prefix = 'codex://threads/'
        for bad in ('', 'supervisor', '00000000-0000-0000-0000-000000000000',
                    bare.upper(), bare.replace('-', ''), bare[:-1], bare + '0',
                    'g' + bare[1:], ' ' + bare, bare + ' ', bare + '\n',
                    bare + '/', bare + '/extra', bare + '?x=1', bare + '#fragment'):
            for value in (bad, prefix + bad):
                with self.subTest(value=value):
                    with self.assertRaises(ValueError):
                        thread_id(value)
        for value in (None, 1, False, [], {}, bare.encode(), prefix.upper() + bare,
                      'codex://thread/' + bare, prefix + prefix + bare, ' ' + prefix + bare):
            with self.subTest(value=value):
                before = deepcopy(value)
                with self.assertRaises(ValueError):
                    thread_id(value)
                self.assertEqual(value, before)


class HandoffTests(unittest.TestCase):
    sections = ('prior', 'risk', 'adjustment', 'next')

    def setUp(self):
        self.report = dict(role='supervisor', executor='main', goal=' 交付 ',
                           prior='历史记录', risk='尚未验收', adjustment='核对授权', next='复核')
        self.args = dict(report=self.report, goal=self.report['goal'])

    def check(self, valid=False, **changes):
        args = self.args | changes
        before = deepcopy(args)
        if valid:
            self.assertIsNone(validate(**args))
        else:
            with self.assertRaises(ValueError):
                validate(**args)
        self.assertEqual(args, before)

    def test_structure(self):
        class Report(dict):
            pass

        self.check(True)
        for report in (None, [], Report(self.report), dict(self.report, extra=1)):
            self.check(report=report)
        for key in self.report:
            self.check(report={k: v for k, v in self.report.items() if k != key})
        for patch in (dict(role='main'), dict(role='Supervisor'), dict(executor='supervisor'),
                      dict(executor='main '), dict(goal='交付'), dict(goal=None)):
            self.check(report=self.report | patch)
        for goal in ('', ' \t', None, 1, []):
            self.check(goal=goal, report=dict(self.report, goal=goal))

    def test_sections(self):
        for key in self.sections:
            for text in ('字', '字' * 500, ' 内容 '):
                with self.subTest(key=key, text=text):
                    self.check(True, report=self.report | {key: text})
            for text in ('', '   ', None, 1, [], '字' * 501, ' ' + '字' * 500,
                         '甲\x00乙', '甲\t乙', '甲\n乙', '甲\r乙', '甲\x1f乙', '甲\x7f乙'):
                with self.subTest(key=key, text=text):
                    self.check(report=self.report | {key: text})

    def test_duplicate_sections(self):
        for index, left in enumerate(self.sections):
            for right in self.sections[index + 1:]:
                for text in ('相同', ' 相同 '):
                    with self.subTest(left=left, right=right, text=text):
                        self.check(report=self.report | {left: '相同', right: text})


class CheckpointTests(unittest.TestCase):
    def setUp(self):
        self.card = dict(goal='交付', actor='supervisor', executor='main',
                         remaining=['C', 'A'], risk='候选未验收', next='复核')
        self.args = dict(card=self.card, goal='交付', acs=dict(C='甲', B='乙', A='丙'),
                         review={'B': dict(verdict='PASS'), 'C': dict(verdict='REVISE')},
                         verdict='ALIGNED', final=False)

    def check(self, valid=False, **changes):
        args = self.args | changes
        before = deepcopy(args)
        if valid:
            self.assertIsNone(validate_checkpoint(**args))
        else:
            with self.assertRaises(ValueError):
                validate_checkpoint(**args)
        self.assertEqual(args, before)

    def test_progress(self):
        self.check(True)
        self.check(final=True)
        for v in ('UNKNOWN', 'DRIFT'):
            self.check(True, final=True, verdict=v)
        passed = {k: dict(verdict='PASS', note='ok') for k in self.args['acs']}
        self.check(True, final=True, review=passed, card=dict(self.card, remaining=[]))

    def test_card(self):
        for key in self.card:
            self.check(card={k: v for k, v in self.card.items() if k != key})
        for patch in (dict(extra=1), dict(goal='交付 '), dict(actor='main'),
                      dict(executor='supervisor')):
            self.check(card=self.card | patch)
        for left in ([], ['C'], ['A'], ['A', 'C'], ['C', 'A', 'A'],
                     ['C', 'B', 'A'], ('C', 'A')):
            self.check(card=dict(self.card, remaining=left))

    def test_text(self):
        for key in ('risk', 'next'):
            for text in ('字', '字' * 600):
                self.check(True, card=self.card | {key: text})
            for text in ('', ' \t', None, '字' * 601):
                self.check(card=self.card | {key: text})

    def test_checkpoint_templates(self):
        cases = (
            ('risk', '填写反证或最大偏离风险', '候选版本尚未通过回归测试'),
            ('next', '填写直接缩小交付缺口的最短路径或停损动作', '先复核失败的回归用例'),
        )
        for key, template, detail in cases:
            for padding in ('', ' ', '\t', '\n', ' \t\n'):
                text = padding + template + padding
                with self.subTest(key=key, text=text):
                    self.check(card=self.card | {key: text})
            for text in (detail, ' \t' + detail + '\n', template + '：' + detail):
                with self.subTest(key=key, text=text):
                    self.check(True, card=self.card | {key: text})

    def test_inputs(self):
        for key, values in dict(card=[None], acs=[{}, []], final=[0, 1, None],
                                verdict=['PASS', []], review=[[], {'X': dict(verdict='PASS')},
                                {'A': None}, {'A': {}}, {'A': dict(verdict='TESTED')}]).items():
            for value in values:
                self.check(**{key: value})
        for goal in ('', ' ', None):
            self.check(goal=goal, card=dict(self.card, goal=goal))
