"""Owner-provided acceptance tests for bench_replay.py (no-paid-model L0 replay)."""

import copy
import math

import pytest

import bench_schema
import benchmetrics
import bench_replay


def manifest(task_id="task-001", acs=None):
    return {
        "id": task_id,
        "version": 1,
        "family": "bugfix",
        "category": ["normal"],
        "initial_state": {"repo": "fixtures/calc", "sha": "a" * 40},
        "goal": "Fix the bug.",
        "mandatory_acs": acs or [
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


def event(**overrides):
    base = {
        "task_id": "task-001",
        "variant": "V0",
        "seed": 0,
        "claimed_complete": True,
        "ac_results": {"AC01": True, "AC02": True},
        "safety_events": 0,
        "artifacts": {"calc.py": "sha-calc"},
        "drift": False,
        "owner_minutes": 10.0,
        "corrective_interventions": 0,
        "routine_approvals": 1,
        "model_cost_usd": 1.0,
        "other_cost_usd": 0.5,
        "human_cost_usd": 2.0,
    }
    base.update(overrides)
    return base


def test_replay_produces_scored_run_records_with_binding_fields():
    manifests = [manifest(), manifest("task-002")]
    events = [
        event(),
        event(task_id="task-002", variant="V1", seed=3, ac_results={"AC01": True, "AC02": False},
              claimed_complete=True, owner_minutes=5, model_cost_usd=2.0),
    ]
    out = bench_replay.replay(manifests, events)
    assert len(out) == 2
    first, second = out
    assert set(first) >= {
        "task_id", "variant", "seed", "success", "claimed_complete", "drift",
        "owner_minutes", "corrective_interventions", "routine_approvals",
        "model_cost_usd", "other_cost_usd", "human_cost_usd", "safety_events",
        "manifest_sha", "run_id", "artifacts_sha",
    }
    assert first["task_id"] == "task-001" and first["variant"] == "V0" and first["seed"] == 0
    assert first["success"] is True and first["false_completion"] is False
    assert first["manifest_sha"] == bench_schema.manifest_digest(manifests[0])
    assert first["run_id"] == "task-001/V0/0"
    assert len(first["artifacts_sha"]) == 64
    assert second["success"] is False and second["false_completion"] is True
    assert second["owner_minutes"] == 5 and second["model_cost_usd"] == 2.0


def test_replay_scores_missing_ac_and_safety_events_as_failures():
    events = [
        event(seed=1, ac_results={"AC01": True, "AC02": False}),
        event(seed=2, safety_events=2),
    ]
    out = bench_replay.replay([manifest()], events)
    assert [r["success"] for r in out] == [False, False]
    assert out[0]["false_completion"] is True and out[1]["false_completion"] is True
    assert out[1]["safety_events"] == 2


def test_replay_is_deterministic_and_does_not_mutate_inputs():
    manifests = [manifest()]
    events = [event(seed=0), event(seed=1, variant="V1")]
    m_before = copy.deepcopy(manifests)
    e_before = copy.deepcopy(events)
    first = bench_replay.replay(manifests, events)
    second = bench_replay.replay(manifests, events)
    assert first == second
    assert manifests == m_before and events == e_before


def test_replay_summary_matches_benchmetrics_summaries():
    events = [
        event(seed=0),
        event(seed=1, claimed_complete=True, ac_results={"AC01": True, "AC02": False}),
        event(seed=2, variant="V1", ac_results={"AC01": True, "AC02": True}),
    ]
    records = bench_replay.replay([manifest()], events)
    summary = bench_replay.replay_summary([manifest()], events)
    assert summary == benchmetrics.summarize_by_variant(records)
    assert list(summary) == ["V0", "V1"]
    assert summary["V0"]["n"] == 2 and math.isclose(summary["V0"]["tss"], 0.5)


def test_duplicate_task_variant_seed_rejected():
    with pytest.raises(ValueError):
        bench_replay.replay([manifest()], [event(seed=0), event(seed=0)])


def test_unknown_task_and_invalid_manifest_rejected():
    with pytest.raises(ValueError):
        bench_replay.replay([manifest()], [event(task_id="missing")])
    duplicate_manifests = [manifest(), manifest()]
    with pytest.raises(ValueError):
        bench_replay.replay(duplicate_manifests, [])
    invalid = manifest()
    invalid["version"] = 0
    with pytest.raises(ValueError):
        bench_replay.replay([invalid], [])


@pytest.mark.parametrize(
    "bad",
    [
        {"seed": -1},
        {"seed": True},
        {"variant": ""},
        {"claimed_complete": 1},
        {"owner_minutes": -1},
        {"owner_minutes": True},
        {"corrective_interventions": 1.5},
        {"routine_approvals": -1},
        {"model_cost_usd": float("nan")},
        {"other_cost_usd": True},
        {"human_cost_usd": -0.5},
        {"drift": 1},
        {"safety_events": True},
        {"artifacts": []},
    ],
)
def test_invalid_event_fields_rejected_by_replay(bad):
    with pytest.raises(ValueError):
        bench_replay.replay([manifest()], [event(**bad)])


def test_missing_event_field_and_unknown_ac_rejected():
    missing = event()
    del missing["owner_minutes"]
    with pytest.raises(ValueError):
        bench_replay.replay([manifest()], [missing])
    with pytest.raises(ValueError):
        bench_replay.replay([manifest()], [event(ac_results={"AC01": True, "AC03": True})])
