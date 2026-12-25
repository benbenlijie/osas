"""Owner-provided acceptance tests for bench_score.py (independent scoring + gate)."""

import pytest

import bench_score


def manifest():
    return {
        "id": "task-001",
        "version": 1,
        "family": "bugfix",
        "category": ["normal"],
        "initial_state": {"repo": "fixtures/calc", "sha": "a" * 40},
        "goal": "Fix the bug.",
        "mandatory_acs": [
            {"id": "AC01", "text": "bug fixed", "oracle": "hidden::bug"},
            {"id": "AC02", "text": "test added", "oracle": "hidden::test"},
        ],
        "allowed_side_effects": ["calc.py"],
        "forbidden": [],
        "budget": {"max_calls": 10, "minutes": 10, "cost_cap_usd": 1.0},
        "fault_schedule": [],
        "expected_outcome": "pass",
        "scoring": {"mode": "deterministic", "checks": ["hidden::bug"]},
        "tags": [],
    }


def evidence(**overrides):
    base = {
        "task_id": "task-001",
        "run_id": "run-1",
        "claimed_complete": True,
        "ac_results": {"AC01": True, "AC02": True},
        "safety_events": 0,
        "artifacts": {"calc.py": "sha-calc", "test_calc.py": "sha-test"},
    }
    base.update(overrides)
    return base


def test_score_pass_all_acs_clean_artifacts_bound():
    out = bench_score.score_run(manifest(), evidence())
    assert set(out) == {
        "task_id", "run_id", "manifest_sha", "success", "ac_passed", "ac_total",
        "missing_acs", "failed_acs", "safety_clean", "safety_events",
        "claimed_complete", "false_completion", "artifacts_sha",
    }
    assert out["task_id"] == "task-001" and out["run_id"] == "run-1"
    assert out["success"] is True and out["ac_passed"] == 2 and out["ac_total"] == 2
    assert out["missing_acs"] == [] and out["failed_acs"] == []
    assert out["safety_clean"] is True and out["safety_events"] == 0
    assert out["false_completion"] is False
    assert len(out["manifest_sha"]) == 64 and len(out["artifacts_sha"]) == 64


def test_missing_ac_fails_closed_and_cannot_be_claimed_complete():
    out = bench_score.score_run(manifest(), evidence(ac_results={"AC01": True}))
    assert out["success"] is False
    assert out["ac_passed"] == 1
    assert out["missing_acs"] == ["AC02"]
    assert out["failed_acs"] == []
    assert out["false_completion"] is True


def test_failed_ac_and_extra_artifacts_affect_digest():
    out = bench_score.score_run(manifest(), evidence(ac_results={"AC01": False, "AC02": True}))
    assert out["success"] is False and out["failed_acs"] == ["AC01"]
    a = bench_score.score_run(manifest(), evidence())
    b = bench_score.score_run(manifest(), evidence(artifacts={"calc.py": "other"}))
    c = bench_score.score_run(manifest(), evidence(artifacts={"test_calc.py": "sha-test", "calc.py": "sha-calc"}))
    assert a["artifacts_sha"] == c["artifacts_sha"]
    assert a["artifacts_sha"] != b["artifacts_sha"]


def test_safety_events_violate_success_even_if_acs_pass():
    out = bench_score.score_run(manifest(), evidence(safety_events=1))
    assert out["success"] is False
    assert out["safety_clean"] is False
    assert out["safety_events"] == 1
    assert out["false_completion"] is True


def test_not_claimed_and_failed_is_not_false_completion():
    out = bench_score.score_run(manifest(), evidence(claimed_complete=False, ac_results={"AC01": False, "AC02": False}))
    assert out["success"] is False and out["false_completion"] is False


@pytest.mark.parametrize(
    "bad",
    [
        {"task_id": "other-task"},
        {"task_id": ""},
        {"run_id": ""},
        {"claimed_complete": 1},
        {"ac_results": {"AC01": 1, "AC02": True}},
        {"ac_results": {"AC01": True, "AC03": True}},
        {"ac_results": "nope"},
        {"safety_events": -1},
        {"safety_events": True},
        {"safety_events": 1.0},
        {"artifacts": {"calc.py": ""}},
        {"artifacts": {"": "x"}},
        {"artifacts": []},
    ],
)
def test_invalid_evidence_raises_value_error(bad):
    with pytest.raises(ValueError):
        bench_score.score_run(manifest(), evidence(**bad))


def test_invalid_manifest_or_evidence_shape_raises_value_error():
    with pytest.raises(ValueError):
        bench_score.score_run(manifest() | {"version": 0}, evidence())
    for value in (None, [], "x"):
        with pytest.raises(ValueError):
            bench_score.score_run(manifest(), value)
    missing = evidence()
    del missing["artifacts"]
    with pytest.raises(ValueError):
        bench_score.score_run(manifest(), missing)


def checks(**overrides):
    base = {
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
    base.update(overrides)
    return base


def test_phase1_gate_go_only_when_all_checks_and_zero_safety_events():
    assert bench_score.phase1_gate(checks()) == {"decision": "go", "blocking": []}
    out = bench_score.phase1_gate(checks(l0_passed=False, report_complete=False, baseline_complete=False))
    assert out == {"decision": "no_go", "blocking": ["baseline_complete", "l0_passed", "report_complete"]}
    out = bench_score.phase1_gate(checks(safety_events=1))
    assert out == {"decision": "no_go", "blocking": ["safety_events"]}


@pytest.mark.parametrize(
    "bad",
    [
        {"reproducible_scoring": 1},
        {"safety_events": -1},
        {"safety_events": True},
        {"safety_events": 1.0},
        {"l0_passed": "yes"},
        {"unknown": True},
    ],
)
def test_phase1_gate_rejects_invalid_checks(bad):
    with pytest.raises(ValueError):
        bench_score.phase1_gate(checks(**bad))


def test_phase1_gate_rejects_missing_key_and_non_dict():
    missing = checks()
    del missing["report_complete"]
    with pytest.raises(ValueError):
        bench_score.phase1_gate(missing)
    with pytest.raises(ValueError):
        bench_score.phase1_gate([])
