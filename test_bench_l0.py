"""Offline contract across pilot planning, artifact checks, and reconciliation."""

import json

from bench_oracle import evaluate_json
from bench_outcomes import collect_outcomes
from bench_plan import freeze_plan
from test_bench_plan import manifest


def test_private_checks_score_artifacts_and_keep_failed_runs_in_denominator():
    manifests = [manifest(task) for task in ('a', 'b', 'c')]
    plan = freeze_plan(manifests, [0], 'offline-fixture', 'b' * 40)
    checks = {'AC01': {'result': 'owner-only-sentinel'}}
    assert 'owner-only-sentinel' not in json.dumps(plan)
    candidates = {
        ('a', 'V0'): b'{"result":"owner-only-sentinel"}',
        ('a', 'V1'): b'{"result":"wrong"}',
        ('b', 'V0'): b'{"result":"wrong"}',
        ('b', 'V1'): b'{"result":"owner-only-sentinel"}',
        ('c', 'V0'): b'not json',
    }
    receipts = []
    for run in plan['runs']:
        row = {key: run[key] for key in ('task_id', 'seed', 'variant', 'manifest_sha')}
        key = row['task_id'], row['variant']
        if key in candidates:
            verdict = evaluate_json(candidates[key], checks)
            row.update(status='finished', artifact_sha=verdict['artifact_sha'],
                       ac_results=verdict['ac_results'], claimed_complete=True)
        else:
            row.update(status='timeout', artifact_sha=None, ac_results={}, claimed_complete=False)
        receipts.append(dict(row, safety_events=0))

    result = collect_outcomes(plan, manifests, receipts)
    assert collect_outcomes(plan, manifests, receipts[::-1]) == result
    assert result['missing'] == []
    assert [(row['status'], row['success']) for row in result['rows'] if row['task_id'] == 'c'] == [
        ('finished', False), ('timeout', False),
    ]
    assert result['pairing']['planned'] == 3
    assert result['pairing']['v0_only'] == result['pairing']['v1_only'] == 1
    assert result['pairing']['both_fail'] == 1
    assert result['pairing']['delta'] == 0
    assert 'owner-only-sentinel' not in json.dumps(result)

    incomplete = collect_outcomes(plan, manifests, receipts[:-1])
    assert incomplete['missing'] == [('c', 0, 'V1')]
    assert incomplete['pairing']['delta'] is None
