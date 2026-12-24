"""Validate a proposed worktree scope against trusted source evidence."""


def _text(value, maximum):
    if (type(value) is not str or not 1 <= len(value) <= maximum
            or not value.strip() or '\0' in value):
        raise ValueError('invalid text')


def _paths(items, allowed, seen, maximum):
    if type(items) is not list or not 1 <= len(items) <= maximum:
        raise ValueError('invalid path list')
    paths = set()
    for path in items:
        if type(path) is not str or not path or '\0' in path:
            raise ValueError('invalid path')
        if path in paths or path not in allowed or path not in seen:
            raise ValueError('duplicate, unauthorized or unseen path')
        paths.add(path)
    return paths


def validate(plan, editable, suites, seen, limit, *, additions=()):
    if type(plan) is not dict or plan.keys() != {'edits', 'tests', 'quotes', 'reason'}:
        raise ValueError('invalid fields')
    edits = set() if additions and plan['edits']==[] else _paths(plan['edits'], editable, seen, limit)
    tests = _paths(plan['tests'], suites, seen, 8)
    test_edits = {p for p in edits if p.rsplit('/', 1)[-1].startswith('test_')}
    if (not additions and test_edits == edits) or not test_edits <= tests:
        raise ValueError('invalid test edits')
    quotes = plan['quotes']
    if type(quotes) is not dict or quotes.keys() != edits | tests:
        raise ValueError('invalid quote coverage')
    for path, quote in quotes.items():
        _text(quote, 200)
        if quote not in seen[path]:
            raise ValueError('quote not in source')
    _text(plan['reason'], 500)
    return None
