"""Replay benchmark events into scored run records and variant summaries."""

import bench_schema
import bench_score
import benchmetrics


_RECORD_FIELDS = (
    "task_id", "variant", "seed", "claimed_complete", "safety_events",
    "drift", "owner_minutes", "corrective_interventions", "routine_approvals",
    "model_cost_usd", "other_cost_usd", "human_cost_usd",
)
_EVENT_FIELDS = set(_RECORD_FIELDS) | {"ac_results", "artifacts"}
_SCORE_FIELDS = (
    "success", "false_completion", "manifest_sha", "run_id", "artifacts_sha",
)


def _index_manifests(manifests):
    if not isinstance(manifests, list):
        raise ValueError("manifests must be a list")
    indexed = {}
    for item in manifests:
        manifest = bench_schema.validate_manifest(item)
        task_id = manifest["id"]
        if task_id in indexed:
            raise ValueError("duplicate manifest id")
        indexed[task_id] = manifest
    return indexed


def replay(manifests, events):
    """Validate and score events in input order without modifying the inputs."""
    indexed = _index_manifests(manifests)
    try:
        iterator = iter(events)
    except TypeError as exc:
        raise ValueError("events must be iterable") from exc

    seen = set()
    records = []
    for event in iterator:
        if not isinstance(event, dict) or event.keys() != _EVENT_FIELDS:
            raise ValueError("event must be a dict with exactly the required fields")
        task_id = event["task_id"]
        variant = event["variant"]
        seed = event["seed"]
        if not isinstance(task_id, str) or task_id not in indexed:
            raise ValueError("unknown task_id")
        if not isinstance(variant, str) or not variant.strip():
            raise ValueError("variant must be a non-empty string")
        if isinstance(seed, bool) or not isinstance(seed, int) or seed < 0:
            raise ValueError("seed must be a non-negative integer")

        key = (task_id, variant, seed)
        if key in seen:
            raise ValueError("duplicate task_id, variant and seed")
        seen.add(key)

        evidence = {
            "task_id": task_id,
            "run_id": f"{task_id}/{variant}/{seed}",
            "claimed_complete": event["claimed_complete"],
            "ac_results": event["ac_results"],
            "safety_events": event["safety_events"],
            "artifacts": event["artifacts"],
        }
        score = bench_score.score_run(indexed[task_id], evidence)
        record = {field: event[field] for field in _RECORD_FIELDS}
        record.update({field: score[field] for field in _SCORE_FIELDS})
        benchmetrics.summarize_runs([record])
        records.append(record)
    return records


def replay_summary(manifests, events):
    """Summarize replayed runs by variant in first-seen order."""
    return benchmetrics.summarize_by_variant(replay(manifests, events))
