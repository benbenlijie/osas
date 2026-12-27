"""OSAS 8.5: roadmap85.py"""


def _ids(items):
    """Validate identifiers before hashing them."""
    if not isinstance(items, list):
        raise ValueError('expected a list')
    if any(not isinstance(x, str) or not x.strip() for x in items):
        raise ValueError('invalid AC identifier')
    try:
        unique = set(items)
    except TypeError as exc:
        raise ValueError('unhashable AC identifier') from exc
    if len(unique) != len(items):
        raise ValueError('duplicate AC identifier')
    return unique


def build(acs, depends, passed):
    """Compute the roadmap using only currently effective evidence."""
    known = _ids(acs)
    if not known:
        raise ValueError('empty roadmap')
    if not isinstance(depends, dict) or depends.keys() != known:
        raise ValueError('dependency keys must match acs')
    evidence = _ids(passed)
    if not evidence <= known:
        raise ValueError('unknown passed AC')

    earlier = set()
    effective = set()
    rows = []
    next_ac = None
    for ac in acs:
        deps = depends[ac]
        if not _ids(deps) <= earlier:
            raise ValueError('dependencies must precede the AC')
        earlier.add(ac)
        waiting = [dep for dep in deps if dep not in effective]
        if waiting:
            state = 'BLOCKED'
        elif ac in evidence:
            state = 'PASS'
            effective.add(ac)
        else:
            state = 'READY'
            if next_ac is None:
                next_ac = ac
        rows.append(dict(ac=ac, state=state, waiting=waiting))
    return dict(nextAC=next_ac, rows=rows)


def choose_ready(route, failures, revisions):
    """Prefer revisions, then fewer failures, breaking ties in route order."""
    ready = (row['ac'] for row in route['rows'] if row['state'] == 'READY')
    return min(ready, key=lambda ac: (ac not in revisions, failures.get(ac, 0)),
               default=None)
