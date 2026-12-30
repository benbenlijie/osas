"""OSAS 8.7: 多栈测试分类"""

import ast
import re


_PY = re.compile(r'(?:test_[A-Za-z0-9_]+|[A-Za-z_][A-Za-z0-9_]*_test)\.py')
_JS = re.compile(r'[A-Za-z0-9_][A-Za-z0-9_.-]*\.(?:test|spec)\.c?js')


def _has_test(body):
    return any(isinstance(n, ast.FunctionDef) and n.name.startswith('test_')
               for n in body)


def classify(files, unit_tests):
    result = dict.fromkeys(unit_tests, 'unittest')
    for path, source in files.items():
        name = path.rsplit('/', 1)[-1]
        if _PY.fullmatch(name):
            try:
                body = ast.parse(source).body
            except SyntaxError:
                continue
            if _has_test(body):
                result[path] = 'pytest'
            elif path not in result and any(
                isinstance(n, ast.ClassDef) and n.name.startswith('Test')
                and _has_test(n.body) for n in body
            ):
                result[path] = 'pytest'
        elif _JS.fullmatch(name):
            if "'node:test'" in source or '"node:test"' in source:
                result[path] = 'node'
    return dict(sorted(result.items()))
