"""OSAS 8.3: test_habits83.py"""

import unittest
from copy import deepcopy

from habits83 import patterns


def event(job, text, kind='feedback'):
    return {'job': job, 'kind': kind, 'text': text}


def pair(text):
    return [event('b', text), event('a', text)]


class PatternsTests(unittest.TestCase):
    def test_empty_and_distinct_job_threshold(self):
        self.assertEqual(patterns([], []), [])
        text = '请先说明'
        events = [event('b', text + '。' + text), event('b', text)]
        self.assertEqual(patterns(events, []), [])
        for kind in ('note', 'Feedback', 'feedback ', 'owner'):
            with self.subTest(kind=kind):
                self.assertEqual(patterns(events + [event('a', text, kind)], []), [])
        self.assertEqual(patterns(events + [event('a', text)], []),
                         [{'text': text, 'jobs': ['b', 'a']}])

    def test_non_feedback_body_not_read(self):
        class GuardedEvent(dict):
            def __getitem__(self, key):
                if key == 'text':
                    raise AssertionError('non-feedback text accessed')
                return super().__getitem__(key)

            def get(self, key, default=None):
                return self[key] if key in self else default

        other = GuardedEvent(event('a', '请先说明', 'draft'))
        self.assertEqual(patterns([other, event('b', '请先说明')], []), [])

    def test_fragments(self):
        from habits83 import fragments

        raw = '  请先\t  说明；建议先说明。不要省略！请先 说明\n请做？请' + '字' * 120
        self.assertEqual(fragments(raw), ['请先 说明', '不要省略'])
        for word in ('仅本次', '授权', 'ToKeN', '\x00'):
            with self.subTest(word=word):
                self.assertEqual(fragments('请先说明。' + word + '；不要省略'), [])

    def test_separators(self):
        for separator in ('。', '！', '!', '？', '?', '；', ';', '\n', '\r\n'):
            with self.subTest(separator=separator):
                events = pair('请先说明' + separator + '不要省略')
                self.assertEqual(patterns(events, []), [
                    {'text': '不要省略', 'jobs': ['b', 'a']},
                    {'text': '请先说明', 'jobs': ['b', 'a']},
                ])
        text = '请先说明.不要省略，保留原文'
        self.assertEqual(patterns(pair(text), []), [{'text': text, 'jobs': ['b', 'a']}])

    def test_prefixes(self):
        for prefix in ('请', '以后', '始终', '不要', '优先', '每次', '我希望'):
            with self.subTest(prefix=prefix):
                text = prefix + '先说明'
                self.assertEqual(patterns(pair('  ' + text), []),
                                 [{'text': text, 'jobs': ['b', 'a']}])
        self.assertEqual(patterns(pair('建议先说明。这里请先说明；希望先说明'), []), [])

    def test_normalized_length_boundaries(self):
        for length in (3, 4, 120, 121):
            with self.subTest(length=length):
                tail = '字' * (length - 2)
                raw = '  请\t  ' + tail + '  '
                expected = []
                if length in (4, 120):
                    expected = [{'text': '请 ' + tail, 'jobs': ['b', 'a']}]
                self.assertEqual(patterns(pair(raw), []), expected)

    def test_normalization_known_exact_match_and_no_mutation(self):
        events = [
            event('b', '  请先\t  说明；请先  说明原因。请用 API'),
            event('a', '请先 说明； 请先\u3000说明原因！请用\tAPI '),
        ]
        known = ['  请先\t 说明  ', '请用 api']
        before = deepcopy((events, known))
        self.assertEqual(patterns(events, known), [
            {'text': '请先 说明原因', 'jobs': ['b', 'a']},
            {'text': '请用 API', 'jobs': ['b', 'a']},
        ])
        self.assertEqual((events, known), before)

    def test_blocked_whole_event(self):
        for word in ('授权', '批准', '预算', '密码', '密钥', '令牌', '部署', '支付',
                     '仅本次', 'ToKeN', 'SeCrEt', 'PaSsWoRd', '\x00'):
            with self.subTest(word=word):
                clean = '请先说明。不要省略'
                blocked = '请先说明。前缀' + word + '后缀\n不要省略'
                events = [event('b', clean), event('a', blocked)]
                self.assertEqual(patterns(events, []), [])
                events.append(event('c', clean))
                self.assertEqual(patterns(events, []), [
                    {'text': '不要省略', 'jobs': ['b', 'c']},
                    {'text': '请先说明', 'jobs': ['b', 'c']},
                ])

    def test_job_order_deduplication_and_result_sorting(self):
        events = [
            event('z', '请先说明。不要省略。优先检查'),
            event('a', '优先检查；请先说明；不要省略'),
            event('z', '不要省略！不要省略！请先说明'),
            event('m', '请先说明'),
        ]
        result = patterns(events, [])
        self.assertEqual(result, [
            {'text': '请先说明', 'jobs': ['z', 'a', 'm']},
            {'text': '不要省略', 'jobs': ['z', 'a']},
            {'text': '优先检查', 'jobs': ['z', 'a']},
        ])
        self.assertIs(type(result), list)
        for item in result:
            self.assertIs(type(item), dict)
            self.assertEqual(set(item), {'text', 'jobs'})
            self.assertIs(type(item['jobs']), list)


if __name__ == '__main__':
    unittest.main()
