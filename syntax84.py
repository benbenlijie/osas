"""OSAS 8.4: syntax84.py"""
import json
import re

W = ' \t\r\n'


def _reject(_):
    raise ValueError


def _unique(pairs):
    d = dict(pairs)
    if len(d) != len(pairs):
        raise ValueError
    return d


_decoder = json.JSONDecoder(object_pairs_hook=_unique, parse_constant=_reject,
                            parse_int=lambda _: 0, parse_float=lambda _: 0)


def _early(s):
    # Decode whole top-level members, never search inside strings or children.
    i = 0
    while s[i] in '{,':
        key, i = _decoder.raw_decode(s, re.compile(r'[ \t\r\n]*').match(s, i+1).end())
        i = re.compile(r'[ \t\r\n]*:[ \t\r\n]*').match(s, i).end()
        value, i = _decoder.raw_decode(s, i)
        if key == 'survey':
            if (type(value) is dict and next(reversed(value)) == 'findings'
                    and re.match(r'[ \t\r\n]*,[ \t\r\n]*"gaps"', s[i:])):
                return s[:i-1] + s[i:]
            break
        i = re.compile(r'[ \t\r\n]*').match(s, i).end()
    raise ValueError


def _valid(d, tag, phase):
    if type(d) is not dict or d.get('tag') != tag:
        return False
    if phase == 'PLAN':
        return (d.keys() == {'tag', 'acs', 'task', 'order'}
                and type(d['acs']) is list and d['acs']
                and type(d['task']) is str and d['task'].strip()
                and type(d['order']) is dict and d['order'].get('actor') == 'main')
    v = d.get('survey')
    return (d.keys() <= {'tag', 'survey', 'route', 'memoryUse', 'brief'}
            and type(d.get('route')) is dict and type(v) is dict
            and type(v.get('findings')) is str and v.get('gaps') == [])


def classify(raw, tag, phase):
    if (not all(type(x) is str and x for x in (raw, tag, phase))
            or len(raw) > 60000 or phase not in ('SURVEY', 'PLAN')):
        return ''
    try:
        s = raw.strip(W)
        try:
            _decoder.decode(s)
            return ''
        except json.JSONDecodeError:
            pass
        if s.startswith('```json\n') and s.endswith('\n```') and not s.endswith('\r\n```'):
            kind, candidate = 'fence', s[8:-4]
        elif re.search(r',[ \t\r\n]*}\Z', s):
            kind, candidate = 'comma', s[:s.rindex(',')] + '}'
        elif phase == 'SURVEY' and s.startswith('{'):
            kind, candidate = 'early-close', _early(s)
        else:
            return ''
        return kind if _valid(_decoder.decode(candidate), tag, phase) else ''
    except Exception:
        return ''
