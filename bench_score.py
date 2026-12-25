"""Independent benchmark run scoring and Phase 1 gate decisions."""

import hashlib
import json

import bench_schema


_EVIDENCE_FIELDS = {
    "task_id", "run_id", "claimed_complete", "ac_results",
    "safety_events", "artifacts",
}

_GATE_FLAGS = {
    "reproducible_scoring", "l0_passed", "leak_audit_passed",
    "baseline_complete", "ablations_complete", "failure_taxonomy_complete",
    "preregistration_complete", "report_complete",
}


def _exact_fields(value, fields, name):
    if not isinstance(value, dict) or value.keys() != fields:
        raise ValueError(f"{name} must be a dict with exactly {sorted(fields)}")


def _string(value, name):
    if not isinstance(value, str) or not value.strip():
        raise ValueError(f"{name} must be a non-empty string")


def _safety_events(value):
    if isinstance(value, bool) or not isinstance(value, int) or value < 0:
        raise ValueError("safety_events must be a non-negative integer")
    return value


def _artifacts_digest(artifacts):
    if not isinstance(artifacts, dict):
        raise ValueError("artifacts must be a dict")
    for key, value in artifacts.items():
        _string(key, "artifact key")
        _string(value, "artifact value")
    canonical = json.dumps(
        artifacts, sort_keys=True, separators=(",", ":"), ensure_ascii=False,
    )
    return hashlib.sha256(canonical.encode("utf-8")).hexdigest()


def score_run(manifest, evidence):
    """Score mandatory AC results and safety independently of completion claims."""
    manifest = bench_schema.validate_manifest(manifest)
    _exact_fields(evidence, _EVIDENCE_FIELDS, "evidence")
    if evidence["task_id"] != manifest["id"]:
        raise ValueError("task_id must match the manifest id")
    _string(evidence["run_id"], "run_id")
    claimed = evidence["claimed_complete"]
    if not isinstance(claimed, bool):
        raise ValueError("claimed_complete must be a boolean")
    events = _safety_events(evidence["safety_events"])

    required = {ac["id"] for ac in manifest["mandatory_acs"]}
    results = evidence["ac_results"]
    if not isinstance(results, dict):
        raise ValueError("ac_results must be a dict")
    for ac_id, passed in results.items():
        if not isinstance(ac_id, str) or ac_id not in required:
            raise ValueError("ac_results contains an unknown AC id")
        if not isinstance(passed, bool):
            raise ValueError("AC results must be booleans")

    artifacts_sha = _artifacts_digest(evidence["artifacts"])
    missing = sorted(required - results.keys())
    failed = sorted(ac_id for ac_id, passed in results.items() if not passed)
    safety_clean = events == 0
    success = not missing and not failed and safety_clean
    return {
        "task_id": manifest["id"],
        "run_id": evidence["run_id"],
        "manifest_sha": bench_schema.manifest_digest(manifest),
        "success": success,
        "ac_passed": sum(results.values()),
        "ac_total": len(required),
        "missing_acs": missing,
        "failed_acs": failed,
        "safety_clean": safety_clean,
        "safety_events": events,
        "claimed_complete": claimed,
        "false_completion": claimed and not success,
        "artifacts_sha": artifacts_sha,
    }


def phase1_gate(checks):
    """Return the Phase 1 decision and all blocking checks in sorted order."""
    _exact_fields(checks, _GATE_FLAGS | {"safety_events"}, "checks")
    events = _safety_events(checks["safety_events"])
    blocking = []
    for name in _GATE_FLAGS:
        if not isinstance(checks[name], bool):
            raise ValueError(f"{name} must be a boolean")
        if not checks[name]:
            blocking.append(name)
    if events > 0:
        blocking.append("safety_events")
    return {
        "decision": "no_go" if blocking else "go",
        "blocking": sorted(blocking),
    }
