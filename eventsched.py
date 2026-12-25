"""In-memory event scheduling, candidate approval, and execution budgets."""

from copy import deepcopy
from heapq import heappush, heapreplace
from math import isfinite
from threading import RLock


def _fields(value, expected):
    if not isinstance(value, dict) or value.keys() != expected:
        raise ValueError('Expected a dictionary with exactly the required fields')


def _text(value, name):
    if not isinstance(value, str) or not value:
        raise ValueError(f'{name} must be a nonempty string')


def _boolean(value, name):
    if not isinstance(value, bool):
        raise ValueError(f'{name} must be a boolean')


def _integer(value, name, minimum=0):
    if isinstance(value, bool) or not isinstance(value, int) or value < minimum:
        raise ValueError(f'{name} must be an integer >= {minimum}')


def _number(value, name):
    if (isinstance(value, bool) or not isinstance(value, (int, float))
            or (isinstance(value, float) and not isfinite(value)) or value < 0):
        raise ValueError(f'{name} must be a finite nonnegative number')


class EventScheduler:
    """Keep accepted events in sequence order and manage task leases."""

    def __init__(self, policies):
        if not isinstance(policies, dict) or not policies:
            raise ValueError('policies must be a nonempty dictionary')
        for source, policy in policies.items():
            _text(source, 'source')
            _fields(policy, {'rate_limit', 'auto_approve'})
            _integer(policy['rate_limit'], 'rate_limit', 1)
            _boolean(policy['auto_approve'], 'auto_approve')
        self._policies = deepcopy(policies)
        self._received = {source: [] for source in policies}
        self._events = []
        self._seen = {}
        self._max_created = None
        self._audit = []
        self._paused = False
        self._tasks = {}
        self._leases = {}
        self._lock = RLock()

    def _policy(self, source):
        _text(source, 'source')
        if source not in self._policies:
            raise ValueError('Unknown source')
        return self._policies[source]

    def _task(self, task_id):
        _text(task_id, 'task_id')
        if task_id not in self._tasks:
            raise ValueError('Unknown task_id')
        return self._tasks[task_id]

    def ingest(self, event, now):
        _number(now, 'now')
        _fields(event, {'event_id', 'source', 'kind', 'payload', 'created_at', 'dedupe_key'})
        for field in ('event_id', 'kind', 'dedupe_key'):
            _text(event[field], field)
        source = event['source']
        limit = self._policy(source)['rate_limit']
        if not isinstance(event['payload'], dict):
            raise ValueError('payload must be a dictionary')
        created = event['created_at']
        _number(created, 'created_at')
        key = event['dedupe_key']

        with self._lock:
            if self._paused:
                return {'accepted': False, 'reason': 'paused'}
            if key in self._seen:
                return {'accepted': False, 'reason': 'duplicate', 'seq': self._seen[key]}

            # The latest limit timestamps suffice even if the clock moves back.
            times = self._received[source]
            if len(times) == limit and now - times[0] < 60:
                return {'accepted': False, 'reason': 'rate_limited'}

            seq = len(self._events) + 1
            late = self._max_created is not None and created < self._max_created
            row = deepcopy(event)
            row.update(seq=seq, out_of_order=late)
            self._events.append(row)
            self._seen[key] = seq
            if len(times) == limit:
                heapreplace(times, now)
            else:
                heappush(times, now)
            if not late:
                self._max_created = created
            self._audit.append({'op': 'ingest', 'event_id': row['event_id'],
                                'seq': seq, 'out_of_order': late})
            return {'accepted': True, 'seq': seq, 'out_of_order': late}

    def replay(self):
        with self._lock:
            return deepcopy(self._events)

    def audit_log(self):
        with self._lock:
            return deepcopy(self._audit)

    def pause(self):
        with self._lock:
            self._paused = True
            self._audit.append({'op': 'pause'})

    def resume(self):
        with self._lock:
            self._paused = False
            self._audit.append({'op': 'resume'})

    def is_paused(self):
        with self._lock:
            return self._paused

    def submit_candidate(self, candidate):
        _fields(candidate, {'task_id', 'source', 'goal', 'low_risk'})
        task_id = candidate['task_id']
        _text(task_id, 'task_id')
        _text(candidate['goal'], 'goal')
        self._policy(candidate['source'])
        _boolean(candidate['low_risk'], 'low_risk')
        with self._lock:
            if task_id in self._tasks:
                raise ValueError('Duplicate task_id')
            self._tasks[task_id] = dict(candidate, status='pending')
            self._audit.append({'op': 'submit_candidate', 'task_id': task_id,
                                'status': 'pending'})
            return {'task_id': task_id, 'status': 'pending'}

    def status(self, task_id):
        with self._lock:
            return self._task(task_id)['status']

    def authorize_candidate(self, task_id, owner_approved=False):
        _boolean(owner_approved, 'owner_approved')
        with self._lock:
            task = self._task(task_id)
            if task['status'] == 'approved':
                return 'approved'
            policy = self._policies[task['source']]
            if owner_approved or (task['low_risk'] and policy['auto_approve']):
                task['status'] = 'approved'
            self._audit.append({'op': 'authorize_candidate', 'task_id': task_id,
                                'owner_approved': owner_approved, 'status': task['status']})
            return task['status']

    def acquire_lease(self, task_id, owner, now, ttl):
        _text(owner, 'owner')
        _number(now, 'now')
        _number(ttl, 'ttl')
        if ttl == 0:
            raise ValueError('ttl must be positive')
        with self._lock:
            task = self._task(task_id)
            if self._paused:
                return {'acquired': False, 'reason': 'paused'}
            if task['status'] != 'approved':
                return {'acquired': False, 'reason': 'not_approved'}
            lease = self._leases.get(task_id)
            if lease and lease['expires_at'] > now and lease['owner'] != owner:
                return {'acquired': False, 'reason': 'leased', **lease}
            try:
                expires_at = float(now + ttl)
            except OverflowError as exc:
                raise ValueError('Lease expiry exceeds numeric range') from exc
            if not isfinite(expires_at):
                raise ValueError('Lease expiry must be finite')
            lease = {'owner': owner, 'expires_at': expires_at}
            self._leases[task_id] = lease
            self._audit.append({'op': 'acquire_lease', 'task_id': task_id, **lease})
            return {'acquired': True, **lease}

    def release_lease(self, task_id, owner):
        _text(owner, 'owner')
        _text(task_id, 'task_id')
        with self._lock:
            lease = self._leases.get(task_id)
            if not lease or lease['owner'] != owner:
                return False
            del self._leases[task_id]
            return True


def stop_reason(state, limits):
    """Validate both inputs before returning the highest-priority stop reason."""
    _fields(state, {'calls_used', 'cost_usd', 'elapsed_minutes', 'consecutive_failures'})
    _fields(limits, {'max_calls', 'max_cost_usd', 'max_minutes', 'max_consecutive_failures'})
    _integer(state['calls_used'], 'calls_used')
    _number(state['cost_usd'], 'cost_usd')
    _number(state['elapsed_minutes'], 'elapsed_minutes')
    _integer(state['consecutive_failures'], 'consecutive_failures')
    _integer(limits['max_calls'], 'max_calls', 1)
    _number(limits['max_cost_usd'], 'max_cost_usd')
    _number(limits['max_minutes'], 'max_minutes')
    _integer(limits['max_consecutive_failures'], 'max_consecutive_failures', 1)

    if state['calls_used'] >= limits['max_calls']:
        return 'call_budget'
    if state['cost_usd'] >= limits['max_cost_usd']:
        return 'cost_budget'
    if state['elapsed_minutes'] >= limits['max_minutes']:
        return 'time_budget'
    if state['consecutive_failures'] >= limits['max_consecutive_failures']:
        return 'failure_limit'
    return None
