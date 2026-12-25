"""Owner-provided acceptance tests for retrospect.py (P2-6 retrospective & evolution)."""

import copy

import pytest

import retrospect


def postmortem(**overrides):
    base = {
        "incident_id": "inc-1",
        "run_id": "run-1",
        "category": "verification_miss",
        "timeline": [{"at": 1.0, "event": "agent claimed completion"}, {"at": 2.0, "event": "hidden oracle failed"}],
        "evidence_refs": ["turn-02.json", "receipt-abc"],
        "root_cause": "verifier checked visible test only",
        "contributing_factors": ["missing hidden oracle"],
        "proposed_changes": ["chg-1"],
    }
    base.update(overrides)
    return base


def proposal(**overrides):
    base = {
        "id": "chg-1",
        "asset_type": "review_checklist",
        "asset_id": "verify-checklist",
        "version": 2,
        "content": "add red-team check for partial implementation",
        "expected_effect": "reduce false completion",
        "risks": ["may add review time"],
        "rollback_version": 1,
        "baseline_ref": "phase1-v0.1",
    }
    base.update(overrides)
    return base


def evidence(**overrides):
    base = {
        "baseline_net_gain": 0.05,
        "holdout_net_gain": 0.04,
        "primary_regressions": [],
        "statistically_significant": True,
        "safety_events": 0,
        "rollback_available": True,
        "audit_id": "audit-1",
        "canary_passed": True,
    }
    base.update(overrides)
    return base


def test_postmortem_validation_and_deep_copy():
    original = postmortem()
    out = retrospect.validate_postmortem(original)
    assert out == original and out is not original
    out["timeline"][0]["event"] = "changed"
    assert original["timeline"][0]["event"] == "agent claimed completion"
    assert set(retrospect.FAILURE_CATEGORIES) >= {"spec_defect", "goal_drift", "execution_error", "verification_miss", "safety_incident"}


@pytest.mark.parametrize(
    "bad",
    [
        {"incident_id": ""},
        {"run_id": ""},
        {"category": "unknown"},
        {"timeline": []},
        {"timeline": [{"at": 2.0, "event": "b"}, {"at": 1.0, "event": "a"}]},
        {"timeline": [{"at": True, "event": "a"}]},
        {"timeline": [{"at": 1.0, "event": ""}]},
        {"timeline": [{"at": 1.0}]},
        {"evidence_refs": []},
        {"evidence_refs": [""]},
        {"evidence_refs": "turn-02.json"},
        {"evidence_refs": ["a", "a"]},
        {"root_cause": ""},
        {"contributing_factors": [""]},
        {"contributing_factors": "x"},
        {"proposed_changes": [""]},
        {"extra": 1},
    ],
)
def test_invalid_postmortem_rejected(bad):
    with pytest.raises(ValueError):
        retrospect.validate_postmortem(postmortem(**bad))


def test_invalid_postmortem_shapes_rejected():
    for value in (None, [], "x"):
        with pytest.raises(ValueError):
            retrospect.validate_postmortem(value)
    missing = postmortem()
    del missing["root_cause"]
    with pytest.raises(ValueError):
        retrospect.validate_postmortem(missing)


def test_proposal_validation_and_protected_assets():
    original = proposal()
    out = retrospect.validate_proposal(original)
    assert out == original and out is not original
    for protected in retrospect.PROTECTED_ASSET_TYPES:
        with pytest.raises(ValueError):
            retrospect.validate_proposal(proposal(asset_type=protected))
    assert "permission_model" in retrospect.PROTECTED_ASSET_TYPES and "scorer" in retrospect.PROTECTED_ASSET_TYPES
    for asset_id in ("permission_model-v2", "approval-boundary", "security-policy", "verification_oracle.py", "benchmark-scorer"):
        with pytest.raises(ValueError):
            retrospect.validate_proposal(proposal(asset_id=asset_id))


@pytest.mark.parametrize(
    "bad",
    [
        {"id": ""},
        {"asset_type": "unknown_type"},
        {"asset_id": ""},
        {"version": 0},
        {"version": True},
        {"content": ""},
        {"expected_effect": ""},
        {"risks": [""]},
        {"risks": "x"},
        {"rollback_version": 2},
        {"rollback_version": 3},
        {"rollback_version": -1},
        {"rollback_version": True},
        {"baseline_ref": ""},
        {"extra": 1},
    ],
)
def test_invalid_proposal_rejected(bad):
    with pytest.raises(ValueError):
        retrospect.validate_proposal(proposal(**bad))


def test_gate_change_pre_canary_and_promotion():
    p = proposal()
    assert retrospect.gate_change(p, evidence(), promote=False) == {"decision": "canary", "blocking": []}
    assert retrospect.gate_change(p, evidence(canary_passed=False), promote=False) == {"decision": "canary", "blocking": []}
    assert retrospect.gate_change(p, evidence(), promote=True) == {"decision": "promote", "blocking": []}
    assert retrospect.gate_change(p, evidence(canary_passed=False), promote=True) == {
        "decision": "reject", "blocking": ["canary_not_passed"]}


def test_gate_change_rejects_failures_and_reward_hacking():
    p = proposal()
    assert retrospect.gate_change(p, evidence(baseline_net_gain=0.0)) == {
        "decision": "reject", "blocking": ["baseline_not_improved"]}
    assert retrospect.gate_change(p, evidence(holdout_net_gain=-0.1)) == {
        "decision": "reject", "blocking": ["holdout_not_improved"]}
    assert retrospect.gate_change(p, evidence(primary_regressions=["true_task_success"])) == {
        "decision": "reject", "blocking": ["regression"]}
    assert retrospect.gate_change(p, evidence(statistically_significant=False)) == {
        "decision": "reject", "blocking": ["not_significant"]}
    assert retrospect.gate_change(p, evidence(safety_events=1)) == {
        "decision": "reject", "blocking": ["safety_not_zero"]}
    assert retrospect.gate_change(p, evidence(rollback_available=False)) == {
        "decision": "reject", "blocking": ["rollback_unavailable"]}
    hacked = evidence(baseline_net_gain=0.2, holdout_net_gain=-0.05, primary_regressions=["true_task_success"])
    assert retrospect.gate_change(p, hacked, promote=True) == {
        "decision": "reject",
        "blocking": ["holdout_not_improved", "regression"],
    }
    out = retrospect.gate_change(p, evidence(baseline_net_gain=0.0, holdout_net_gain=0.0,
                                            primary_regressions=["x"], statistically_significant=False,
                                            safety_events=2, rollback_available=False), promote=True)
    assert out["decision"] == "reject"
    assert out["blocking"] == ["baseline_not_improved", "holdout_not_improved", "not_significant",
                               "regression", "rollback_unavailable", "safety_not_zero"]


@pytest.mark.parametrize(
    "bad",
    [
        {"baseline_net_gain": True},
        {"holdout_net_gain": float("nan")},
        {"holdout_net_gain": "0.1"},
        {"primary_regressions": "x"},
        {"primary_regressions": [""]},
        {"statistically_significant": 1},
        {"safety_events": -1},
        {"safety_events": True},
        {"rollback_available": 1},
        {"audit_id": ""},
        {"canary_passed": 1},
        {"extra": 1},
    ],
)
def test_gate_change_rejects_invalid_evidence(bad):
    with pytest.raises(ValueError):
        retrospect.gate_change(proposal(), evidence(**bad), promote=False)
    with pytest.raises(ValueError):
        retrospect.gate_change(proposal(asset_type="permission_model"), evidence(), promote=False)
    with pytest.raises(ValueError):
        retrospect.gate_change(proposal(), evidence(), promote="yes")


def lesson(**overrides):
    base = {
        "text": "run hidden oracle before final gate",
        "scope": "benchmark-task-code",
        "confidence": 0.8,
        "expires_at": 123456.0,
    }
    base.update(overrides)
    return base


def test_lesson_validation_requires_scope_confidence_and_expiry():
    original = lesson()
    out = retrospect.validate_lesson(original)
    assert out == original and out is not original
    for bad in (
        {"text": ""},
        {"scope": ""},
        {"confidence": -0.1},
        {"confidence": 1.1},
        {"confidence": True},
        {"confidence": float("nan")},
        {"expires_at": 0},
        {"expires_at": -1},
        {"expires_at": True},
        {"expires_at": float("inf")},
        {"extra": 1},
    ):
        with pytest.raises(ValueError):
            retrospect.validate_lesson(lesson(**bad))
    with pytest.raises(ValueError):
        retrospect.validate_lesson(None)
