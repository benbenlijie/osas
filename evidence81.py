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


def _ledger_sources(revisions, sources):
    _check(type(revisions) is dict and all(map(_text, revisions)))
    for versions in revisions.values():
        _check(type(versions) is list and versions and all(map(_text, versions)))
        _check(len(set(versions)) == len(versions))
    _check(type(sources) is dict and all(map(_text, sources)))
    refs = {key: key for key in sources}
    facts = {}
    for key, row in sources.items():
        _keys(row, 'ac candidate observation aliases')
        ac, candidate = row['ac'], row['candidate']
        _check(_text(ac) and ac in revisions)
        _check(_text(candidate) and candidate in revisions[ac])
        _check(_text(row['observation']) and type(row['aliases']) is list)
        for alias in row['aliases']:
            _check(_text(alias) and alias not in refs)
            refs[alias] = key
        facts[key] = dict(ac=ac, candidate=candidate, observation=row['observation'])
    return refs, facts


def build_ledger(ac, revisions, sources, interpretations, previous=None):
    """Build one item's ledger from controller records and new interpretations.

    The controller supplies oldest-to-current candidate IDs per item, immutable
    source observations keyed by canonical ID, and the prior ledger if any.
    Keep historical sources available for revalidation. Critical findings stay
    open across revisions. Interpretations cannot declare a resolution.
    """
    refs, facts = _ledger_sources(revisions, sources)
    _check(_text(ac) and ac in revisions and type(interpretations) is list)
    versions = revisions[ac]
    current = versions[-1]
    groups = {'support': {}, 'counter': {}, 'critical': {}}

    if previous is not None:
        _keys(previous, 'ac candidate observations support counter critical')
        old, observed = previous['candidate'], previous['observations']
        _check(_text(previous['ac']) and previous['ac'] == ac)
        _check(_text(old) and old in versions and type(observed) is dict)
        seen = set()
        for kind in groups:
            rows = previous[kind]
            _check(type(rows) is dict)
            for key, texts in rows.items():
                _check(_text(key) and key in facts and key in observed)
                fact = facts[key]
                _check(observed[key] == fact and fact['ac'] == ac)
                _check(type(texts) is list and texts and all(map(_text, texts)))
                seen.add(key)
                if kind == 'critical':
                    _check(versions.index(fact['candidate']) <= versions.index(old))
                else:
                    _check(fact['candidate'] == old)
                    if old != current:
                        continue
                groups[kind][key] = set(texts)
        _check(seen == observed.keys())

    for row in interpretations:
        _keys(row, 'ac candidate source kind interpretation')
        _check(all(map(_text, row.values())))
        _check(row['ac'] == ac and row['candidate'] == current)
        ref, kind = row['source'], row['kind']
        _check(ref in refs and kind in groups)
        key = refs[ref]
        fact = facts[key]
        _check(fact['ac'] == ac and fact['candidate'] == current)
        groups[kind].setdefault(key, set()).add(row['interpretation'])

    used = set().union(*groups.values())
    ledger = dict(ac=ac, candidate=current,
                  observations={key: facts[key] for key in sorted(used)})
    for kind, rows in groups.items():
        ledger[kind] = {key: sorted(rows[key]) for key in sorted(rows)}
    return ledger
