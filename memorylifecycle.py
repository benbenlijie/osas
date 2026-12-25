"""Validate and reconcile layered project memory and lifecycle signals."""

from collections import defaultdict
from copy import deepcopy
from math import isfinite


LAYERS = ('contract', 'fact', 'hypothesis', 'handoff')
STATUSES = ('verified', 'hypothesis', 'stale', 'conflicted')

_RECORD_FIELDS = {
    'id', 'layer', 'key', 'value', 'status', 'source', 'recorded_at',
    'verified_at', 'expires_at', 'authority', 'approved_by', 'evidence',
}
_FORBIDDEN = (
    'authorization', 'token', 'ticket', 'budget', 'secret', 'password',
    'credential', 'api_key',
)
_DEFAULT_LIMITS = {'tokens': 100, 'turns': 20, 'minutes': 60, 'empty_rounds': 4}
_COUNTERS = {
    'tokens_used': ('tokens', 'token_limit'),
    'turns_used': ('turns', 'turn_limit'),
    'minutes_used': ('minutes', 'time_limit'),
    'empty_rounds': ('empty_rounds', 'loop_stall'),
}
_EVENTS = {
    'contradiction': 'contradiction',
    'verification_failed': 'verification_failure',
    'session_lost': 'session_lost',
    'owner_requested': 'owner_request',
}


def _check_fields(data, fields, name):
    if not isinstance(data, dict) or data.keys() != fields:
        raise ValueError(f'Invalid {name} fields')


def _nonempty(value):
    return isinstance(value, str) and bool(value.strip())


def _check_time(value, name):
    if type(value) not in (int, float) or value < 0:
        raise ValueError(f'Invalid {name}')
    if isinstance(value, float) and not isfinite(value):
        raise ValueError(f'Invalid {name}')


def validate_record(record):
    """Return an independent copy after validating the record and its authority."""
    _check_fields(record, _RECORD_FIELDS, 'record')
    for field in ('id', 'key', 'value', 'source', 'layer', 'status', 'authority'):
        if not _nonempty(record[field]):
            raise ValueError(f'Invalid {field}')
    for field in ('approved_by', 'evidence'):
        if record[field] is not None and not _nonempty(record[field]):
            raise ValueError(f'Invalid {field}')
    for field in ('key', 'value'):
        text = record[field].lower()
        if any(word in text for word in _FORBIDDEN):
            raise ValueError(f'Forbidden content in {field}')

    layer = record['layer']
    status = record['status']
    authority = record['authority']
    if layer not in LAYERS or status not in STATUSES:
        raise ValueError('Invalid layer or status')

    recorded = record['recorded_at']
    verified = record['verified_at']
    expires = record['expires_at']
    _check_time(recorded, 'recorded_at')
    if verified is not None:
        _check_time(verified, 'verified_at')
        if verified < recorded:
            raise ValueError('Verification precedes recording')
    if expires is not None:
        _check_time(expires, 'expires_at')
        if expires <= recorded:
            raise ValueError('Expiry must follow recording')

    approval = record['approved_by']
    evidence = record['evidence']
    if layer == 'contract':
        if status != 'verified' or authority != 'owner' or approval is None:
            raise ValueError('Contract requires owner approval and verification')
    elif layer == 'fact':
        if authority not in ('verified_evidence', 'owner'):
            raise ValueError('Invalid fact authority')
    else:
        if verified is not None or approval is not None or evidence is not None:
            raise ValueError('Unverified layer cannot carry verification metadata')
        if layer == 'hypothesis':
            if status != 'hypothesis' or authority != 'agent':
                raise ValueError('Invalid hypothesis status or authority')
        elif status not in ('hypothesis', 'stale') or authority != 'session':
            raise ValueError('Invalid handoff status or authority')
    if status == 'verified' and (verified is None or evidence is None):
        raise ValueError('Verified records require a verification time and evidence')
    return deepcopy(record)


def reconcile(records, now):
    """Build a current view without promoting hypotheses or resolving disputes."""
    _check_time(now, 'now')
    if not isinstance(records, list):
        raise ValueError('Records must be a list')
    view = {
        'contract': {}, 'facts': {}, 'hypotheses': {}, 'handoff': {},
        'conflicts': [], 'stale_ids': [],
    }
    seen = set()
    groups = defaultdict(list)
    conflicts = defaultdict(list)
    for item in records:
        record = validate_record(item)
        record_id = record['id']
        if record_id in seen:
            raise ValueError('Duplicate record id')
        seen.add(record_id)
        status = record['status']
        expires = record['expires_at']
        if status == 'stale' or (expires is not None and expires <= now):
            view['stale_ids'].append(record_id)
            continue

        layer, key = record['layer'], record['key']
        if status == 'conflicted':
            conflicts[layer, key].append(record_id)
        elif layer == 'hypothesis':
            view['hypotheses'][key] = record['value']
        elif layer == 'handoff':
            view['handoff'][key] = record['value']
        elif status == 'verified':
            groups[layer, key].append(record)

    for (layer, key), group in groups.items():
        values = {record['value'] for record in group}
        if len(values) > 1:
            conflicts[layer, key].extend(record['id'] for record in group)
        else:
            destination = 'contract' if layer == 'contract' else 'facts'
            view[destination][key] = group[0]['value']

    view['conflicts'] = [
        {'key': key, 'layer': layer, 'ids': sorted(ids)}
        for (layer, key), ids in sorted(conflicts.items())
    ]
    view['stale_ids'].sort()
    return view


def cold_start(records, now):
    """Extract the contract, verified context and session handoff for a restart."""
    view = reconcile(records, now)
    goal = view['contract'].get('goal')
    criteria = view['contract'].get('acceptance_criteria')
    handoff = view['handoff']
    return {
        'goal': goal,
        'criteria': criteria,
        'verified_facts': deepcopy(view['facts']),
        'hypotheses': deepcopy(view['hypotheses']),
        'next_step': handoff.get('next_step'),
        'open_items': handoff.get('open_items'),
        'blockers': handoff.get('blockers'),
        'conflicts': deepcopy(view['conflicts']),
        'ready': _nonempty(goal) and _nonempty(criteria) and not view['conflicts'],
    }


def lifecycle_triggers(signals, limits=None):
    """Return sorted codes for reached thresholds and active lifecycle events."""
    if limits is None:
        limits = _DEFAULT_LIMITS
    _check_fields(limits, _DEFAULT_LIMITS.keys(), 'limit')
    for name, limit in limits.items():
        if type(limit) is not int or limit < 1:
            raise ValueError(f'Invalid limit for {name}')

    _check_fields(signals, _COUNTERS.keys() | _EVENTS.keys(), 'signal')
    codes = []
    for name, (limit_name, code) in _COUNTERS.items():
        count = signals[name]
        if type(count) is not int or count < 0:
            raise ValueError(f'Invalid counter {name}')
        if count >= limits[limit_name]:
            codes.append(code)
    for name, code in _EVENTS.items():
        if type(signals[name]) is not bool:
            raise ValueError(f'Invalid event {name}')
        if signals[name]:
            codes.append(code)
    return sorted(codes)
