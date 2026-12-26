"""Owner acceptance checks for the Phase 1 paired pilot report."""

import pytest

from bench_pairing import paired_summary


def run(task, arm, success, seed=0):
    return dict(task_id=task, seed=seed, variant=arm, success=success)


def test_pair_by_task_and_seed_independent_of_input_order():
    plan = [('a', 0), ('a', 1), ('b', 0), ('c', 0)]
    rows = [run('a', 'V1', False, 1), run('c', 'V0', False),
            run('a', 'V0', True), run('b', 'V1', True),
            run('a', 'V1', True), run('a', 'V0', True, 1),
            run('b', 'V0', False), run('c', 'V1', False)]
    assert paired_summary(plan, rows) == dict(
        planned=4, complete=4, missing=[], both_pass=1, both_fail=1,
        v0_only=1, v1_only=1, delta=0.0, exact_p=1.0,
    )


def test_exact_two_sided_probability_and_effect():
    plan = [(str(n), 0) for n in range(6)]
    rows = [run(task, arm, arm == 'V0') for task, _ in plan for arm in ('V0', 'V1')]
    out = paired_summary(plan, rows)
    assert out['delta'] == 1.0
    assert out['exact_p'] == 0.03125


def test_missing_arm_blocks_effect_estimates_instead_of_dropping_it():
    out = paired_summary([('a', 0), ('b', 3)], [run('a', 'V0', True), run('a', 'V1', False)])
    assert out['planned'] == 2 and out['complete'] == 1
    assert out['missing'] == [('b', 3, 'V0'), ('b', 3, 'V1')]
    assert out['v0_only'] == 1
    assert out['delta'] is None and out['exact_p'] is None


@pytest.mark.parametrize('plan,rows', [
    ([], []), ([('a', 0), ('a', 0)], []), ([('a', True)], []),
    ([('a', 0)], [run('b', 'V0', True)]),
    ([('a', 0)], [run('a', 'V2', True)]),
    ([('a', 0)], [run('a', 'V0', 1)]),
    ([('a', 0)], [run('a', 'V0', True, False)]),
    ([('a', 0)], [run('a', 'V0', True), run('a', 'V0', True)]),
])
def test_bad_input_fails_closed(plan, rows):
    with pytest.raises(ValueError):
        paired_summary(plan, rows)
