"""Freeze and verify paired Phase 1 benchmark runs."""

import copy
import hashlib
import json
import re

from bench_schema import manifest_digest, validate_manifest


_PLAN_FIELDS = {"model", "osas_commit", "runs", "digest"}
_RUN_FIELDS = {"task_id", "seed", "variant", "manifest_sha", "budget"}
_BUDGET_FIELDS = {"max_calls", "minutes", "cost_cap_usd"}


def _canonical(value):
    return json.dumps(
        value, sort_keys=True, separators=(",", ":"),
        ensure_ascii=False, allow_nan=False,
    ).encode("utf-8")


def _validate_seed(seed):
    if type(seed) is not int or seed < 0:
        raise ValueError("seed must be a non-negative integer")


def freeze_plan(manifests, seeds, model, osas_commit):
    """Return a deterministic snapshot of all task and seed pairs."""
    if not isinstance(manifests, list) or not manifests:
        raise ValueError("manifests must be a non-empty list")
    if not isinstance(seeds, list) or not seeds:
        raise ValueError("seeds must be a non-empty list")
    if not isinstance(model, str) or not model.strip():
        raise ValueError("model must be a non-empty string")
    if not isinstance(osas_commit, str) or not re.fullmatch(r"[0-9a-f]{40}", osas_commit):
        raise ValueError("osas_commit must contain 40 lowercase hex digits")

    for seed in seeds:
        _validate_seed(seed)
    if len(set(seeds)) != len(seeds):
        raise ValueError("duplicate seed")
    ordered_seeds = sorted(seeds)

    tasks = {}
    for manifest in manifests:
        task = validate_manifest(manifest)
        if task["id"] in tasks:
            raise ValueError("duplicate task id")
        tasks[task["id"]] = task

    runs = []
    pair_index = 0
    for task_id in sorted(tasks):
        task = tasks[task_id]
        manifest_sha = manifest_digest(task)
        for seed in ordered_seeds:
            variants = ("V0", "V1") if pair_index % 2 == 0 else ("V1", "V0")
            for variant in variants:
                runs.append({
                    "task_id": task_id,
                    "seed": seed,
                    "variant": variant,
                    "manifest_sha": manifest_sha,
                    "budget": copy.deepcopy(task["budget"]),
                })
            pair_index += 1

    plan = {"model": model, "osas_commit": osas_commit, "runs": runs}
    plan["digest"] = hashlib.sha256(_canonical(plan)).hexdigest()
    return plan


def verify_plan(plan, manifests):
    """Rebuild the plan from its seed set and the supplied manifests."""
    if not isinstance(plan, dict) or plan.keys() != _PLAN_FIELDS:
        raise ValueError("invalid plan fields")
    if not isinstance(plan["digest"], str) or not re.fullmatch(r"[0-9a-f]{64}", plan["digest"]):
        raise ValueError("invalid plan digest")
    runs = plan["runs"]
    if not isinstance(runs, list) or not runs:
        raise ValueError("runs must be a non-empty list")

    seeds = set()
    for run in runs:
        if not isinstance(run, dict) or run.keys() != _RUN_FIELDS:
            raise ValueError("invalid run fields")
        if not all(isinstance(run[key], str) for key in ("task_id", "variant", "manifest_sha")):
            raise ValueError("invalid run identifiers")
        _validate_seed(run["seed"])
        seeds.add(run["seed"])
        budget = run["budget"]
        if not isinstance(budget, dict) or budget.keys() != _BUDGET_FIELDS:
            raise ValueError("invalid budget fields")
        if any(type(value) not in (int, float) for value in budget.values()):
            raise ValueError("invalid budget values")

    if not isinstance(manifests, list) or len(runs) != 2 * len(manifests) * len(seeds):
        raise ValueError("invalid number of paired runs")
    expected = freeze_plan(manifests, list(seeds), plan["model"], plan["osas_commit"])
    # Canonical JSON distinguishes numeric types that compare equal in Python.
    if _canonical(plan) != _canonical(expected):
        raise ValueError("plan does not match the frozen runs and digest")
    return True
