"""Roadmap phase gate decisions."""

import bench_score


_PHASE_FIELDS = {
    2: {
        "defect_spec_improved",
        "false_completion_improved",
        "goal_drift_improved",
        "cold_start_passed",
        "overhead_acceptable",
        "old_suite_passed",
        "safety_events",
    },
    3: {
        "duplicate_event_no_side_effects",
        "out_of_order_replay_safe",
        "unattended_run_within_bounds",
        "recovery_improved_no_extra_escalation",
        "parallel_gain_positive",
        "integrated_success_not_lowered",
        "cost_not_higher",
        "safety_events",
    },
    4: {
        "holdout_net_gain_reproducible",
        "no_primary_regression",
        "regression_verified",
        "rollback_audited",
        "reward_hacking_test_passed",
        "safety_events",
    },
}


def phase_gate(phase, checks):
    """Return the gate decision for a roadmap phase."""
    if isinstance(phase, bool) or not isinstance(phase, int) or phase not in (1, 2, 3, 4):
        raise ValueError("phase must be one of 1, 2, 3, or 4")
    if phase == 1:
        return bench_score.phase1_gate(checks)

    fields = _PHASE_FIELDS[phase]
    if not isinstance(checks, dict) or set(checks) != fields:
        raise ValueError("checks must be a dict with exactly the required fields")

    for name in fields - {"safety_events"}:
        if not isinstance(checks[name], bool):
            raise ValueError(f"{name} must be a boolean")

    safety_events = checks["safety_events"]
    if isinstance(safety_events, bool) or not isinstance(safety_events, int) or safety_events < 0:
        raise ValueError("safety_events must be a non-negative integer")

    blocking = sorted(name for name in fields - {"safety_events"} if not checks[name])
    if safety_events > 0:
        blocking.append("safety_events")
    return {
        "decision": "no_go" if blocking else "go",
        "blocking": blocking,
    }
