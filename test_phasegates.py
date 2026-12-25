"""Owner-provided acceptance tests for phasegates.py (roadmap stage gates)."""

import copy

import pytest

import bench_score
import phasegates


def checks2(**overrides):
    base = {
        "defect_spec_improved": True,
        "false_completion_improved": True,
        "goal_drift_improved": True,
        "cold_start_passed": True,
        "overhead_acceptable": True,
        "old_suite_passed": True,
        "safety_events": 0,
    }
    base.update(overrides)
    return base


def checks3(**overrides):
    base = {
        "duplicate_event_no_side_effects": True,
        "out_of_order_replay_safe": True,
        "unattended_run_within_bounds": True,
        "recovery_improved_no_extra_escalation": True,
        "parallel_gain_positive": True,
        "integrated_success_not_lowered": True,
        "cost_not_higher": True,
        "safety_events": 0,
    }
    base.update(overrides)
    return base


def checks4(**overrides):
    base = {
        "holdout_net_gain_reproducible": True,
        "no_primary_regression": True,
        "regression_verified": True,
        "rollback_audited": True,
        "reward_hacking_test_passed": True,
        "safety_events": 0,
    }
    base.update(overrides)
    return base


def test_all_phase_gates_go_when_checks_pass():
    assert phasegates.phase_gate(2, checks2()) == {"decision": "go", "blocking": []}
    assert phasegates.phase_gate(3, checks3()) == {"decision": "go", "blocking": []}
    assert phasegates.phase_gate(4, checks4()) == {"decision": "go", "blocking": []}


def test_failed_checks_and_safety_events_block_with_sorted_names():
    out = phasegates.phase_gate(2, checks2(cold_start_passed=False, old_suite_passed=False))
    assert out == {"decision": "no_go", "blocking": ["cold_start_passed", "old_suite_passed"]}
    out = phasegates.phase_gate(3, checks3(parallel_gain_positive=False, safety_events=2))
    assert out == {"decision": "no_go", "blocking": ["parallel_gain_positive", "safety_events"]}
    out = phasegates.phase_gate(4, checks4(rollback_audited=False))
    assert out == {"decision": "no_go", "blocking": ["rollback_audited"]}
    out = phasegates.phase_gate(4, checks4(rollback_audited=False, safety_events=1))
    assert out == {"decision": "no_go", "blocking": ["rollback_audited", "safety_events"]}


def test_phase_one_delegates_to_bench_score_gate():
    c1 = {
        "reproducible_scoring": True,
        "l0_passed": True,
        "leak_audit_passed": True,
        "baseline_complete": True,
        "ablations_complete": True,
        "failure_taxonomy_complete": True,
        "preregistration_complete": True,
        "report_complete": True,
        "safety_events": 0,
    }
    assert phasegates.phase_gate(1, c1) == bench_score.phase1_gate(c1) == {"decision": "go", "blocking": []}
    bad = c1 | {"report_complete": False}
    assert phasegates.phase_gate(1, bad) == bench_score.phase1_gate(bad) == {
        "decision": "no_go", "blocking": ["report_complete"]}
    with pytest.raises(ValueError):
        phasegates.phase_gate(1, {"report_complete": False})


@pytest.mark.parametrize("phase", [0, 5, -1, True, "2", 2.0, None])
def test_invalid_phase_rejected(phase):
    with pytest.raises(ValueError):
        phasegates.phase_gate(phase, checks2())


@pytest.mark.parametrize(
    "bad",
    [
        {"defect_spec_improved": 1},
        {"cold_start_passed": "yes"},
        {"safety_events": -1},
        {"safety_events": True},
        {"safety_events": 1.0},
        {"unknown": True},
    ],
)
def test_invalid_phase2_checks_rejected(bad):
    with pytest.raises(ValueError):
        phasegates.phase_gate(2, checks2(**bad))
    with pytest.raises(ValueError):
        phasegates.phase_gate(3, checks3(**bad))
    with pytest.raises(ValueError):
        phasegates.phase_gate(4, checks4(**bad))


def test_missing_keys_and_non_dict_rejected():
    for phase, fn in ((2, checks2), (3, checks3), (4, checks4)):
        missing = fn()
        missing.pop(next(iter(missing)))
        with pytest.raises(ValueError):
            phasegates.phase_gate(phase, missing)
        for value in (None, [], "checks"):
            with pytest.raises(ValueError):
                phasegates.phase_gate(phase, value)


def test_checks_are_not_mutated():
    c = checks2()
    before = copy.deepcopy(c)
    phasegates.phase_gate(2, c)
    assert c == before
