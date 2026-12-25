"""Pure scheduling, worker admission, and merge decisions."""

from math import isfinite


def _record(value, keys):
    if not isinstance(value, dict) or value.keys() != keys:
        raise ValueError('Invalid record fields')


def _string(value):
    if not isinstance(value, str) or not value:
        raise ValueError('Expected a nonempty string')
    return value


def _unique(value, seen):
    _string(value)
    if value in seen:
        raise ValueError('Duplicate identifier or path')
    seen.add(value)


def _strings(values, *, allow_empty=True):
    if not isinstance(values, list) or (not allow_empty and not values):
        raise ValueError('Invalid string list')
    result = set()
    for value in values:
        _unique(value, result)
    return result


def _time(value, *, positive=False):
    if isinstance(value, bool) or not isinstance(value, (int, float)):
        raise ValueError('Expected a number')
    if isinstance(value, float) and not isfinite(value):
        raise ValueError('Expected a finite number')
    if value < 0 or (positive and value == 0):
        raise ValueError('Time value out of range')


def parallel_groups(tasks):
    """Group ready tasks greedily in input order with disjoint writes."""
    if not isinstance(tasks, list):
        raise ValueError('Expected a task list')

    ids = set()
    pending = {}
    for task in tasks:
        _record(task, {'id', 'write_set', 'depends_on'})
        task_id = task['id']
        _unique(task_id, ids)
        writes = _strings(task['write_set'])
        dependencies = _strings(task['depends_on'])
        pending[task_id] = (writes, dependencies)

    for task_id, (_, dependencies) in pending.items():
        if task_id in dependencies or not dependencies <= ids:
            raise ValueError('Invalid task dependency')

    groups = []
    completed = set()
    while pending:
        group = []
        reserved = set()
        for task_id, (writes, dependencies) in pending.items():
            if dependencies <= completed and writes.isdisjoint(reserved):
                group.append(task_id)
                reserved.update(writes)
        if not group:
            raise ValueError('Cyclic task dependencies')
        groups.append(group)
        completed.update(group)
        for task_id in group:
            del pending[task_id]
    return groups


def _worker(record, time_field):
    _record(record, {'id', 'task_id', 'write_set', time_field})
    _string(record['id'])
    _string(record['task_id'])
    _time(record[time_field], positive=time_field == 'ttl')
    return _strings(record['write_set'], allow_empty=False)


def _admission(reason=None, conflicts=(), shared=()):
    return {
        'allowed': reason is None,
        'reason': reason,
        'with': sorted(conflicts),
        'shared': sorted(shared),
    }


def admit_worker(active_workers, candidate, capacity, now):
    """Check a candidate against validated, unexpired worker leases."""
    if not isinstance(active_workers, list):
        raise ValueError('Expected a worker list')
    if isinstance(capacity, bool) or not isinstance(capacity, int) or capacity < 1:
        raise ValueError('Expected a positive integer capacity')
    _time(now)
    requested = _worker(candidate, 'ttl')

    worker_ids = set()
    task_ids = set()
    live = {}
    for worker in active_workers:
        writes = _worker(worker, 'expires_at')
        _unique(worker['id'], worker_ids)
        _unique(worker['task_id'], task_ids)
        if worker['expires_at'] > now:
            live[worker['id']] = writes

    if candidate['id'] in live:
        return _admission('duplicate_worker')
    if len(live) >= capacity:
        return _admission('capacity')

    conflicts = []
    shared = set()
    for worker_id, writes in live.items():
        overlap = requested & writes
        if overlap:
            conflicts.append(worker_id)
            shared.update(overlap)
    if conflicts:
        return _admission('write_conflict', conflicts, shared)
    return _admission()


def merge_gate(deliveries, approvals):
    """Require verified deliveries and explicit approval for every task."""
    if not isinstance(deliveries, list) or not deliveries:
        raise ValueError('Expected a nonempty delivery list')
    if not isinstance(approvals, dict):
        raise ValueError('Expected an approval dictionary')

    task_ids = set()
    workers = set()
    unverified = False
    for delivery in deliveries:
        _record(delivery, {'task_id', 'worker', 'verified'})
        _unique(delivery['task_id'], task_ids)
        _unique(delivery['worker'], workers)
        if not isinstance(delivery['verified'], bool):
            raise ValueError('Expected a boolean verification result')
        if not delivery['verified']:
            unverified = True

    for task_id, approved in approvals.items():
        if task_id not in task_ids or not isinstance(approved, bool):
            raise ValueError('Invalid approval')

    reasons = []
    decision = 'accept'
    if any(approvals.get(task_id) is not True for task_id in task_ids):
        reasons.append('owner_approval_required')
        decision = 'escalate'
    if unverified:
        reasons.append('unverified_delivery')
        decision = 'reject'
    return {'decision': decision, 'reasons': sorted(reasons)}
