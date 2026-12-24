"""Validate handover evidence without modifying inputs."""


from math import isfinite


def _nonblank(value):
    return isinstance(value, str) and bool(value.strip())


def _validate_timeline(entries, time_key, *identifiers):
    if not isinstance(entries, list):
        raise ValueError('expected a list of records')
    previous = None
    for entry in entries:
        if not isinstance(entry, dict):
            raise ValueError('invalid record')
        if not all(_nonblank(entry.get(key)) for key in identifiers):
            raise ValueError('invalid record identifier')
        stamp = entry.get(time_key)
        if (not isinstance(stamp, (int, float)) or isinstance(stamp, bool)
                or isinstance(stamp, float) and not isfinite(stamp)):
            raise ValueError('invalid timestamp')
        if previous is not None and stamp < previous:
            raise ValueError('timestamps out of order')
        previous = stamp


def _validate_handoffs(handoffs):
    _validate_timeline(handoffs, 'at', 'order', 'sha')
    if len({item['order'] for item in handoffs}) != len(handoffs):
        raise ValueError('duplicate handoff order')


def checked(handoffs, tests):
    """Match each handoff to a distinct timely PASS in test order."""
    _validate_handoffs(handoffs)
    _validate_timeline(tests, 'end', 'draftSha')
    for test in tests:
        if not isinstance(test.get('status'), str) or not test['status']:
            raise ValueError('invalid test status')

    remaining = iter(tests)
    for handoff in handoffs:
        for test in remaining:
            if test['end'] > handoff['at']:
                raise ValueError('no timely test evidence')
            if test['status'] == 'PASS' and test['draftSha'] == handoff['sha']:
                break
        else:
            raise ValueError('missing independent PASS evidence')
    return len({item['sha'] for item in handoffs})


def resumed(handoffs, history):
    """Validate ordered resumes within their original handoff windows."""
    _validate_handoffs(handoffs)
    _validate_timeline(history, 'at', 'order', 'sha')
    for handoff in handoffs:
        if 'nextAC' not in handoff:
            raise ValueError('missing nextAC')
        if handoff['nextAC'] is not None and not _nonblank(handoff['nextAC']):
            raise ValueError('invalid nextAC')

    remaining = enumerate(handoffs)
    for entry in history:
        for index, handoff in remaining:
            if handoff['order'] == entry['order']:
                break
        else:
            raise ValueError('unknown, repeated or out-of-order resume')
        if handoff['nextAC'] is None or handoff['sha'] != entry['sha']:
            raise ValueError('ineligible or mismatched handoff')
        if entry['at'] < handoff['at']:
            raise ValueError('resume before handoff')
        if index + 1 < len(handoffs) and entry['at'] > handoffs[index + 1]['at']:
            raise ValueError('resume after next handoff')
    return len(history)


def count_turns(job, receipts, sessions):
    """Count receipts bound to consecutive job tags and role sessions."""
    counts = {'supervisor': 0, 'main': 0}
    if not _nonblank(job) or not isinstance(receipts, list):
        raise ValueError('invalid job or receipts')
    if not isinstance(sessions, dict) or sessions.keys() != counts.keys():
        raise ValueError('invalid session roles')
    if (not all(_nonblank(value) for value in sessions.values())
            or sessions['supervisor'] == sessions['main']):
        raise ValueError('invalid session identifiers')

    for index, receipt in enumerate(receipts, 1):
        if not isinstance(receipt, dict) or receipt.get('tag') != f'{job}-{index}':
            raise ValueError('invalid receipt tag')
        role = receipt.get('role')
        if not isinstance(role, str) or role not in counts:
            raise ValueError('invalid receipt role')
        if receipt.get('session') != sessions[role]:
            raise ValueError('receipt session mismatch')
        counts[role] += 1
    return counts


def report(s):
    """Summarize verified evidence without exposing record contents."""
    required = {'id', 'receipts', 'sessions', 'calls', 'testHistory',
                'decisions', 'run85'}
    if not isinstance(s, dict) or not required.issubset(s):
        raise ValueError('invalid or incomplete state')
    run85 = s['run85']
    if not isinstance(run85, dict) or 'handoffs' not in run85:
        raise ValueError('invalid or incomplete run85')
    if not isinstance(s['decisions'], list):
        raise ValueError('invalid decisions')
    calls = s['calls']
    if not isinstance(calls, int) or isinstance(calls, bool) or calls < 0:
        raise ValueError('invalid calls')

    roles = count_turns(s['id'], s['receipts'], s['sessions'])
    if calls != len(s['receipts']):
        raise ValueError('calls do not match receipts')
    snapshots = checked(run85['handoffs'], s['testHistory'])
    resumes = resumed(run85['handoffs'], run85.get('resumeHistory', []))
    return {
        'roles': roles,
        'snapshots': snapshots,
        'resumes': resumes,
        'decisions': len(s['decisions']),
    }
