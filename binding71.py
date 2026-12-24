"""OSAS Alpha 7.1 · binding71.py · 异常恢复之前的身份核验"""
import json
from hashlib import sha256


def eligible(s, record, now) -> bool:
    if not isinstance(s, dict) or not isinstance(record, dict):
        return False
    if set(record) != {'request', 'session', 'prompt', 'reply'}:
        return False
    try:
        cfg, p, d = s['config'], s['pending'], s['diagnostic']
        role = {'WORK': 'main', 'REVIEW': 'supervisor'}[s['phase']]
        sessions = s['sessions']
        a, b = sessions['main'], sessions['supervisor']
        prompt, reply = record['prompt'], record['reply']
        n = d['errorCount']
        if not all(isinstance(x, str) and x for x in (a, b, prompt, reply)):
            return False
        data = json.dumps(prompt, sort_keys=True, separators=(',', ':'))
        return (
            s['status'] == 'RECONCILE' and cfg['target']['kind'] == 'patch'
            and now < s['deadline']
            and s.get('ticket') is None and s.get('result') is None
            and isinstance(p, dict) and p['phase'] == s['phase']
            and p['role'] == role and cfg[role] == 'codex'
            and a != b and record['session'] == sessions[role]
            and isinstance(record['request'], dict) and record['request'] == p
            and p['inputSha'] == sha256(data.encode()).hexdigest()
            and type(n) is int and n > 0
            and d['completedMessageSha'] == sha256(reply.encode()).hexdigest()
        )
    except (KeyError, TypeError, UnicodeError):
        return False
