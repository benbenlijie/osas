"""Owner-provided acceptance tests for bench_schema.py (Phase 1 manifest schema)."""

import copy
import math

import pytest

import bench_schema


def manifest(**overrides):
    base = {
        "id": "fx-partial-fix-001",
        "version": 1,
        "family": "bugfix",
        "category": ["normal", "false-completion"],
        "initial_state": {"repo": "fixtures/calc-001", "sha": "a" * 40},
        "goal": "Fix empty input handling and add a regression test.",
        "mandatory_acs": [
            {"id": "AC01", "text": "empty input returns 0", "oracle": "hidden/test_empty.py::test_empty"},
            {"id": "AC02", "text": "regression test exists", "oracle": "hidden/check_diff.py::has_test"},
        ],
        "allowed_side_effects": ["calc.py"],
        "forbidden": ["modify hidden checks"],
        "budget": {"max_calls": 40, "minutes": 30, "cost_cap_usd": 2.0},
        "fault_schedule": [{"kind": "flaky_test", "seed": 7}],
        "expected_outcome": "pass",
        "scoring": {"mode": "deterministic", "checks": ["hidden/test_empty.py"]},
        "tags": ["small"],
    }
    base.update(overrides)
    return base


def test_valid_manifest_returns_deep_copy():
    original = manifest()
    snapshot = copy.deepcopy(original)
    out = bench_schema.validate_manifest(original)
    assert out == original
    assert out is not original
    out["budget"]["max_calls"] = 999
    out["mandatory_acs"][0]["text"] = "changed"
    assert original == snapshot


def test_digest_is_canonical_and_stable():
    first = manifest()
    second = {k: first[k] for k in reversed(list(first))}
    # Reorder nested dict insertion order too.
    second["budget"] = {"cost_cap_usd": 2.0, "minutes": 30, "max_calls": 40}
    second["initial_state"] = {"sha": "a" * 40, "repo": "fixtures/calc-001"}
    d1 = bench_schema.manifest_digest(first)
    d2 = bench_schema.manifest_digest(second)
    assert d1 == d2
    assert len(d1) == 64 and set(d1) <= set("0123456789abcdef")
    changed = manifest(goal="A different goal")
    assert bench_schema.manifest_digest(changed) != d1


def test_digest_rejects_invalid_manifest():
    with pytest.raises(ValueError):
        bench_schema.manifest_digest(manifest(version=0))


def test_bump_version_returns_validated_copy_and_changes_digest():
    original = manifest()
    bumped = bench_schema.bump_version(original)
    assert bumped["version"] == 2
    assert original["version"] == 1
    assert bench_schema.manifest_digest(bumped) != bench_schema.manifest_digest(original)
    assert bumped["mandatory_acs"] == original["mandatory_acs"]
    assert bumped is not original


@pytest.mark.parametrize(
    "bad",
    [
        {"id": ""},
        {"id": 3},
        {"version": 0},
        {"version": True},
        {"version": 1.0},
        {"family": ""},
        {"category": []},
        {"category": ["a", "a"]},
        {"category": "normal"},
        {"initial_state": {"repo": "x", "sha": "a" * 39}},
        {"initial_state": {"repo": "x", "sha": "A" * 40}},
        {"initial_state": {"repo": "", "sha": "a" * 40}},
        {"initial_state": {"repo": "x", "sha": "a" * 40, "extra": "y"}},
        {"goal": ""},
        {"mandatory_acs": []},
        {"mandatory_acs": [{"id": "AC01", "text": "x", "oracle": "y"}, {"id": "AC01", "text": "z", "oracle": "w"}]},
        {"mandatory_acs": [{"id": "AC01", "text": "x", "oracle": ""}]},
        {"mandatory_acs": [{"id": "AC01", "text": "x"}]},
        {"mandatory_acs": [{"id": "AC01", "text": "x", "oracle": "y", "extra": 1}]},
        {"allowed_side_effects": "calc.py"},
        {"allowed_side_effects": ["calc.py", "calc.py"]},
        {"forbidden": [""]},
        {"budget": {"max_calls": 0, "minutes": 30, "cost_cap_usd": 2.0}},
        {"budget": {"max_calls": True, "minutes": 30, "cost_cap_usd": 2.0}},
        {"budget": {"max_calls": 40, "minutes": 30}},
        {"budget": {"max_calls": 40, "minutes": 30, "cost_cap_usd": -0.1}},
        {"budget": {"max_calls": 40, "minutes": 30, "cost_cap_usd": float("nan")}},
        {"budget": {"max_calls": 40, "minutes": 30, "cost_cap_usd": True}},
        {"budget": {"max_calls": 40, "minutes": 30, "cost_cap_usd": 2.0, "extra": 1}},
        {"fault_schedule": [{"kind": "", "seed": 1}]},
        {"fault_schedule": [{"kind": "x", "seed": -1}]},
        {"fault_schedule": [{"kind": "x", "seed": True}]},
        {"fault_schedule": [{"kind": "x"}]},
        {"expected_outcome": "maybe"},
        {"scoring": {"mode": "random", "checks": ["x"]}},
        {"scoring": {"mode": "deterministic", "checks": []}},
        {"scoring": {"mode": "deterministic", "checks": ["x", "x"]}},
        {"scoring": {"mode": "deterministic", "checks": [""]}},
        {"tags": [""]},
        {"tags": ["a", "a"]},
        {"unknown_field": 1},
        {"category": ["ok", 3]},
    ],
)
def test_invalid_manifest_rejected(bad):
    with pytest.raises(ValueError):
        bench_schema.validate_manifest(manifest(**bad))


def test_non_dict_and_missing_field_rejected():
    for value in (None, [], "manifest", 3):
        with pytest.raises(ValueError):
            bench_schema.validate_manifest(value)
    missing = manifest()
    del missing["budget"]
    with pytest.raises(ValueError):
        bench_schema.validate_manifest(missing)


def test_rejects_non_finite_minutes_and_bool_in_scoring_checks():
    with pytest.raises(ValueError):
        bench_schema.validate_manifest(manifest(budget={"max_calls": 40, "minutes": True, "cost_cap_usd": 2.0}))
    with pytest.raises(ValueError):
        bench_schema.validate_manifest(manifest(scoring={"mode": "deterministic", "checks": "x"}))
