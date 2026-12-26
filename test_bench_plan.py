"""Owner acceptance tests for freezing a Phase 1 V0/V1 pilot."""

import copy
import json

import pytest

from bench_plan import freeze_plan, verify_plan
from bench_schema import manifest_digest


def manifest(task):
    return dict(id=task, version=1, family='pilot', category=['bug'],
                initial_state={'repo': task, 'sha': 'a' * 40}, goal='repair',
                mandatory_acs=[{'id': 'AC01', 'text': 'works', 'oracle': 'private-check'}],
                budget={'max_calls': 15, 'minutes': 20, 'cost_cap_usd': 1},
                allowed_side_effects=[], forbidden=[], fault_schedule=[], expected_outcome='pass',
                scoring={'mode': 'deterministic', 'checks': ['private-check']}, tags=[])


def test_frozen_plan_round_trips_and_does_not_expose_private_check_names():
    manifests = [manifest('b'), manifest('a')]
    before = copy.deepcopy(manifests)
    plan = freeze_plan(manifests, [2, 1], 'codex-test', 'b' * 40)
    assert manifests == before
    assert set(plan) == {'model', 'osas_commit', 'runs', 'digest'}
    assert len(plan['digest']) == 64
    assert plan['model'] == 'codex-test' and plan['osas_commit'] == 'b' * 40
    pairs = [('a', 1), ('a', 2), ('b', 1), ('b', 2)]
    observed = [(row['task_id'], row['seed'], row['variant']) for row in plan['runs']]
    assert observed == [(task, seed, variant) for i, (task, seed) in enumerate(pairs)
                        for variant in (('V0','V1') if i % 2 == 0 else ('V1','V0'))]
    for row in plan['runs']:
        assert row['manifest_sha'] == manifest_digest(manifest(row['task_id']))
        assert row['budget'] == manifest(row['task_id'])['budget']
    assert 'private-check' not in json.dumps(plan)
    assert plan == freeze_plan(manifests[::-1], [1, 2], 'codex-test', 'b' * 40)
    assert verify_plan(json.loads(json.dumps(plan)), manifests) is True


def test_verify_rejects_manifest_drift_and_plan_drift():
    manifests = [manifest('a')]
    plan = freeze_plan(manifests, [0], 'codex-test', 'b' * 40)
    modified = copy.deepcopy(plan)
    modified['runs'][0]['budget']['max_calls'] += 1
    with pytest.raises(ValueError):
        verify_plan(modified, manifests)
    manifests[0]['goal'] = 'change after preregistration'
    with pytest.raises(ValueError):
        verify_plan(plan, manifests)


@pytest.mark.parametrize('m,seeds,model,commit', [
    ([], [0], 'm', 'b'*40), ([manifest('a')]*2, [0], 'm', 'b'*40),
    ([manifest('a')], [], 'm', 'b'*40), ([manifest('a')], [0, 0], 'm', 'b'*40),
    ([manifest('a')], [False], 'm', 'b'*40), ([manifest('a')], [-1], 'm', 'b'*40),
    ([manifest('a')], [0], ' ', 'b'*40), ([manifest('a')], [0], 'm', 'bad'),
])
def test_invalid_inputs_rejected(m, seeds, model, commit):
    with pytest.raises(ValueError):
        freeze_plan(m, seeds, model, commit)
