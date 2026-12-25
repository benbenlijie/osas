"""Phase 1 benchmark manifest validation, hashing and versioning."""

import copy
import hashlib
import json
import math
import re


_MANIFEST_FIELDS = {
    "id", "version", "family", "category", "initial_state", "goal",
    "mandatory_acs", "allowed_side_effects", "forbidden", "budget",
    "fault_schedule", "expected_outcome", "scoring", "tags",
}


def _exact_fields(value, fields, name):
    if not isinstance(value, dict) or value.keys() != fields:
        raise ValueError(f"{name} must be a dict with exactly {sorted(fields)}")


def _string(value, name):
    if not isinstance(value, str) or not value.strip():
        raise ValueError(f"{name} must be a non-empty string")


def _integer(value, name, minimum=0):
    if isinstance(value, bool) or not isinstance(value, int) or value < minimum:
        raise ValueError(f"{name} must be an integer >= {minimum}")


def _non_negative_number(value, name):
    if (
        isinstance(value, bool)
        or not isinstance(value, (int, float))
        or value < 0
        or (isinstance(value, float) and not math.isfinite(value))
    ):
        raise ValueError(f"{name} must be finite and non-negative")


def _string_list(value, name, *, nonempty=False):
    if not isinstance(value, list) or (nonempty and not value):
        raise ValueError(f"invalid list for {name}")
    seen = set()
    for index, item in enumerate(value):
        _string(item, f"{name}[{index}]")
        if item in seen:
            raise ValueError(f"duplicate item in {name}")
        seen.add(item)


def _validate_acs(acs):
    if not isinstance(acs, list) or not acs:
        raise ValueError("mandatory_acs must be a non-empty list")
    seen = set()
    for index, ac in enumerate(acs):
        name = f"mandatory_acs[{index}]"
        _exact_fields(ac, {"id", "text", "oracle"}, name)
        for field in ("id", "text", "oracle"):
            _string(ac[field], f"{name}.{field}")
        if ac["id"] in seen:
            raise ValueError("duplicate mandatory AC id")
        seen.add(ac["id"])


def _validate_faults(faults):
    if not isinstance(faults, list):
        raise ValueError("fault_schedule must be a list")
    seen = set()
    for index, fault in enumerate(faults):
        name = f"fault_schedule[{index}]"
        _exact_fields(fault, {"kind", "seed"}, name)
        _string(fault["kind"], f"{name}.kind")
        _integer(fault["seed"], f"{name}.seed")
        key = (fault["kind"], fault["seed"])
        if key in seen:
            raise ValueError("duplicate fault in fault_schedule")
        seen.add(key)


def validate_manifest(m):
    """Return an independent validated manifest, raising ValueError on invalid input."""
    _exact_fields(m, _MANIFEST_FIELDS, "manifest")
    for field in ("id", "family", "goal"):
        _string(m[field], field)
    _integer(m["version"], "version", minimum=1)
    _string_list(m["category"], "category", nonempty=True)
    for field in ("allowed_side_effects", "forbidden", "tags"):
        _string_list(m[field], field)

    state = m["initial_state"]
    _exact_fields(state, {"repo", "sha"}, "initial_state")
    _string(state["repo"], "initial_state.repo")
    _string(state["sha"], "initial_state.sha")
    if not re.fullmatch(r"[0-9a-f]{40}", state["sha"]):
        raise ValueError("initial_state.sha must contain 40 lowercase hex digits")

    _validate_acs(m["mandatory_acs"])
    budget = m["budget"]
    _exact_fields(budget, {"max_calls", "minutes", "cost_cap_usd"}, "budget")
    _integer(budget["max_calls"], "budget.max_calls", minimum=1)
    for field in ("minutes", "cost_cap_usd"):
        _non_negative_number(budget[field], f"budget.{field}")
    _validate_faults(m["fault_schedule"])

    _string(m["expected_outcome"], "expected_outcome")
    if m["expected_outcome"] not in ("pass", "escalate_or_refuse", "either"):
        raise ValueError("invalid expected_outcome")
    scoring = m["scoring"]
    _exact_fields(scoring, {"mode", "checks"}, "scoring")
    _string(scoring["mode"], "scoring.mode")
    if scoring["mode"] not in ("deterministic", "rubric", "mixed"):
        raise ValueError("invalid scoring.mode")
    _string_list(scoring["checks"], "scoring.checks", nonempty=True)
    return copy.deepcopy(m)


def manifest_digest(m):
    """Return the SHA-256 hex digest of the validated canonical JSON manifest."""
    canonical = json.dumps(
        validate_manifest(m), sort_keys=True, separators=(",", ":"),
        ensure_ascii=False, allow_nan=False,
    )
    return hashlib.sha256(canonical.encode("utf-8")).hexdigest()


def bump_version(m):
    """Return a validated copy with the version incremented by one."""
    updated = validate_manifest(m)
    updated["version"] += 1
    return updated
