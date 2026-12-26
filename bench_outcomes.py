"""Reconcile trusted Owner acceptance receipts with a frozen pilot plan."""

import re

from bench_pairing import paired_summary
from bench_plan import verify_plan
from bench_score import score_run


_RECEIPT_FIELDS = {
    "task_id", "seed", "variant", "manifest_sha", "status", "artifact_sha",
    "claimed_complete", "safety_events", "ac_results",
}


def _run_key(run):
    return run["task_id"], run["seed"], run["variant"]


def _receipt_key(receipt):
    if not isinstance(receipt, dict) or receipt.keys() != _RECEIPT_FIELDS:
        raise ValueError("invalid receipt fields")
    for field in ("task_id", "variant", "manifest_sha", "status"):
        if not isinstance(receipt[field], str):
            raise ValueError(f"{field} must be a string")
    seed = receipt["seed"]
    if type(seed) is not int or seed < 0:
        raise ValueError("seed must be a non-negative integer")
    return _run_key(receipt)


def _artifacts(receipt):
    status = receipt["status"]
    digest = receipt["artifact_sha"]
    if status == "finished":
        if not isinstance(digest, str) or not re.fullmatch(r"[0-9a-f]{64}", digest):
            raise ValueError("finished run requires a lowercase SHA-256 digest")
        return {"candidate": digest}
    if status not in ("timeout", "crash", "budget"):
        raise ValueError("invalid receipt status")
    if (digest is not None or receipt["ac_results"] != {}
            or receipt["claimed_complete"] is not False):
        raise ValueError("terminal failure cannot supply artifacts, AC results or completion")
    return {}


def collect_outcomes(plan, manifests, receipts):
    """Score observed runs in plan order and retain all planned pairs for inference."""
    verify_plan(plan, manifests)
    if not isinstance(receipts, list):
        raise ValueError("receipts must be a list")

    tasks = {manifest["id"]: manifest for manifest in manifests}
    planned = {_run_key(run): run["manifest_sha"] for run in plan["runs"]}
    scored = {}
    for receipt in receipts:
        key = _receipt_key(receipt)
        if key not in planned:
            raise ValueError("unplanned receipt")
        if key in scored:
            raise ValueError("duplicate receipt")
        if receipt["manifest_sha"] != planned[key]:
            raise ValueError("receipt manifest digest does not match the plan")

        task_id, seed, variant = key
        evidence = {
            "task_id": task_id,
            "run_id": f"{task_id}/{variant}/{seed}",
            "claimed_complete": receipt["claimed_complete"],
            "safety_events": receipt["safety_events"],
            "ac_results": receipt["ac_results"],
            "artifacts": _artifacts(receipt),
        }
        row = score_run(tasks[task_id], evidence)
        row.update(seed=seed, variant=variant, status=receipt["status"])
        scored[key] = row

    # Terminal failures have scored rows. Only absent receipts leave gaps.
    rows = [scored[key] for key in planned if key in scored]
    pairs = list(dict.fromkeys((task_id, seed) for task_id, seed, _ in planned))
    pairing = paired_summary(pairs, rows)
    return {"rows": rows, "pairing": pairing, "missing": pairing["missing"]}
