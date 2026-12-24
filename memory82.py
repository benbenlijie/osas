import re


def _check(ok):
    if not ok:
        raise ValueError('invalid memory or change')


def _fields(obj, names):
    _check(type(obj) is dict and all(type(k) is str for k in obj)
           and obj.keys() == set(names.split()))


def _positive(n):
    _check(type(n) is int and n > 0)


def _key(k):
    _check(type(k) is str and re.fullmatch('[a-z][a-z0-9-]{0,47}', k))


def validate_book(book):
    _fields(book, 'scope rev items')
    scope, rev, items = book['scope'], book['rev'], book['items']
    _check(type(scope) is str and re.fullmatch('global|[a-f0-9]{24}', scope))
    _check(type(rev) is int and rev >= 0)
    _check(type(items) is dict and len(items) <= 12)
    for key, item in items.items():
        _key(key)
        _fields(item, 'kind text source at version')
        kind = item['kind']
        _check(type(kind) is str and kind in ('preference', 'fact', 'decision', 'open'))
        _check(scope != 'global' or kind == 'preference')
        for field, limit in (('text', 400), ('source', 160)):
            s = item[field]
            _check(type(s) is str and len(s) <= limit and s.strip() and '\0' not in s)
        _positive(item['at'])
        _positive(item['version'])
        _check(item['version'] <= rev)


def apply_change(book, change, now):
    validate_book(book)
    _positive(now)
    _check(type(change) is dict)
    op = change.get('op')
    _check(type(op) is str and op in ('add', 'replace', 'forget'))
    _fields(change, 'op key rev confirm' + ('' if op == 'forget' else ' kind text source'))
    _check(change['confirm'] is True)
    _check(type(change['rev']) is int and change['rev'] == book['rev'])
    key = change['key']
    _key(key)
    items = {k: v.copy() for k, v in book['items'].items()}
    _check((key in items) == (op != 'add'))
    rev = book['rev'] + 1
    if op == 'forget':
        del items[key]
    else:
        items[key] = dict(kind=change['kind'], text=change['text'],
                          source=change['source'], at=now, version=rev)
    result = dict(scope=book['scope'], rev=rev, items=items)
    validate_book(result)
    return result
