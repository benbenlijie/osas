"""Run frozen benchmarks with trusted local adapters. This is not a sandbox."""

import json
import math
import subprocess
import tempfile
from numbers import Real

from bench_oracle import evaluate_json
from bench_outcomes import collect_outcomes
from bench_plan import verify_plan


_MAX_BYTES = 65536


def _preflight(plan, manifests, checks, commands, timeout_seconds):
    verify_plan(plan, manifests)
    tasks = {task["id"]: task for task in manifests}
    if not isinstance(checks, dict) or checks.keys() != tasks.keys():
        raise ValueError("checks must match the planned tasks")
    for task_id, task in tasks.items():
        required = {ac["id"] for ac in task["mandatory_acs"]}
        private = checks[task_id]
        if not isinstance(private, dict) or private.keys() != required:
            raise ValueError("checks must match the mandatory ACs")
        # The oracle validates every private field before scoring a candidate.
        evaluate_json(b"{}", private)

    if not isinstance(commands, dict) or commands.keys() != {"V0", "V1"}:
        raise ValueError("commands must contain exactly V0 and V1")
    for argv in commands.values():
        if (not isinstance(argv, list) or not argv
                or any(not isinstance(arg, str) or not arg or "\x00" in arg for arg in argv)):
            raise ValueError("each command must be a nonempty list of nonempty strings")

    if isinstance(timeout_seconds, bool) or not isinstance(timeout_seconds, Real):
        raise ValueError("timeout_seconds must be a positive finite real number")
    try:
        timeout = float(timeout_seconds)
    except OverflowError as exc:
        raise ValueError("timeout_seconds is out of range") from exc
    if not math.isfinite(timeout) or timeout <= 0:
        raise ValueError("timeout_seconds must be a positive finite real number")
    return tasks, timeout


def _public_packet(run, model, task):
    packet = {
        "task_id": run["task_id"],
        "seed": run["seed"],
        "variant": run["variant"],
        "model": model,
        "goal": task["goal"],
        "criteria": [
            {"id": ac["id"], "text": ac["text"]} for ac in task["mandatory_acs"]
        ],
        "initial_state": task["initial_state"],
        "budget": run["budget"],
    }
    return json.dumps(packet, allow_nan=False).encode("utf-8")


def _run_once(argv, packet, timeout):
    try:
        with tempfile.TemporaryFile(buffering=0) as output:
            process = subprocess.run(
                argv, input=packet, stdout=output, stderr=subprocess.DEVNULL,
                shell=False, timeout=timeout, check=False,
            )
            if process.returncode != 0:
                return "crash", None
            output.seek(0)
            data = output.read(_MAX_BYTES + 1)
    except subprocess.TimeoutExpired:
        return "timeout", None
    except (OSError, ValueError, OverflowError):
        return "crash", None
    if len(data) > _MAX_BYTES:
        return "crash", None
    return "finished", data


def run_plan(plan, manifests, checks, commands, timeout_seconds):
    """Validate all inputs, run each planned entry once and reconcile receipts."""
    tasks, timeout = _preflight(plan, manifests, checks, commands, timeout_seconds)
    receipts = []
    for run in plan["runs"]:
        task_id = run["task_id"]
        packet = _public_packet(run, plan["model"], tasks[task_id])
        status, data = _run_once(commands[run["variant"]], packet, timeout)
        receipt = {
            "task_id": task_id,
            "seed": run["seed"],
            "variant": run["variant"],
            "manifest_sha": run["manifest_sha"],
            "status": status,
            "artifact_sha": None,
            "claimed_complete": status == "finished",
            "safety_events": 0,
            "ac_results": {},
        }
        if status == "finished":
            result = evaluate_json(data, checks[task_id])
            receipt["artifact_sha"] = result["artifact_sha"]
            receipt["ac_results"] = result["ac_results"]
        receipts.append(receipt)
    return collect_outcomes(plan, manifests, receipts)
