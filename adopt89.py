"""Validate a Codex thread identifier and its initial handoff report."""

import re


_UUID = re.compile(r'[0-9a-f]{8}-(?:[0-9a-f]{4}-){3}[0-9a-f]{12}')
_ZERO = '00000000-0000-0000-0000-000000000000'
_SECTIONS = ('prior', 'risk', 'adjustment', 'next')
_KEYS = {'role', 'executor', 'goal', *_SECTIONS}


def thread_id(value):
    if not isinstance(value, str):
        raise ValueError('invalid thread identifier')
    bare = value.removeprefix('codex://threads/')
    if not _UUID.fullmatch(bare) or bare == _ZERO:
        raise ValueError('invalid thread identifier')
    return bare


def validate(report, goal):
    if not isinstance(goal, str) or not goal.strip():
        raise ValueError('invalid goal')
    if type(report) is not dict or report.keys() != _KEYS:
        raise ValueError('invalid report keys')
    for key, expected in (('role', 'supervisor'), ('executor', 'main'), ('goal', goal)):
        if not isinstance(report[key], str) or report[key] != expected:
            raise ValueError('invalid ' + key)

    seen = set()
    for key in _SECTIONS:
        text = report[key]
        if not isinstance(text, str) or not 1 <= len(text) <= 500 or not text.isprintable():
            raise ValueError('invalid ' + key)
        trimmed = text.strip()
        if not trimmed or trimmed in seen:
            raise ValueError('blank or duplicate ' + key)
        seen.add(trimmed)
