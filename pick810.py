"""Select top-level source modules for a subproject snapshot."""

import re

import layout86


_MODULE = re.compile(r'[A-Za-z_][A-Za-z0-9_]*[.](py|js)')
_SPECIAL = frozenset({'setup.py', 'conftest.py', 'sitecustomize.py', 'usercustomize.py'})


def _eligible(name):
    if not _MODULE.fullmatch(name):
        return False
    try:
        layout86.validate([name])
    except ValueError:
        return False
    return name.lower() not in _SPECIAL


def partition(names):
    """Return sorted selected and excluded basenames without changing names."""
    if type(names) is not list:
        raise ValueError('invalid name list')

    seen = set()
    selected = []
    excluded = []
    identities = set()
    for name in names:
        if (type(name) is not str or not name or not name.isprintable()
                or name in ('.', '..') or '/' in name or '\\' in name):
            raise ValueError('invalid basename')
        if name in seen:
            raise ValueError('duplicate basename')
        seen.add(name)

        if not _eligible(name):
            excluded.append(name)
            continue
        identity = name.lower()
        if identity in identities:
            raise ValueError('conflicting module names')
        if len(selected) >= 256:
            raise ValueError('too many modules')
        identities.add(identity)
        selected.append(name)

    return sorted(selected), sorted(excluded)
