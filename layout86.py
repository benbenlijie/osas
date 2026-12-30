"""Conservative project layout precheck, not a secret scanner."""

import re


_DIRECTORY = re.compile(r'[A-Za-z_][A-Za-z0-9_]*')
_FILENAME = re.compile(
    r'[A-Za-z0-9_][A-Za-z0-9_.-]*[.](py|md|js|ts|css|html|txt|json)'
)
_BLOCKED = frozenset(
    'node_modules venv __pycache__ dist build private secrets'.split()
)
_SENSITIVE = frozenset(
    'secret secrets password passwords credentials token tokens auth key keys env'.split()
)


def validate(paths, *, project=False):
    """Validate the original file paths without normalizing or modifying them."""
    if not isinstance(paths, list) or not 1 <= len(paths) <= 256:
        raise ValueError('invalid path list')

    seen = set()
    for path in paths:
        if not isinstance(path, str) or not 1 <= len(path) <= 240:
            raise ValueError('invalid path')
        parts = path.split('/')
        if not 1 <= len(parts) <= (10 if project else 6):
            raise ValueError('invalid depth')
        if any('..' in part or part.lower() in _BLOCKED for part in parts):
            raise ValueError('blocked component')
        directory = re.compile(r'[A-Za-z_][A-Za-z0-9_-]*') if project else _DIRECTORY
        if not all(directory.fullmatch(part) for part in parts[:-1]):
            raise ValueError('invalid directory')
        filename = parts[-1]
        if not _FILENAME.fullmatch(filename) and not (project and re.fullmatch(r'[A-Za-z0-9_][A-Za-z0-9_.-]*[.](jsx|tsx|toml|yaml|yml|cjs)',filename)):
            raise ValueError('invalid filename')

        stem = filename.rsplit('.', 1)[0].lower()
        if _SENSITIVE.intersection(re.split(r'[._-]', stem)):
            raise ValueError('sensitive filename')
        identity = path.lower()
        if identity in seen:
            raise ValueError('duplicate path')
        seen.add(identity)
    return None
