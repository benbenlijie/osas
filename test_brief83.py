"""OSAS 8.3: test_brief83.py"""

import unittest
from copy import deepcopy

from brief83 import validate_brief


class BriefTests(unittest.TestCase):
    def setUp(self):
        self.card = {
            'known': {'text': '接口已明确', 'refs': ['A']},
            'resolved': {'text': '授权范围已确认', 'refs': ['B']},
            'missing': {'text': '尚无测试结果', 'refs': ['A']},
            'shortest': {'text': '先实现校验', 'refs': ['B', 'C']},
            'first': 'AC01',
        }
        self.args = [self.card, ['A', 'B', 'C', 'D'], ['A', 'B', 'C'], 'AC01']

    def check(self, args, *, valid=False):
        before = deepcopy(args)
        if valid:
            self.assertIsNone(validate_brief(*args))
        else:
            with self.assertRaises(ValueError):
                validate_brief(*args)
        self.assertEqual(args, before)

    def test_valid_union_and_cross_section_reuse(self):
        self.check(self.args, valid=True)
        self.args[2] = []
        self.check(self.args, valid=True)

    def test_valid_text_boundaries_and_exact_first(self):
        self.card['known']['text'] = '甲'
        self.card['resolved']['text'] = '乙' * 500
        self.card['missing']['text'] = '  已知  '
        self.card['first'] = self.args[3] = ' AC02 '
        self.check(self.args, valid=True)

    def test_card_type_and_fields(self):
        for value in (None, [], tuple(self.card.items()), dict(self.card, extra=1)):
            with self.subTest(value=value):
                self.check([value, *self.args[1:]])
        for key in self.card:
            with self.subTest(missing=key):
                args = deepcopy(self.args)
                del args[0][key]
                self.check(args)

    def test_section_type_and_fields(self):
        for name in ('known', 'resolved', 'missing', 'shortest'):
            section = self.card[name]
            for value in (None, [], tuple(section.items()), {},
                          {'refs': section['refs']}, {'text': section['text']},
                          dict(section, extra=True)):
                with self.subTest(name=name, value=value):
                    args = deepcopy(self.args)
                    args[0][name] = value
                    self.check(args)

    def test_invalid_text(self):
        for value in (None, 1, [], {}, '', ' \t\n', 'a\x00b', '字' * 501,
                      ' ' + '字' * 500):
            with self.subTest(value=value):
                self.card['known']['text'] = value
                self.check(self.args)

    def test_placeholders(self):
        for name, label in (('known', '已知'), ('resolved', '已解决'),
                            ('missing', '缺口'), ('shortest', '最短路径')):
            for placeholder in (name, label):
                with self.subTest(name=name, placeholder=placeholder):
                    args = deepcopy(self.args)
                    args[0][name]['text'] = ' \t' + placeholder + '\n'
                    self.check(args)

    def test_source_id_only_text(self):
        for name in ('known', 'resolved', 'missing', 'shortest'):
            source = self.card[name]['refs'][0]
            for text in (source, f' \t{source}\n', 'D', ' \tD\n'):
                with self.subTest(name=name, text=text):
                    args = deepcopy(self.args)
                    args[0][name]['text'] = text
                    self.check(args)

    def test_complete_text_with_source_id(self):
        for name, text in (('known', '  根据 A，接口已明确。  '),
                           ('resolved', '根据 B，授权范围已确认。'),
                           ('missing', '来源 A 尚未提供测试结果。'),
                           ('shortest', '先按 B 和 C 的要求实现校验。')):
            with self.subTest(name=name):
                args = deepcopy(self.args)
                args[0][name]['text'] = text
                self.check(args, valid=True)

    def test_duplicate_trimmed_text(self):
        self.card['known']['text'] = ' 重复说明 '
        self.card['shortest']['text'] = '\t重复说明\n'
        self.check(self.args)

    def test_first_must_be_nonblank_string(self):
        for value in (None, 1, True, [], {}, '', ' \t\n'):
            with self.subTest(value=value):
                self.card['first'] = self.args[3] = value
                self.check(self.args)

    def test_first_must_match_exactly(self):
        for value in ('AC02', 'ac01', ' AC01', 'AC01 ', None, 1, []):
            with self.subTest(value=value):
                self.card['first'] = value
                self.check(self.args)

    def test_invalid_source_lists(self):
        for value in (None, 'A', ('A',), {'A'}, {'A': 1}, ['A', 'A']):
            for target in ('refs', 'required', 'section'):
                with self.subTest(target=target, value=value):
                    args = deepcopy(self.args)
                    if target == 'section':
                        args[0]['known']['refs'] = value
                    elif target == 'refs':
                        args[1] = value
                    else:
                        args[2] = value
                    self.check(args)

    def test_empty_sources(self):
        self.check([self.card, [], [], 'AC01'])
        self.card['missing']['refs'] = []
        self.check(self.args)

    def test_invalid_source_ids(self):
        for value in (None, False, 1, [], {}, ('A',), '', ' \t', 'A\x00B'):
            with self.subTest(value=value, target='refs'):
                self.check([self.card, self.args[1] + [value], [], 'AC01'])
            with self.subTest(value=value, target='required'):
                self.check([self.card, self.args[1], [value], 'AC01'])
            with self.subTest(value=value, target='section'):
                args = deepcopy(self.args)
                args[0]['known']['refs'].append(value)
                self.check(args)

    def test_duplicate_allowed_source_with_full_coverage(self):
        self.args[1].append('A')
        self.check(self.args)

    def test_forged_source(self):
        for value in ('forged', ' A '):
            with self.subTest(value=value):
                args = deepcopy(self.args)
                args[0]['shortest']['refs'].append(value)
                self.check(args)

    def test_unknown_or_uncited_required_source(self):
        for value in ('forged', 'D'):
            with self.subTest(value=value):
                self.check([self.card, self.args[1], ['A', value], 'AC01'])


if __name__ == '__main__':
    unittest.main()
