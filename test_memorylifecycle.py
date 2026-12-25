"""Owner-provided acceptance tests for memorylifecycle.py (P0-3 context lifecycle)."""

import copy
import math

import pytest

import memorylifecycle


def record(**overrides):
    base = {
        "id": "m1",
        "layer": "fact",
        "key": "baseline",
        "value": "tests pass at commit abc",
        "status": "verified",
        "source": "controller-test-receipt",
        "recorded_at": 10.0,
        "verified_at": 11.0,
        "expires_at": None,
        "authority": "verified_evidence",
        "approved_by": None,
        "evidence": "test-receipt-sha:abc",
    }
    base.update(overrides)
    return base


def contract_record(id="c1", key="goal", value="fix bug", **overrides):
    base = record(id=id, layer="contract", key=key, value=value, status="verified",
                  authority="owner", approved_by="owner-1", evidence="owner-approved-v1")
    base.update(overrides)
    return base


def hypothesis(**overrides):
    base = record(id="h1", layer="hypothesis", key="likely_cause", value="race condition",
                  status="hypothesis", authority="agent", verified_at=None, evidence=None)
    base.update(overrides)
    return base


def handoff(**overrides):
    base = record(id="x1", layer="handoff", key="next_step", value="rerun tests",
                  status="hypothesis", authority="session", verified_at=None, evidence=None)
    base.update(overrides)
    return base


@pytest.mark.parametrize(
    "maker",
    [record, contract_record, hypothesis, handoff],
)
def test_valid_records_for_each_layer_return_deep_copy(maker):
    original = maker()
    out = memorylifecycle.validate_record(original)
    assert out == original and out is not original


@pytest.mark.parametrize(
    "bad",
    [
        {"layer": "note"},
        {"status": "verified-but-ok"},
        {"id": ""},
        {"key": ""},
        {"value": ""},
        {"source": ""},
        {"recorded_at": -1},
        {"recorded_at": True},
        {"recorded_at": float("nan")},
        {"verified_at": 9.0},
        {"expires_at": 10.0},
        {"expires_at": 9.0},
        {"authority": "root"},
        {"approved_by": ""},
        {"evidence": ""},
        {"extra": 1},
        {"key": "owner_token", "value": "secret"},
        {"key": "budget_left", "value": "100"},
        {"key": "api_key", "value": "value"},
        {"key": "x", "value": "contains credential"},
        {"key": "credential", "value": "x"},
        {"key": "x", "value": "ticket-123"},
    ],
)
def test_invalid_generic_records_rejected(bad):
    with pytest.raises(ValueError):
        memorylifecycle.validate_record(record(**bad))


def test_layer_specific_rules_rejected():
    with pytest.raises(ValueError):
        memorylifecycle.validate_record(contract_record(authority="agent"))
    with pytest.raises(ValueError):
        memorylifecycle.validate_record(contract_record(approved_by=None))
    with pytest.raises(ValueError):
        memorylifecycle.validate_record(contract_record(status="stale"))
    with pytest.raises(ValueError):
        memorylifecycle.validate_record(record(authority="agent"))
    with pytest.raises(ValueError):
        memorylifecycle.validate_record(record(verified_at=None))
    with pytest.raises(ValueError):
        memorylifecycle.validate_record(record(evidence=None))
    with pytest.raises(ValueError):
        memorylifecycle.validate_record(hypothesis(status="verified"))
    with pytest.raises(ValueError):
        memorylifecycle.validate_record(hypothesis(verified_at=12.0))
    with pytest.raises(ValueError):
        memorylifecycle.validate_record(handoff(authority="owner"))
    with pytest.raises(ValueError):
        memorylifecycle.validate_record(handoff(status="verified"))


def test_reconcile_layers_expiry_conflicts_and_cold_start():
    records = [
        contract_record("c2", "acceptance_criteria", "AC01 bug fixed"),
        contract_record("c1", "goal", "fix bug"),
        record(id="f1", key="baseline", value="v1", expires_at=100.0),
        record(id="f2", key="env", value="linux", expires_at=40.0),
        record(id="f3", key="stale", value="old", status="stale"),
        hypothesis(),
        handoff(key="next_step", value="rerun test_benchmetrics.py"),
        handoff(id="x2", key="open_items", value="AC02 pending"),
        handoff(id="x3", key="blockers", value="none"),
    ]
    view = memorylifecycle.reconcile(records, now=50.0)
    assert set(view) == {"contract", "facts", "hypotheses", "handoff", "conflicts", "stale_ids"}
    assert view["contract"] == {"goal": "fix bug", "acceptance_criteria": "AC01 bug fixed"}
    assert view["facts"] == {"baseline": "v1"}
    assert view["hypotheses"] == {"likely_cause": "race condition"}
    assert view["handoff"] == {"next_step": "rerun test_benchmetrics.py", "open_items": "AC02 pending", "blockers": "none"}
    assert view["conflicts"] == []
    assert view["stale_ids"] == ["f2", "f3"]
    cs = memorylifecycle.cold_start(records, now=50.0)
    assert cs == {
        "goal": "fix bug",
        "criteria": "AC01 bug fixed",
        "verified_facts": {"baseline": "v1"},
        "hypotheses": {"likely_cause": "race condition"},
        "next_step": "rerun test_benchmetrics.py",
        "open_items": "AC02 pending",
        "blockers": "none",
        "conflicts": [],
        "ready": True,
    }


def test_conflicting_facts_are_excluded_and_escalated_not_auto_overwritten():
    records = [
        contract_record("c1", "goal", "fix bug"),
        contract_record("c2", "acceptance_criteria", "AC01"),
        record(id="f1", key="baseline", value="v1"),
        record(id="f2", key="baseline", value="v2"),
        record(id="f3", key="same", value="v1"),
        record(id="f4", key="same", value="v1"),
        hypothesis(),
        handoff(),
    ]
    view = memorylifecycle.reconcile(records, now=50.0)
    assert "baseline" not in view["facts"] and view["facts"]["same"] == "v1"
    assert view["conflicts"] == [{"key": "baseline", "layer": "fact", "ids": ["f1", "f2"]}]
    cs = memorylifecycle.cold_start(records, now=50.0)
    assert cs["ready"] is False and cs["conflicts"] == view["conflicts"]
    # Hypotheses never leak into verified facts.
    assert "likely_cause" not in view["facts"]


def test_expired_contract_or_missing_criteria_not_ready():
    records = [contract_record("c1", "goal", "fix bug")]
    cs = memorylifecycle.cold_start(records, now=50.0)
    assert cs["goal"] == "fix bug" and cs["criteria"] is None and cs["ready"] is False


def test_reconcile_rejects_bad_now_duplicate_ids_and_invalid_records():
    with pytest.raises(ValueError):
        memorylifecycle.reconcile([], now=-1)
    with pytest.raises(ValueError):
        memorylifecycle.reconcile([], now=True)
    with pytest.raises(ValueError):
        memorylifecycle.reconcile([record(id="a"), record(id="a", key="other")], now=1.0)
    with pytest.raises(ValueError):
        memorylifecycle.reconcile([record(layer="bad")], now=1.0)


def triggers(**overrides):
    base = {
        "tokens_used": 0,
        "turns_used": 0,
        "minutes_used": 0,
        "empty_rounds": 0,
        "contradiction": False,
        "verification_failed": False,
        "session_lost": False,
        "owner_requested": False,
    }
    base.update(overrides)
    return base


def test_lifecycle_triggers_cover_limits_and_events():
    assert memorylifecycle.lifecycle_triggers(triggers()) == []
    out = memorylifecycle.lifecycle_triggers(triggers(tokens_used=100, turns_used=20, minutes_used=60,
                                                       empty_rounds=4, contradiction=True,
                                                       verification_failed=True, session_lost=True,
                                                       owner_requested=True))
    assert out == ["contradiction", "loop_stall", "owner_request", "session_lost",
                   "time_limit", "token_limit", "turn_limit", "verification_failure"]
    assert memorylifecycle.lifecycle_triggers(triggers(tokens_used=99, turns_used=19, minutes_used=59,
                                                        empty_rounds=3)) == []
    custom = memorylifecycle.lifecycle_triggers(triggers(tokens_used=5), {"tokens": 5, "turns": 9, "minutes": 9, "empty_rounds": 9})
    assert custom == ["token_limit"]


@pytest.mark.parametrize(
    "bad",
    [
        {"tokens_used": -1},
        {"tokens_used": True},
        {"turns_used": 1.0},
        {"minutes_used": float("nan")},
        {"empty_rounds": True},
        {"contradiction": 1},
        {"unknown": 1},
    ],
)
def test_lifecycle_triggers_rejects_invalid_signals(bad):
    with pytest.raises(ValueError):
        memorylifecycle.lifecycle_triggers(triggers(**bad))


def test_lifecycle_triggers_rejects_invalid_limits():
    for bad in ({"tokens": 0, "turns": 1, "minutes": 1, "empty_rounds": 1},
                {"tokens": True, "turns": 1, "minutes": 1, "empty_rounds": 1},
                {"tokens": 1, "turns": 1, "minutes": 1},
                {"tokens": 1, "turns": 1, "minutes": 1, "empty_rounds": 1, "extra": 1}):
        with pytest.raises(ValueError):
            memorylifecycle.lifecycle_triggers(triggers(), bad)
