"""OSAS 8.3: brief83.py"""


_LABELS = {
    'known': '已知',
    'resolved': '已解决',
    'missing': '缺口',
    'shortest': '最短路径',
}


def _source_ids(values, *, allow_empty=False):
    if type(values) is not list or (not values and not allow_empty):
        raise ValueError('invalid source list')
    seen = set()
    for value in values:
        if type(value) is not str or not value.strip() or '\x00' in value:
            raise ValueError('invalid source ID')
        if value in seen:
            raise ValueError('duplicate source ID')
        seen.add(value)
    return seen


def validate_brief(card, refs, required, first):
    """Validate brief structure and source coverage without changing inputs."""
    if type(card) is not dict or card.keys() != _LABELS.keys() | {'first'}:
        raise ValueError('invalid card fields')
    if type(first) is not str or not first.strip():
        raise ValueError('invalid first AC')
    if type(card['first']) is not str or card['first'] != first:
        raise ValueError('first AC mismatch')

    allowed = _source_ids(refs)
    needed = _source_ids(required, allow_empty=True)
    if not needed <= allowed:
        raise ValueError('unknown required source')

    texts = set()
    cited = set()
    for name, label in _LABELS.items():
        section = card[name]
        if type(section) is not dict or section.keys() != {'text', 'refs'}:
            raise ValueError(f'invalid {name} fields')
        text = section['text']
        if type(text) is not str or not 1 <= len(text) <= 500 or '\x00' in text:
            raise ValueError(f'invalid {name} text')
        stripped = text.strip()
        if not stripped or stripped in (name, label) or stripped in texts:
            raise ValueError(f'empty, placeholder or repeated {name} text')
        if stripped in allowed:
            raise ValueError(f'{name} text contains only a source ID')
        texts.add(stripped)

        sources = _source_ids(section['refs'])
        if not sources <= allowed:
            raise ValueError(f'unknown {name} source')
        cited.update(sources)

    if not needed <= cited:
        raise ValueError('missing required source')
    return None
