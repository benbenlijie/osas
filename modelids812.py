import re


_MODEL_ID = re.compile(r'[A-Za-z0-9][A-Za-z0-9._/:#-]{0,119}')
_PROVIDER = re.compile(r'[A-Za-z0-9_-]+/')


def candidates(engine, rows):
    if type(engine) is not str or engine not in ('codex', 'opencode', 'claude'):
        raise ValueError('invalid engine')
    if type(rows) is not list:
        raise ValueError('rows must be a list')

    result = []
    seen = set()
    for row in rows:
        if type(row) is not str or not _MODEL_ID.fullmatch(row):
            continue
        if '://' in row or '..' in row or '//' in row or row.endswith('/'):
            continue
        if engine == 'opencode' and not _PROVIDER.match(row):
            continue
        if row in seen:
            continue
        seen.add(row)
        result.append(row)
        if len(result) == 2048:
            break
    return result
