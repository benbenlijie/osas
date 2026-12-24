"""OSAS 8.2: recall82.py"""
import re
from copy import deepcopy


def _project(x):
    return isinstance(x, str) and re.fullmatch('[0-9a-f]{24}', x)


def _text(x):
    return isinstance(x, str) and x.strip()


def recall(project, rows, include_global):
    if not _project(project) or type(include_global) is not bool or not isinstance(rows, list):
        raise ValueError('arguments')
    seen = set()
    local, shared = {}, {}
    for r in rows:
        if not isinstance(r, dict) or r.keys() != {'scope', 'key', 'kind', 'text', 'source', 'at', 'version'}:
            raise ValueError('fields')
        s, k, kind = r['scope'], r['key'], r['kind']
        if not ((s == 'global' or _project(s))
                and isinstance(k, str) and re.fullmatch('[a-z][a-z0-9-]{0,47}', k)
                and kind in ('preference', 'fact', 'decision', 'open')
                and (s != 'global' or kind == 'preference')
                and _text(r['text']) and _text(r['source'])
                and all(type(r[f]) is int and r[f] > 0 for f in ('at', 'version'))):
            raise ValueError('record')
        if (s, k) in seen:
            raise ValueError('duplicate')
        seen.add((s, k))
        if s == project:
            local[k] = r
        elif s == 'global' and include_global:
            shared[k] = r
    result = {'P:' + k: r for k, r in local.items()}
    result.update({'G:' + k: r for k, r in shared.items() if k not in local})
    return deepcopy(result)


def validate_usage(notes, pool):
    if not isinstance(notes, dict) or notes.keys() != pool.keys():
        raise ValueError('coverage')
    labels = ('apply', 'context', 'override')
    for n in notes.values():
        if not (isinstance(n, dict) and n.keys() == {'use', 'why'}
                and n['use'] in labels
                and _text(n['why']) and len(n['why']) <= 240
                and n['why'].strip() not in labels and '\x00' not in n['why']):
            raise ValueError('explanation')
