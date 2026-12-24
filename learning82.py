"""OSAS 8.2: learning82.py"""
import re


def sources(s):
    out = {}

    def add(ref, value):
        if isinstance(value, str) and value.strip():
            out[ref] = value

    config = s.get('config')
    if isinstance(config, dict):
        add('GOAL', config.get('goal'))
        add('MATERIAL', config.get('source'))
    decisions = s.get('decisions')
    if isinstance(decisions, list):
        for i, d in enumerate(decisions, 1):
            if isinstance(d, dict) and d.get('answer') != '仅批准当前派单':
                add(f'D{i}', d.get('answer'))
    review = s.get('review')
    if isinstance(review, dict):
        for ref, entry in review.items():
            if isinstance(ref, str) and ref.startswith('AC') and isinstance(entry, dict):
                add(ref, entry.get('reason'))
    return out


def propose(s, items):
    if not isinstance(items, list) or len(items) > 3:
        raise ValueError('items')
    refs = sources(s)
    seen = set()
    out = []
    for item in items:
        if not isinstance(item, dict) or item.keys() != {'key', 'kind', 'text', 'ref', 'quote'}:
            raise ValueError('fields')
        if any(not isinstance(v, str) or not v.strip() or '\0' in v for v in item.values()):
            raise ValueError('value')
        key, kind = item['key'], item['kind']
        ref, quote = item['ref'], item['quote']
        if not re.fullmatch('[a-z][a-z0-9-]{0,47}', key) or key in seen:
            raise ValueError('key')
        if kind not in ('preference', 'fact', 'decision', 'open'):
            raise ValueError('kind')
        if ref.startswith('AC') and kind not in ('fact', 'open'):
            raise ValueError('review kind')
        if len(item['text']) > 400 or len(quote) > 120:
            raise ValueError('length')
        if ref not in refs or quote not in refs[ref]:
            raise ValueError('quote')
        seen.add(key)
        out.append({**item, 'source': s['id'] + ':' + ref + ':' + quote})
    return out
