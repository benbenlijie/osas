import unittest
from copy import deepcopy

from reserve815 import reserve
from scope86 import validate
from submission814 import normalize, replay


class ReserveTests(unittest.TestCase):
    def reject(self, args):
        before = deepcopy(args)
        with self.subTest(args=args):
            with self.assertRaises(ValueError):
                reserve(*args)
            self.assertEqual(args, before)

    def test_strict_integers(self):
        class Integer(int):
            pass

        valid = [2, 100, 1000, 5, 100]
        for index, value in enumerate(valid):
            for bad in (True, False, None, float(value), str(value), Integer(value), []):
                args = valid.copy()
                args[index] = bad
                self.reject(args)

    def test_limits(self):
        self.assertEqual(reserve(1, 0, 60, 1, 5),
                         dict(remaining=0, latestStart=0, reservedCalls=5))
        self.assertEqual(reserve(10, 100, 86500, 1440, 4800),
                         dict(remaining=9, latestStart=100, reservedCalls=4800))
        for uses in (0, 11):
            self.reject((uses, 0, 60, 1, 5))
        for minutes in (0, 1441):
            self.reject((1, 0, 100000, minutes, 5))
        for calls in (4, 4801):
            self.reject((1, 0, 60, 1, calls))

    def test_authorization_window(self):
        for now, until in ((-1, 500), (0, -1), (101, 100), (100, 100), (100, 219)):
            self.reject((2, now, until, 2, 100))
        self.assertEqual(reserve(2, 100, 220, 2, 100),
                         dict(remaining=1, latestStart=100, reservedCalls=100))

    def test_independent_reservations(self):
        args = [4, 100, 1000, 5, 321]
        before = args.copy()
        expected = dict(remaining=3, latestStart=700, reservedCalls=321)
        first = reserve(*args)
        second = reserve(*args)
        self.assertIs(type(first), dict)
        self.assertEqual(first, expected)
        self.assertIsNot(first, second)
        first['remaining'] = 0
        self.assertEqual(second, expected)
        self.assertEqual(args, before)


class SubmissionTests(unittest.TestCase):
    def setUp(self):
        self.data = dict(request_id='Ab_1-234', goal='目标', criteria='', grant_id='')

    def reject(self, data):
        before = deepcopy(data)
        with self.subTest(data=data):
            with self.assertRaises(ValueError) as error:
                normalize(data)
            self.assertNotIn('PRIVATE', str(error.exception))
            self.assertEqual(data, before)

    def test_fields(self):
        class Mapping(dict):
            pass

        class Text(str):
            pass

        for bad in (None, [], 1, 'PRIVATE', Mapping(self.data)):
            self.reject(bad)
        for key in ('grant', 'permission', 'authorized', 'command'):
            self.reject(self.data | {key: 'PRIVATE'})
        for key, value in self.data.items():
            missing = self.data.copy()
            del missing[key]
            self.reject(missing)
            for bad in (None, 1, False, [], {}, b'PRIVATE', Text(value)):
                self.reject(self.data | {key: bad})

    def test_normalize(self):
        data = self.data | {'goal': ' \n目标\n第二行  ',
                            'criteria': ' A \n \n a\n\n 条件  一 \n'}
        before = deepcopy(data)
        result = normalize(data)
        self.assertIsNot(result, data)
        self.assertEqual(result, self.data | {'goal': '目标\n第二行',
                                              'criteria': 'A\na\n条件  一'})
        self.assertEqual(data, before)
        self.assertEqual(normalize(self.data | {'criteria': ' \n  \n'}), self.data)
        self.assertIsNot(normalize(self.data), self.data)

    def test_identifiers(self):
        for size in (8, 64):
            data = self.data | {'request_id': 'A_0-' * (size // 4), 'grant_id': 'af09' * 8}
            self.assertEqual(normalize(data), data)
        for bad in ('', 'a' * 7, 'a' * 65, 'PRIVATE!', 'PRIVATE中', 'PRIVATE１',
                    ' Ab_1-234', 'Ab_1-234 ', 'Ab_1-234\n'):
            self.reject(self.data | {'request_id': bad})
        for bad in ('a' * 31, 'a' * 33, 'A' * 32, 'g' * 32, '0' * 32 + '\n',
                    ' ' + 'a' * 32, 'a' * 32 + ' ', 'PRIVATE' + '0' * 25):
            self.reject(self.data | {'grant_id': bad})

    def test_text_limits(self):
        lines = [str(i) * 300 for i in range(9)] + ['z' * 291]
        data = self.data | {'goal': '理' * 512, 'criteria': '\n'.join(lines)}
        self.assertEqual(len(data['criteria']), 3000)
        self.assertEqual(normalize(data), data)
        self.reject(data | {'goal': ' ' + data['goal']})
        self.reject(data | {'criteria': data['criteria'] + ' '})
        for goal in ('', '  ', '\n \n'):
            self.reject(self.data | {'goal': goal})
        for key in ('goal', 'criteria'):
            for char in ('\t', '\r', '\0', '\v', '\u2028', '\u200b'):
                self.reject(self.data | {key: char + 'PRIVATE'})
        for bad in ('x' * 301, '\n'.join(map(str, range(11))), ' PRIVATE \n\nPRIVATE'):
            self.reject(self.data | {'criteria': bad})
        padded = '  ' + 'x' * 300 + '  '
        self.assertEqual(normalize(self.data | {'criteria': padded})['criteria'], 'x' * 300)

    def test_replay(self):
        previous = normalize(self.data)
        before = previous.copy()
        self.assertIs(replay(None, previous), False)
        other = previous | {'request_id': 'Other_01', 'goal': '不同'}
        self.assertIs(replay(previous, other), False)
        current = normalize(self.data | {'goal': ' 目标 ', 'criteria': '\n'})
        self.assertIs(replay(previous, current), True)
        for key, value in (('goal', 'PRIVATE'), ('criteria', 'PRIVATE'), ('grant_id', 'f' * 32)):
            with self.subTest(key=key):
                conflict = previous | {key: value}
                snapshot = conflict.copy()
                with self.assertRaises(ValueError) as error:
                    replay(previous, conflict)
                self.assertNotIn(value, str(error.exception))
                self.assertNotIn(previous['request_id'], str(error.exception))
                self.assertEqual(conflict, snapshot)
                self.assertEqual(previous, before)


A, T, U = 'test_dir/a.py', 'x/test_a.py', 'y/test_a.py'


def plan(edits=None, tests=None):
    edits = [A] if edits is None else edits
    tests = [T] if tests is None else tests
    return dict(edits=edits, tests=tests, reason='r',
                quotes={p: 'x' for p in edits + tests if type(p) is str})


class ScopeTests(unittest.TestCase):
    def setUp(self):
        self.edits = [A, T] + [f'a{i}' for i in range(15)]
        self.tests = [T, U] + [f't{i}' for i in range(7)]
        self.seen = dict.fromkeys(self.edits + self.tests + ['other/a.py'], 'x test')
        self.seen[A] = ' ' + 'x' * 201 + '\0'

    def check(self, data, valid=False, limit=16):
        args = data, self.edits, self.tests, self.seen, limit
        before = deepcopy(args)
        with self.subTest(plan=data, limit=limit):
            if valid:
                self.assertIsNone(validate(*args))
            else:
                with self.assertRaises(ValueError):
                    validate(*args)
            self.assertEqual(args, before)

    def test_valid(self):
        self.check(plan(), True, 1)
        data = plan(self.edits[:16], self.tests[:8])
        data['reason'] = '理' * 500
        data['quotes'][A] = 'x' * 200
        self.check(data, True)

    def test_fields(self):
        data = plan()
        for bad in (None, [], 1, 'plan', data | {'command': 'run'}, data | {'extra': 1}):
            self.check(bad)
        for key in data:
            missing = data.copy()
            del missing[key]
            self.check(missing)
            for value in (None, 1, False, [], {}):
                self.check(data | {key: value})

    def test_paths(self):
        self.check(plan([A, T]), limit=1)
        self.check(plan(self.edits))
        self.check(plan(tests=self.tests))
        self.check(plan([T]))
        self.check(plan([A, T], [U]))
        self.check(plan(['other/a.py']))
        self.check(plan([U]))
        self.check(plan(tests=[A]))
        for key, path in [('edits', A), ('tests', T)]:
            self.check(plan() | {key: path})
            self.check(plan() | {key: (path,)})
            for item in (path, '', 'a\0', None, True, 3, [], {}):
                self.check(plan(**{key: [path, item]}))
            source = self.seen.pop(path)
            self.check(plan())
            self.seen[path] = source

    def test_text(self):
        data = plan()
        for quotes in ({A: 'x'}, {T: 'x'}, {A: 'x', T: 'x', U: 'x'}):
            self.check(data | {'quotes': quotes})
        for value in ('', ' ', '\0', None, [], {}, 1, 'x' * 501):
            self.check(data | {'reason': value})
        for value in ('', ' ', '\0', None, [], {}, 1, 'test', 'x' * 201):
            self.check(data | {'quotes': {A: value, T: 'x'}})


if __name__ == '__main__':
    unittest.main()
