"""OSAS 8.4: remedy84.py"""


def _require(ok):
    if not ok:
        raise ValueError


def validate_plan(card, fault, order):
    fields = ('cause', 'change', 'verify')
    _require(type(card) is dict and set(card) == {'fault', 'path', 'line', *fields})
    _require(isinstance(order, dict) and order.get('actor') == 'main')
    _require(all(order.get(k) == fault[k] for k in ('ac', 'issue')))
    method = order.get('method')
    _require(isinstance(method, str) and method.strip() and method != fault['method'])
    _require(type(card['fault']) is type(fault['id']) and card['fault'] == fault['id'])
    _require(type(card['line']) is int and any(
        card['path'] == r['path'] and card['line'] == r['line']
        for r in fault['rows']))
    seen = set()
    for key in fields:
        text = card[key]
        _require(isinstance(text, str) and 1 <= len(text) <= 500 and '\0' not in text)
        text = text.strip()
        _require(text and text != key and text not in seen)
        _require(text != card['path'] and text != card['fault'])
        seen.add(text)


def validate_fix(before, after, protected, rows):
    _require(before and before.keys() == after.keys() and before != after)
    _require(all(p in before and before[p] == after[p] for p in protected))
    _require(isinstance(rows, list))
    edited = passed = False
    for row in rows:
        _require(isinstance(row, dict) and isinstance(row.get('tool'), str))
        if row['tool'] in ('replace_source', 'create_source', 'move_source', 'delete_source'):
            edited = True
            passed = False
        elif row['tool'] == 'run_tests':
            passed = row.get('status') == 'PASS'
    _require(edited and passed)
