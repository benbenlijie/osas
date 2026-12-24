"""OSAS 8.3: habits83.py"""

import re


_PREFIXES = ('请', '以后', '始终', '不要', '优先', '每次', '我希望')
_BLOCKED = (
    '授权', '批准', '预算', '密码', '密钥', '令牌', '部署', '支付',
    '仅本次', 'token', 'secret', 'password', '\x00',
)
_SPLIT = re.compile(r'[。！？!?；;\r\n]')


def _normalize(text):
    return ' '.join(text.split())


def fragments(text):
    """Return distinct eligible feedback fragments in first-seen order."""
    lowered = text.lower()
    if any(word in lowered for word in _BLOCKED):
        return []
    seen = {}
    for part in _SPLIT.split(text):
        fragment = _normalize(part)
        if 4 <= len(fragment) <= 120 and fragment.startswith(_PREFIXES):
            seen[fragment] = None
    return list(seen)


def patterns(events, known):
    """Return preference suggestions with distinct jobs in first-seen order."""
    existing = {_normalize(text) for text in known}
    support = {}
    for event in events:
        if event['kind'] != 'feedback':
            continue
        for text in fragments(event['text']):
            if text not in existing:
                support.setdefault(text, {})[event['job']] = None

    suggestions = [
        {'text': text, 'jobs': list(jobs)}
        for text, jobs in support.items() if len(jobs) >= 2
    ]
    return sorted(suggestions, key=lambda item: (-len(item['jobs']), item['text']))
