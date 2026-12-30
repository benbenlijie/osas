"""Static stack and unittest candidate detection."""
import ast
import re


def _frameworks(tree):
    packages = set()
    for node in ast.walk(tree):
        if isinstance(node, ast.Import):
            packages.update(a.name.split('.')[0] for a in node.names)
        elif isinstance(node, ast.ImportFrom) and not node.level:
            packages.add(node.module.split('.')[0])
    return packages & {'unittest', 'pytest'}


def _candidate(tree):
    qualified = direct = False
    for node in tree.body:
        if isinstance(node, ast.Import):
            qualified |= any(a.name == 'unittest' and not a.asname for a in node.names)
        elif isinstance(node, ast.ImportFrom) and not node.level and node.module == 'unittest':
            direct |= any(a.name == 'TestCase' and not a.asname for a in node.names)

    for cls in tree.body:
        if not isinstance(cls, ast.ClassDef):
            continue
        if not any(isinstance(m, ast.FunctionDef) and m.name.startswith('test_')
                   for m in cls.body):
            continue
        for base in cls.bases:
            match base:
                case ast.Name(id='TestCase') if direct:
                    return True
                case ast.Attribute(value=ast.Name(id='unittest'), attr='TestCase') if qualified:
                    return True
    return False


def analyze(files):
    stacks, frameworks, tests, invalid = set(), set(), set(), set()
    for path, text in files.items():
        if path.endswith(('.js', '.jsx', '.cjs')):
            stacks.add('JavaScript')
        elif path.endswith(('.ts', '.tsx')):
            stacks.add('TypeScript')
        elif path.endswith('.py'):
            stacks.add('Python')
            try:
                tree = ast.parse(text)
            except (SyntaxError, ValueError, RecursionError):
                invalid.add(path)
                continue
            found = _frameworks(tree)
            frameworks.update(found)
            if ('pytest' not in found and
                    re.fullmatch(r'test_[A-Za-z0-9_]+[.]py', path.rsplit('/', 1)[-1]) and
                    _candidate(tree)):
                tests.add(path)
    return dict(stacks=sorted(stacks), frameworks=sorted(frameworks),
                tests=sorted(tests), invalid=sorted(invalid))
