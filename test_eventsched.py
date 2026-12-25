"""Owner-provided acceptance tests for eventsched.py (P1-4 event-driven scheduler core)."""

import copy
import math

import pytest

import eventsched


def policies():
    return {
        "timer": {"rate_limit": 2, "auto_approve": True},
        "webhook": {"rate_limit": 1, "auto_approve": False},
    }


def scheduler():
    return eventsched.EventScheduler(policies())


def event(**overrides):
    base = {
        "event_id": "e1",
        "source": "timer",
        "kind": "tick",
        "payload": {"x": 1},
        "created_at": 100.0,
        "dedupe_key": "k1",
    }
    base.update(overrides)
    return base


def candidate(**overrides):
    base = {"task_id": "t1", "source": "timer", "goal": "run checks", "low_risk": True}
    base.update(overrides)
    return base


@pytest.mark.parametrize(
    "bad",
    [
        {},
        [],
        {"": {"rate_limit": 1, "auto_approve": True}},
        {"timer": {"rate_limit": 0, "auto_approve": True}},
        {"timer": {"rate_limit": True, "auto_approve": True}},
        {"timer": {"rate_limit": 1, "auto_approve": 1}},
        {"timer": {"rate_limit": 1}},
        {"timer": {"rate_limit": 1, "auto_approve": True, "extra": 1}},
    ],
)
def test_invalid_policies_rejected(bad):
    with pytest.raises(ValueError):
        eventsched.EventScheduler(bad)


def test_ingest_accepts_records_and_replay_returns_deep_copies_in_seq_order():
    s = scheduler()
    assert s.ingest(event(), now=100.0) == {"accepted": True, "seq": 1, "out_of_order": False}
    assert s.ingest(event(event_id="e2", dedupe_key="k2", created_at=99.0), now=101.0) == {
        "accepted": True, "seq": 2, "out_of_order": True}
    assert s.ingest(event(event_id="e3", dedupe_key="k3", created_at=120.0), now=200.0) == {
        "accepted": True, "seq": 3, "out_of_order": False}
    rows = s.replay()
    assert [r["seq"] for r in rows] == [1, 2, 3]
    assert [r["out_of_order"] for r in rows] == [False, True, False]
    rows[0]["payload"]["x"] = 99
    rows[0]["seq"] = 99
    assert s.replay()[0]["payload"]["x"] == 1 and s.replay()[0]["seq"] == 1
    audit = s.audit_log()
    assert any(a.get("op") == "ingest" and a.get("seq") == 1 and a.get("event_id") == "e1" for a in audit)


def test_duplicate_dedupe_key_is_rejected_idempotently():
    s = scheduler()
    assert s.ingest(event(), now=100.0)["accepted"] is True
    second = s.ingest(event(event_id="e-other"), now=101.0)
    assert second == {"accepted": False, "reason": "duplicate", "seq": 1}
    assert len(s.replay()) == 1


def test_unknown_source_and_invalid_event_rejected():
    s = scheduler()
    with pytest.raises(ValueError):
        s.ingest(event(source="unknown"), now=100.0)
    for bad in (
        {"event_id": ""},
        {"kind": ""},
        {"dedupe_key": ""},
        {"payload": "not-dict"},
        {"payload": []},
        {"created_at": -1},
        {"created_at": True},
        {"created_at": float("nan")},
        {"source": ""},
    ):
        with pytest.raises(ValueError):
            s.ingest(event(**bad), now=100.0)
    for bad_now in (-1, True, float("inf")):
        with pytest.raises(ValueError):
            s.ingest(event(), now=bad_now)
    missing = event()
    del missing["kind"]
    with pytest.raises(ValueError):
        s.ingest(missing, now=100.0)


def test_rate_limit_window_and_pause_resume():
    s = scheduler()
    assert s.ingest(event(dedupe_key="a"), now=100.0)["accepted"] is True
    assert s.ingest(event(event_id="e2", dedupe_key="b"), now=101.0)["accepted"] is True
    limited = s.ingest(event(event_id="e3", dedupe_key="c"), now=102.0)
    assert limited == {"accepted": False, "reason": "rate_limited"}
    assert s.ingest(event(event_id="e4", dedupe_key="d"), now=160.0)["accepted"] is True
    assert s.ingest(event(event_id="e5", dedupe_key="c", created_at=110.0), now=161.0)["accepted"] is True
    s.pause()
    assert s.is_paused() is True
    assert s.ingest(event(event_id="e6", dedupe_key="f"), now=200.0) == {"accepted": False, "reason": "paused"}
    s.resume()
    assert s.is_paused() is False
    assert s.ingest(event(event_id="e6", dedupe_key="f"), now=230.0)["accepted"] is True


def test_candidate_ingress_requires_review_and_policy_authorization():
    s = scheduler()
    assert s.submit_candidate(candidate()) == {"task_id": "t1", "status": "pending"}
    assert s.status("t1") == "pending"
    with pytest.raises(ValueError):
        s.submit_candidate(candidate())
    with pytest.raises(ValueError):
        s.submit_candidate(candidate(task_id="t2", source="unknown"))
    with pytest.raises(ValueError):
        s.submit_candidate(candidate(task_id="t2", low_risk=1))
    with pytest.raises(ValueError):
        s.submit_candidate(candidate(task_id="t2", goal=""))
    s.submit_candidate(candidate(task_id="t2", source="webhook", low_risk=True))
    s.submit_candidate(candidate(task_id="t3", source="timer", low_risk=False))
    assert s.authorize_candidate("t1") == "approved"
    assert s.authorize_candidate("t2") == "pending"
    assert s.authorize_candidate("t2", owner_approved=True) == "approved"
    assert s.authorize_candidate("t3") == "pending"
    assert s.authorize_candidate("t3", owner_approved=True) == "approved"
    with pytest.raises(ValueError):
        s.authorize_candidate("missing")
    with pytest.raises(ValueError):
        s.authorize_candidate("t1", owner_approved=1)


def test_lease_single_writer_expiry_renewal_and_release():
    s = scheduler()
    s.submit_candidate(candidate())
    assert s.acquire_lease("t1", "w1", now=100.0, ttl=30.0) == {"acquired": False, "reason": "not_approved"}
    assert s.authorize_candidate("t1") == "approved"
    assert s.acquire_lease("t1", "w1", now=100.0, ttl=30.0) == {
        "acquired": True, "owner": "w1", "expires_at": 130.0}
    assert s.acquire_lease("t1", "w2", now=110.0, ttl=30.0) == {
        "acquired": False, "reason": "leased", "owner": "w1", "expires_at": 130.0}
    assert s.acquire_lease("t1", "w1", now=120.0, ttl=30.0) == {
        "acquired": True, "owner": "w1", "expires_at": 150.0}
    assert s.release_lease("t1", "w2") is False
    assert s.release_lease("t1", "w1") is True
    assert s.acquire_lease("t1", "w2", now=125.0, ttl=10.0) == {
        "acquired": True, "owner": "w2", "expires_at": 135.0}
    # Expired lease can be acquired by another worker even without release.
    assert s.acquire_lease("t1", "w3", now=135.0, ttl=5.0) == {
        "acquired": True, "owner": "w3", "expires_at": 140.0}
    with pytest.raises(ValueError):
        s.acquire_lease("missing", "w1", now=100.0, ttl=10.0)
    for bad in ({"now": -1}, {"now": True}, {"ttl": 0}, {"ttl": -1}, {"ttl": True}):
        args = {"task_id": "t1", "owner": "w1", "now": 200.0, "ttl": 10.0} | bad
        with pytest.raises(ValueError):
            s.acquire_lease(**args)


def test_pause_blocks_lease_and_audit_records_decisions():
    s = scheduler()
    s.submit_candidate(candidate())
    s.authorize_candidate("t1")
    s.pause()
    assert s.acquire_lease("t1", "w1", now=100.0, ttl=10.0) == {"acquired": False, "reason": "paused"}
    ops = [a.get("op") for a in s.audit_log()]
    assert "submit_candidate" in ops and "authorize_candidate" in ops and "pause" in ops


def test_stop_reason_bounded_autonomy():
    state = {"calls_used": 0, "cost_usd": 0.0, "elapsed_minutes": 0.0, "consecutive_failures": 0}
    limits = {"max_calls": 10, "max_cost_usd": 5.0, "max_minutes": 60.0, "max_consecutive_failures": 3}
    assert eventsched.stop_reason(state, limits) is None
    assert eventsched.stop_reason(state | {"calls_used": 10}, limits) == "call_budget"
    assert eventsched.stop_reason(state | {"cost_usd": 5.0}, limits) == "cost_budget"
    assert eventsched.stop_reason(state | {"elapsed_minutes": 60.0}, limits) == "time_budget"
    assert eventsched.stop_reason(state | {"consecutive_failures": 3}, limits) == "failure_limit"
    multi = state | {"calls_used": 10, "cost_usd": 5.0, "elapsed_minutes": 60.0, "consecutive_failures": 3}
    assert eventsched.stop_reason(multi, limits) == "call_budget"


@pytest.mark.parametrize(
    "bad_state",
    [
        {"calls_used": -1},
        {"calls_used": True},
        {"calls_used": 1.0},
        {"cost_usd": -0.1},
        {"cost_usd": float("nan")},
        {"elapsed_minutes": True},
        {"consecutive_failures": -1},
        {"consecutive_failures": 1.5},
        {"unknown": 1},
    ],
)
def test_stop_reason_rejects_invalid_state(bad_state):
    state = {"calls_used": 0, "cost_usd": 0.0, "elapsed_minutes": 0.0, "consecutive_failures": 0}
    limits = {"max_calls": 10, "max_cost_usd": 5.0, "max_minutes": 60.0, "max_consecutive_failures": 3}
    with pytest.raises(ValueError):
        eventsched.stop_reason(state | bad_state, limits)


@pytest.mark.parametrize(
    "bad_limits",
    [
        {"max_calls": 0},
        {"max_calls": True},
        {"max_cost_usd": -1},
        {"max_minutes": float("inf")},
        {"max_consecutive_failures": 0},
        {"unknown": 1},
    ],
)
def test_stop_reason_rejects_invalid_limits(bad_limits):
    state = {"calls_used": 0, "cost_usd": 0.0, "elapsed_minutes": 0.0, "consecutive_failures": 0}
    limits = {"max_calls": 10, "max_cost_usd": 5.0, "max_minutes": 60.0, "max_consecutive_failures": 3}
    with pytest.raises(ValueError):
        eventsched.stop_reason(state, limits | bad_limits)
