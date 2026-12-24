"""OSAS 8.1: evidence81.py"""


def _check(ok):
    if not ok:
        raise ValueError


def _text(x):
    return type(x) is str and bool(x.strip())


def _keys(d, names):
    _check(type(d) is dict and all(map(_text, d)) and set(d) == set(names.split()))


def choose_baseline(items):
    _check(type(items) is list)
    best, winner, tied = 0, '', False
    for row in items:
        _keys(row, 'id status rank')
        i, s, n = row['id'], row['status'], row['rank']
        _check(_text(i) and type(n) is int and n > 0)
        _check(_text(s) and s in ('verified', 'experiment', 'unknown'))
        if s == 'verified':
            if n > best:
                best, winner, tied = n, i, False
            elif n == best:
                tied = True
    _check(not tied)
    return winner


def validate_survey(report, goal, sources, required, baseline):
    r = report
    _keys(r, 'goal quotes baseline findings gaps')
    _check(_text(goal) and _text(r['goal']) and r['goal'] == goal)
    _check(type(sources) is dict and all(map(_text, sources)))
    _check(all(map(_text, sources.values())))
    _check(type(required) is list and required and all(map(_text, required)))
    q = r['quotes']
    _check(type(q) is dict and len(set(required)) == len(required))
    _check(set(required) <= q.keys())
    for i, text in q.items():
        _check(_text(i) and i in sources and _text(text))
        _check(len(text) <= 300 and text in sources[i])
    _check(type(baseline) is str and type(r['baseline']) is str)
    _check(r['baseline'] == baseline and (not baseline or baseline in q))
    _check(_text(r['findings']) and len(r['findings']) <= 1200)
    _check(type(r['gaps']) is list and not r['gaps'])
