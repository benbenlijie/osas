"""Owner acceptance for reconciling pilot execution and hidden-test receipts."""

import copy

import pytest

from bench_outcomes import collect_outcomes
from bench_plan import freeze_plan
from test_bench_plan import manifest


def fixture():
    manifests = [manifest('task')]
    plan = freeze_plan(manifests, [0], 'model', 'b' * 40)
    return plan, manifests


def receipt(plan, run, **extra):
    row = plan['runs'][run]
    result = {key: row[key] for key in ('task_id', 'seed', 'variant', 'manifest_sha')}
    result.update(status='finished', artifact_sha='c' * 64, claimed_complete=True,
                  safety_events=0, ac_results={'AC01': True})
    return dict(result, **extra)


def test_reconciles_in_plan_order_without_modifying_input():
    plan, manifests = fixture()
    rows = [receipt(plan, 1, ac_results={'AC01': False}), receipt(plan, 0)]
    saved = copy.deepcopy(rows)
    out = collect_outcomes(plan, manifests, rows)
    assert rows == saved and out['missing'] == []
    assert [r['variant'] for r in out['rows']] == ['V0', 'V1']
    assert [r['success'] for r in out['rows']] == [True, False]
    assert [r['false_completion'] for r in out['rows']] == [False, True]
    assert out['pairing']['delta'] == 1


@pytest.mark.parametrize('status', ['timeout', 'crash', 'budget'])
def test_terminal_failure_counts_but_missing_run_blocks_effect(status):
    plan, manifests = fixture()
    out = collect_outcomes(plan, manifests, [receipt(plan, 0, status=status,
                           artifact_sha=None, ac_results={}, claimed_complete=False)])
    assert out['missing'] == [('task', 0, 'V1')]
    assert len(out['rows']) == 1 and not out['rows'][0]['success']
    assert out['rows'][0]['status'] == status
    assert out['pairing']['delta'] is None


def test_safety_event_blocks_success():
    plan, manifests = fixture()
    out = collect_outcomes(plan, manifests, [receipt(plan, 0, safety_events=1)])
    assert not out['rows'][0]['success'] and out['rows'][0]['false_completion']


@pytest.mark.parametrize('extra', [dict(manifest_sha='f'*64), dict(variant='V2'),
    dict(status='timeout'), dict(status='running'), dict(artifact_sha=None),
    dict(artifact_sha='bad'), dict(ac_results={'unknown': True}), dict(safety_events=True),
    dict(seed=False), dict(claimed_complete=1)])
def test_rejects_invalid_and_unbound_receipts(extra):
    plan, manifests = fixture()
    with pytest.raises(ValueError):
        collect_outcomes(plan, manifests, [receipt(plan, 0, **extra)])


def test_duplicate_receipt_rejected():
    plan, manifests = fixture()
    row = receipt(plan, 0)
    with pytest.raises(ValueError):
        collect_outcomes(plan, manifests, [row, row])
