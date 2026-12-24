"""OSAS 8.7: 监督新增范围审批"""

import re

import layout86


_MODULE = re.compile(r'[A-Za-z_][A-Za-z0-9_]*\.(py|js)')
_RESERVED = frozenset({
    '__init__.py', 'conftest.py', 'setup.py',
    'sitecustomize.py', 'usercustomize.py',
})


def validate(create, existing, edits, limit, enabled):
    if type(limit) is not int or not 1 <= limit <= 100:
        raise ValueError('invalid limit')
    if type(enabled) is not bool:
        raise ValueError('invalid permission')
    if not all(isinstance(group, list) for group in (create, existing, edits)):
        raise ValueError('expected path lists')
    if create and enabled is not True:
        raise ValueError('creation disabled')
    if len(create) > 4 or len(edits) + len(create) > limit:
        raise ValueError('file limit exceeded')
    for group in (existing, edits):
        if not all(isinstance(path, str) for path in group):
            raise ValueError('invalid path type')

    parents = {path.rpartition('/')[0] for path in existing}
    seen = {path.casefold() for path in existing}
    for path in create:
        if not isinstance(path, str):
            raise ValueError('invalid path type')
        layout86.validate([path])
        parent, _, name = path.rpartition('/')
        if not _MODULE.fullmatch(name) or name.casefold() in _RESERVED:
            raise ValueError('invalid module')
        if parent not in parents:
            raise ValueError('no existing sibling')
        identity = path.casefold()
        if identity in seen:
            raise ValueError('path conflict')
        seen.add(identity)
    return None
