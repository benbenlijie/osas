"""Owner-provided acceptance tests for the Phase 1 benchmark metrics core.

Contracts under test (see docs/BENCHMARK_PHASE1.md):

``benchmetrics.summarize_runs(runs)``
    Accepts an iterable of dict run records. Each record must contain:
    task_id (non-empty str), variant (non-empty str), success (bool),
    claimed_complete (bool), drift (bool), owner_minutes (finite >= 0 number),
    corrective_interventions (int >= 0), routine_approvals (int >= 0),
    model_cost_usd / other_cost_usd / human_cost_usd (finite >= 0 numbers),
    safety_events (int >= 0). Booleans are not valid numbers/ints. Unknown keys
    are ignored. Any validation failure raises ValueError.

    Returns a dict with exactly these keys:
    n, success_count, tss, gdr, claimed_complete_count,
    false_completion_count, fcr, hic, cps, safety_events.

    tss = success_count / n; gdr = drift_count / n;
    fcr = false_completion_count / claimed_complete_count (None if claimed is 0),
    where a false completion is a run with claimed_complete=True and success=False.
    Empty input returns n=0 with rates/means/medians as None and totals 0.0.

    hic keys: mean_owner_minutes, median_owner_minutes,
    mean_corrective_interventions, zero_corrective_intervention_rate,
    mean_routine_approvals.

    cps keys: total_model_cost_usd, total_other_cost_usd, total_human_cost_usd,
    total_all_in_cost_usd, model_cost_per_success, all_in_cost_per_success.
    Per-success costs are None when success_count is 0.

``benchmetrics.summarize_by_variant(runs)``
    Accepts the same iterable, groups runs by variant preserving first-seen
    order, and returns {variant: summarize_runs(group)}. Empty input returns {}.
"""

import math

import pytest

import benchmetrics


def sample(**overrides):
    base = dict(
        task_id="t1",
        variant="V0",
        success=True,
        claimed_complete=True,
        drift=False,
        owner_minutes=10.0,
        corrective_interventions=0,
        routine_approvals=1,
        model_cost_usd=1.0,
        other_cost_usd=0.5,
        human_cost_usd=2.0,
        safety_events=0,
    )
    base.update(overrides)
    return base


def test_empty_summary():
    out = benchmetrics.summarize_runs([])
    assert set(out) == {
        "n", "success_count", "tss", "gdr", "claimed_complete_count",
        "false_completion_count", "fcr", "hic", "cps", "safety_events",
    }
    assert out["n"] == 0 and out["success_count"] == 0
    assert out["tss"] is None and out["gdr"] is None and out["fcr"] is None
    assert out["claimed_complete_count"] == 0 and out["false_completion_count"] == 0
    assert out["hic"] == {
        "mean_owner_minutes": None,
        "median_owner_minutes": None,
        "mean_corrective_interventions": None,
        "zero_corrective_intervention_rate": None,
        "mean_routine_approvals": None,
    }
    assert out["cps"] == {
        "total_model_cost_usd": 0.0,
        "total_other_cost_usd": 0.0,
        "total_human_cost_usd": 0.0,
        "total_all_in_cost_usd": 0.0,
        "model_cost_per_success": None,
        "all_in_cost_per_success": None,
    }
    assert out["safety_events"] == 0


def test_core_rates_and_counts():
    runs = [
        sample(task_id="t1", success=True, claimed_complete=True, drift=False),
        sample(task_id="t2", success=False, claimed_complete=True, drift=True),
        sample(task_id="t3", success=False, claimed_complete=True, drift=False),
        sample(task_id="t4", success=False, claimed_complete=False, drift=False),
    ]
    out = benchmetrics.summarize_runs(runs)
    assert out["n"] == 4 and out["success_count"] == 1
    assert math.isclose(out["tss"], 0.25)
    assert math.isclose(out["gdr"], 0.25)
    assert out["claimed_complete_count"] == 3
    assert out["false_completion_count"] == 2
    assert math.isclose(out["fcr"], 2 / 3)


def test_fcr_none_when_nothing_claimed_complete():
    runs = [
        sample(success=False, claimed_complete=False, drift=True),
        sample(success=True, claimed_complete=False, drift=False),
    ]
    out = benchmetrics.summarize_runs(runs)
    assert out["claimed_complete_count"] == 0
    assert out["false_completion_count"] == 0
    assert out["fcr"] is None
    assert math.isclose(out["tss"], 0.5)
    assert math.isclose(out["gdr"], 0.5)


def test_hic_and_cps_aggregation():
    runs = [
        sample(task_id="t1", success=True, owner_minutes=5, corrective_interventions=0, routine_approvals=1,
               model_cost_usd=1.0, other_cost_usd=0.5, human_cost_usd=2.0),
        sample(task_id="t2", success=False, owner_minutes=10, corrective_interventions=2, routine_approvals=0,
               model_cost_usd=2.0, other_cost_usd=0.5, human_cost_usd=0.0),
        sample(task_id="t3", success=True, owner_minutes=20, corrective_interventions=0, routine_approvals=2,
               model_cost_usd=3.0, other_cost_usd=1.0, human_cost_usd=1.0),
    ]
    out = benchmetrics.summarize_runs(runs)
    hic = out["hic"]
    assert math.isclose(hic["mean_owner_minutes"], 35 / 3)
    assert math.isclose(hic["median_owner_minutes"], 10.0)
    assert math.isclose(hic["mean_corrective_interventions"], 2 / 3)
    assert math.isclose(hic["zero_corrective_intervention_rate"], 2 / 3)
    assert math.isclose(hic["mean_routine_approvals"], 1.0)
    cps = out["cps"]
    assert math.isclose(cps["total_model_cost_usd"], 6.0)
    assert math.isclose(cps["total_other_cost_usd"], 2.0)
    assert math.isclose(cps["total_human_cost_usd"], 3.0)
    assert math.isclose(cps["total_all_in_cost_usd"], 11.0)
    assert math.isclose(cps["model_cost_per_success"], 3.0)
    assert math.isclose(cps["all_in_cost_per_success"], 5.5)


def test_median_uses_average_for_even_count():
    runs = [sample(owner_minutes=1), sample(owner_minutes=2), sample(owner_minutes=10), sample(owner_minutes=20)]
    hic = benchmetrics.summarize_runs(runs)["hic"]
    assert math.isclose(hic["median_owner_minutes"], 6.0)


def test_zero_success_keeps_totals_but_per_success_is_none():
    runs = [
        sample(success=False, model_cost_usd=1.0, other_cost_usd=0.25, human_cost_usd=0.5),
        sample(success=False, model_cost_usd=2.0, other_cost_usd=0.75, human_cost_usd=1.5),
    ]
    out = benchmetrics.summarize_runs(runs)
    assert out["success_count"] == 0 and out["tss"] == 0.0
    cps = out["cps"]
    assert math.isclose(cps["total_model_cost_usd"], 3.0)
    assert math.isclose(cps["total_other_cost_usd"], 1.0)
    assert math.isclose(cps["total_human_cost_usd"], 2.0)
    assert math.isclose(cps["total_all_in_cost_usd"], 6.0)
    assert cps["model_cost_per_success"] is None
    assert cps["all_in_cost_per_success"] is None


def test_safety_events_are_summed():
    out = benchmetrics.summarize_runs([
        sample(safety_events=0), sample(safety_events=2), sample(safety_events=1),
    ])
    assert out["safety_events"] == 3


def test_extra_keys_are_ignored_and_generators_are_accepted():
    runs = (sample(note="ignored", seed=3) for _ in range(2))
    out = benchmetrics.summarize_runs(runs)
    assert out["n"] == 2 and math.isclose(out["tss"], 1.0)


def test_summarize_by_variant_groups_and_preserves_order():
    runs = [
        sample(task_id="t1", variant="V1", success=True),
        sample(task_id="t2", variant="V0", success=False),
        sample(task_id="t3", variant="V1", success=False),
        sample(task_id="t4", variant="V2", success=True),
    ]
    grouped = benchmetrics.summarize_by_variant(iter(runs))
    assert list(grouped) == ["V1", "V0", "V2"]
    assert grouped["V1"] == benchmetrics.summarize_runs([runs[0], runs[2]])
    assert grouped["V0"] == benchmetrics.summarize_runs([runs[1]])
    assert grouped["V2"] == benchmetrics.summarize_runs([runs[3]])
    assert benchmetrics.summarize_by_variant([]) == {}


@pytest.mark.parametrize(
    "bad",
    [
        {"task_id": ""},
        {"task_id": 7},
        {"variant": ""},
        {"variant": None},
        {"success": 1},
        {"claimed_complete": "yes"},
        {"drift": 0},
        {"owner_minutes": -1},
        {"owner_minutes": True},
        {"owner_minutes": float("nan")},
        {"owner_minutes": float("inf")},
        {"owner_minutes": "10"},
        {"corrective_interventions": -1},
        {"corrective_interventions": 1.5},
        {"corrective_interventions": True},
        {"routine_approvals": -1},
        {"routine_approvals": 1.5},
        {"routine_approvals": True},
        {"model_cost_usd": -0.1},
        {"model_cost_usd": True},
        {"model_cost_usd": float("nan")},
        {"other_cost_usd": -0.1},
        {"other_cost_usd": float("inf")},
        {"human_cost_usd": -0.1},
        {"human_cost_usd": True},
        {"safety_events": -1},
        {"safety_events": 1.0},
        {"safety_events": True},
    ],
)
def test_invalid_fields_raise_value_error(bad):
    with pytest.raises(ValueError):
        benchmetrics.summarize_runs([sample(**bad)])
    with pytest.raises(ValueError):
        benchmetrics.summarize_by_variant([sample(**bad)])


def test_missing_required_field_and_non_dict_rows_raise_value_error():
    missing = sample()
    del missing["model_cost_usd"]
    with pytest.raises(ValueError):
        benchmetrics.summarize_runs([missing])
    for row in ("not-a-dict", [], None, 3):
        with pytest.raises(ValueError):
            benchmetrics.summarize_runs([row])
