"""Phase 1 benchmark run validation and metrics."""

import math
import statistics


_COST_FIELDS = ("model_cost_usd", "other_cost_usd", "human_cost_usd")


def _validated_runs(runs):
    """Yield valid records, rejecting missing fields and invalid values."""
    try:
        records = iter(runs)
    except TypeError as exc:
        raise ValueError("runs must be iterable") from exc

    for index, run in enumerate(records):
        if not isinstance(run, dict):
            raise ValueError(f"run {index} must be a dict")

        for field in ("task_id", "variant"):
            value = run.get(field)
            if not isinstance(value, str) or not value:
                raise ValueError(f"run {index}: {field} must be a non-empty string")

        for field in ("success", "claimed_complete", "drift"):
            if not isinstance(run.get(field), bool):
                raise ValueError(f"run {index}: {field} must be a boolean")

        for field in ("corrective_interventions", "routine_approvals", "safety_events"):
            value = run.get(field)
            if isinstance(value, bool) or not isinstance(value, int) or value < 0:
                raise ValueError(f"run {index}: {field} must be a non-negative integer")

        for field in ("owner_minutes", *_COST_FIELDS):
            value = run.get(field)
            if (
                isinstance(value, bool)
                or not isinstance(value, (int, float))
                or value < 0
                or (isinstance(value, float) and not math.isfinite(value))
            ):
                raise ValueError(f"run {index}: {field} must be finite and non-negative")

        yield run


def _ratio(numerator, denominator):
    return numerator / denominator if denominator else None


def summarize_runs(runs):
    """Summarize benchmark runs, returning None for undefined metrics."""
    return _summarize(_validated_runs(runs))


def summarize_by_variant(runs):
    """Summarize validated runs by variant in first-seen order."""
    groups = {}
    for run in _validated_runs(runs):
        snapshot = dict(run)
        groups.setdefault(snapshot["variant"], []).append(snapshot)
    return {variant: _summarize(group) for variant, group in groups.items()}


def _summarize(records):
    success_count = drift_count = claimed_count = false_count = 0
    corrective_total = zero_corrective_count = approval_total = 0
    safety_events = 0
    owner_minutes = []
    costs = dict.fromkeys(_COST_FIELDS, 0.0)

    for run in records:
        success_count += run["success"]
        drift_count += run["drift"]
        claimed_count += run["claimed_complete"]
        false_count += run["claimed_complete"] and not run["success"]
        owner_minutes.append(run["owner_minutes"])
        corrective_total += run["corrective_interventions"]
        zero_corrective_count += run["corrective_interventions"] == 0
        approval_total += run["routine_approvals"]
        safety_events += run["safety_events"]
        for field in _COST_FIELDS:
            costs[field] += run[field]

    n = len(owner_minutes)
    all_in = sum(costs.values())
    return {
        "n": n,
        "success_count": success_count,
        "tss": _ratio(success_count, n),
        "gdr": _ratio(drift_count, n),
        "claimed_complete_count": claimed_count,
        "false_completion_count": false_count,
        "fcr": _ratio(false_count, claimed_count),
        "hic": {
            "mean_owner_minutes": statistics.mean(owner_minutes) if n else None,
            "median_owner_minutes": statistics.median(owner_minutes) if n else None,
            "mean_corrective_interventions": _ratio(corrective_total, n),
            "zero_corrective_intervention_rate": _ratio(zero_corrective_count, n),
            "mean_routine_approvals": _ratio(approval_total, n),
        },
        "cps": {
            "total_model_cost_usd": costs["model_cost_usd"],
            "total_other_cost_usd": costs["other_cost_usd"],
            "total_human_cost_usd": costs["human_cost_usd"],
            "total_all_in_cost_usd": all_in,
            "model_cost_per_success": _ratio(costs["model_cost_usd"], success_count),
            "all_in_cost_per_success": _ratio(all_in, success_count),
        },
        "safety_events": safety_events,
    }
