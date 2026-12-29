import re


_MODEL_ID = re.compile(r'[A-Za-z0-9][A-Za-z0-9._/:#-]{0,119}')
_PROVIDER = re.compile(r'[A-Za-z0-9_-]+/')


def candidates(engine, rows):
    if type(engine) is not str or engine not in ('codex', 'opencode', 'claude'):
        raise ValueError('invalid engine')
    if type(rows) is not list:
        raise ValueError('rows must be a list')

    result = {}
    for row in rows:
        add_model(result, engine, row)
    return list(result)


def add_model(result, engine, row):
    """Apply the same ID policy to a batch and to streamed catalog entries."""
    if len(result) >= 2048 or type(row) is not str or not _MODEL_ID.fullmatch(row):
        return
    if '://' in row or '..' in row or '//' in row or row.endswith('/'):
        return
    if engine == 'opencode' and not _PROVIDER.match(row):
        return
    result[row] = None
