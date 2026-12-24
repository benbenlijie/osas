"""OSAS Alpha 7.1 · replay71.py · 离线重验的原子状态转换"""
import json
from copy import deepcopy
from hashlib import sha256


def replay(s, record, now, accept) -> dict:
    s, record = deepcopy(s), deepcopy(record)
    s.update(status='RUNNING', notice='', notification='')
    req, reply = s['pending'], record['reply']
    src = req['phase']
    data = json.dumps(reply, sort_keys=True, separators=(',', ':')).encode()
    s['receipts'].append(dict(**req, session=record['session'],
                              outputSha=sha256(data).hexdigest(), end=now))
    s['pending'] = None
    try:
        accept(s, req, reply)
    except BaseException:
        raise ValueError from None
    if s.get('result') is not None:
        raise ValueError
    match src, s.get('phase'), s.get('ticket'):
        case 'WORK', 'REVIEW', None:
            pass
        case 'REVIEW', 'GATE', None | {'kind': 'execute'}:
            pass
        case 'REVIEW', 'PLAN', None:
            review = s.get('review')
            if not isinstance(review, dict) or not any(
                isinstance(v, dict) and v.get('verdict') == 'REVISE'
                for v in review.values()
            ):
                raise ValueError
        case _:
            raise ValueError
    s.update(status='PAUSED', ticket=None, nextCheck=0)
    return s
