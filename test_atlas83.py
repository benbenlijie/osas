"""OSAS 8.3: test_atlas83.py"""

import ast
import unittest
from copy import deepcopy
from unittest.mock import patch

from atlas83 import imports, links


class AtlasTests(unittest.TestCase):
    def test_empty_inputs(self):
        self.assertEqual(imports({}, []), {'edges': [], 'invalid': []})
        self.assertEqual(links([], []), {})
        self.assertEqual(links([{'id': 'only', 'issues': [], 'paths': []}], []), {
            'only': {'related': [], 'decisions': []},
        })

    def test_absolute_local_imports_and_syntax_errors(self):
        files = {
            'z.py': (
                'import gamma, beta.sub as alias, external\n'
                'import gamma as other\n'
                'def nested():\n'
                '    if False:\n'
                '        from alpha.sub import item as renamed\n'
                '        import delta\n'
                'from beta import item\n'
                'raise AssertionError()\n'
            ),
            'a.py': 'from gamma import item as alias\nimport z, gamma',
            'alpha.py': '', 'beta.py': '', 'gamma.py': '', 'delta.py': '',
            'alias.py': '', 'item.py': '', 'renamed.py': '', 'sub.py': '',
            'broken_z.py': 'import gamma\nif :',
            'broken_a.py': 'def incomplete(',
        }
        paths = ['z.py', 'broken_z.py', 'a.py', 'broken_a.py', 'z.py', 'broken_z.py']
        before = deepcopy((files, paths))
        result = imports(files, paths)
        self.assertEqual((files, paths), before)
        self.assertEqual(list(result), ['edges', 'invalid'])
        self.assertEqual(result, {
            'edges': [
                ['a.py', 'gamma.py'], ['a.py', 'z.py'],
                ['z.py', 'alpha.py'], ['z.py', 'beta.py'],
                ['z.py', 'delta.py'], ['z.py', 'gamma.py'],
            ],
            'invalid': ['broken_a.py', 'broken_z.py'],
        })

    def test_source_scope_and_excluded_imports(self):
        files = {
            'main.py': (
                'import main, os\n'
                'from main.sub import value\n'
                'from .relative import value\n'
                'from .. import relative\n'
                'from external import local\n'
                'import local\n'
                '__import__("dynamic")\n'
                'importlib.import_module("dynamic")\n'
                'text = "import hidden"\n'
                '# import hidden\n'
            ),
            'local.py': 'import hidden',
            'relative.py': '', 'dynamic.py': '', 'hidden.py': '',
            'value.py': '', 'external.txt': '',
            'unselected.py': 'not valid syntax!',
            'notes.txt': 'import hidden',
            'upper.PY': 'import hidden',
        }
        paths = ['missing.py', 'notes.txt', 'upper.PY', 'main.py']
        before = deepcopy((files, paths))
        with patch('atlas83.ast.parse', wraps=ast.parse) as parse:
            result = imports(files, paths)
            self.assertEqual(parse.call_count, 1)
            self.assertEqual(parse.call_args.args[0], files['main.py'])
        self.assertEqual(result, {'edges': [['main.py', 'local.py']], 'invalid': []})
        self.assertEqual((files, paths), before)

    def test_history_intersections_and_decisions(self):
        runs = [
            {'id': 'z', 'issues': ['q', 'b', 'q'], 'paths': ['old.py']},
            {'id': 'a', 'issues': ['other'], 'paths': ['y.py', 'c.py', 'y.py']},
            {'id': 'm', 'issues': ['x', 'd', 'x'], 'paths': ['z.py', 'a.py', 'z.py']},
            {'id': 'near', 'issues': ['none'], 'paths': ['none.py'],
             'name': 'same', 'goal': 'same', 'time': 10},
            {'id': 'last', 'issues': ['x', 'q', 'b', 'd', 'b', 'new'],
             'paths': ['z.py', 'y.py', 'c.py', 'a.py', 'z.py'],
             'name': 'same', 'goal': 'same', 'time': 11},
        ]
        decisions = ['x', 'unused', 'b', 'x', 'new', 'a.py', 'other']
        before = deepcopy((runs, decisions))
        result = links(runs, decisions)
        self.assertEqual((runs, decisions), before)
        self.assertEqual(list(result), ['z', 'a', 'm', 'near', 'last'])
        self.assertEqual(result, {
            'z': {'related': [], 'decisions': ['b']},
            'a': {'related': [], 'decisions': ['other']},
            'm': {'related': [], 'decisions': ['x']},
            'near': {'related': [], 'decisions': []},
            'last': {
                'related': [
                    {'id': 'z', 'issues': ['b', 'q'], 'paths': []},
                    {'id': 'a', 'issues': [], 'paths': ['c.py', 'y.py']},
                    {'id': 'm', 'issues': ['d', 'x'], 'paths': ['a.py', 'z.py']},
                ],
                'decisions': ['b', 'new', 'x'],
            },
        })

    def test_issue_and_path_names_do_not_cross_match(self):
        runs = [
            {'id': 'first', 'issues': ['a.py'], 'paths': ['b.py']},
            {'id': 'second', 'issues': ['b.py'], 'paths': ['a.py']},
        ]
        self.assertEqual(links(runs, ['a.py']), {
            'first': {'related': [], 'decisions': ['a.py']},
            'second': {'related': [], 'decisions': []},
        })


if __name__ == '__main__':
    unittest.main()
