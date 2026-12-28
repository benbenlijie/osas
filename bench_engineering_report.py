"""Offline replay and break-even analysis for the engineering pilot."""

import hashlib
import json
import math
from pathlib import Path
import sys

from bench_engineering import CASES, check, valid
from bench_pairing import paired_summary


def summarize(rows):
    expected = [(name, 0) for name in CASES]
    pairs = paired_summary(expected, [dict(task_id=r['task'], variant=r['arm'],
                                           success=r['success'], seed=0) for r in rows])
    if pairs['missing']:
        raise ValueError('Missing observations')
    for r in rows:
        if (type(r['seconds']) not in (float, int) or not math.isfinite(r['seconds'])
                or r['seconds'] < 0 or type(r['calls']) is not int or r['calls'] < 0):
            raise ValueError('Invalid resource usage')
    totals = {}
    for arm in ('V0', 'V1'):
        subset = [r for r in rows if r['arm'] == arm]
        totals[arm] = {k: sum(r[k] for r in subset) for k in ('seconds', 'calls', 'success')}
    delta = {k: totals['V0'][k] - totals['V1'][k] for k in totals['V0']}
    return dict(totals=totals, pairs=pairs, delta=delta,
                extra_minutes_per_extra_success=(delta['seconds'] / 60 / delta['success']
                                                 if delta['success'] > 0 else None))


def replay(root):
    plan = json.loads((root / 'plan.json').read_text())
    if hashlib.sha256(json.dumps(CASES, sort_keys=True).encode()).hexdigest() != plan['fixtures']:
        raise ValueError('Fixture drift')
    rows = []
    for task, arm in plan['order']:
        if task not in CASES or arm not in ('V0', 'V1'):
            raise ValueError('Unknown run')
        folder = root / f'{task}-{arm}'
        row = json.loads((folder / 'stats.json').read_text())
        if (task, arm) != (row['task'], row['arm']):
            raise ValueError('Wrong receipt')
        candidate = folder / 'candidate.json'
        if candidate.exists():
            data = candidate.read_bytes()
            files = json.loads(data)
            if hashlib.sha256(data).hexdigest() != row['sha256'] or not valid(CASES[task], files):
                raise ValueError('Candidate drift')
            for test in ('public', 'hidden'):
                if check(files, CASES[task][test]) != row[test]:
                    raise ValueError('Non-reproducible test')
            passed = (row['public'] == row['hidden'] == 'PASS' and row['calls'] <= plan['calls']
                      and row['seconds'] <= plan['seconds'])
            if row['success'] != passed:
                raise ValueError('Outcome mismatch')
        elif row['success'] or 'sha256' in row:
            raise ValueError('Missing artifact')
        rows.append(row)
    return summarize(rows)


if __name__ == '__main__':
    print(json.dumps(replay(Path(sys.argv[1])), indent=2))
