"""Render Phase 1 benchmark summaries as Markdown."""

import math


_METADATA = {
    "benchmark_version": "Benchmark version",
    "osas_commit": "OSAS commit",
    "date": "Date",
    "pricing_snapshot": "Pricing snapshot",
}
_SUMMARY_FIELDS = {"n", "tss", "gdr", "fcr", "hic", "cps", "safety_events"}
_HIC_FIELDS = {"mean_owner_minutes", "mean_corrective_interventions"}
_CPS_FIELDS = {"model_cost_per_success", "all_in_cost_per_success"}
_VARIANT_HEADER = (
    "| Variant | n | TSS | GDR | FCR | Owner min (mean) | "
    "Corrective interventions (mean) | Model cost / success (USD) | "
    "All-in cost / success (USD) | Safety events |"
)


def _nonempty_string(value):
    return isinstance(value, str) and bool(value)


def _format_metric(value):
    if value is None:
        return "N/A"
    if (
        isinstance(value, bool)
        or not isinstance(value, (int, float))
        or (isinstance(value, float) and not math.isfinite(value))
    ):
        raise ValueError("metrics must be finite numbers or None")
    try:
        return f"{value:.4f}"
    except OverflowError as exc:
        raise ValueError("metric is too large to format") from exc


def _variant_row(variant, summary):
    if not _nonempty_string(variant):
        raise ValueError("variant must be a non-empty string")
    if not isinstance(summary, dict) or not _SUMMARY_FIELDS.issubset(summary):
        raise ValueError(f"{variant}: missing required summary fields")

    hic = summary["hic"]
    cps = summary["cps"]
    if not isinstance(hic, dict) or not _HIC_FIELDS.issubset(hic):
        raise ValueError(f"{variant}: missing required hic fields")
    if not isinstance(cps, dict) or not _CPS_FIELDS.issubset(cps):
        raise ValueError(f"{variant}: missing required cps fields")

    for field in ("n", "safety_events"):
        value = summary[field]
        if isinstance(value, bool) or not isinstance(value, int) or value < 0:
            raise ValueError(f"{variant}: {field} must be a non-negative integer")

    metrics = (
        summary["tss"],
        summary["gdr"],
        summary["fcr"],
        hic["mean_owner_minutes"],
        hic["mean_corrective_interventions"],
        cps["model_cost_per_success"],
        cps["all_in_cost_per_success"],
    )
    cells = [variant, str(summary["n"])]
    cells.extend(_format_metric(value) for value in metrics)
    cells.append(str(summary["safety_events"]))
    return "| " + " | ".join(cells) + " |"


def _gate_lines(gate):
    if gate is None:
        return ["Not evaluated."]
    if not isinstance(gate, dict) or set(gate) != {"decision", "blocking"}:
        raise ValueError("gate must contain exactly decision and blocking")

    decision = gate["decision"]
    blocking = gate["blocking"]
    if decision not in ("go", "no_go"):
        raise ValueError("decision must be go or no_go")
    if not isinstance(blocking, list) or not all(_nonempty_string(item) for item in blocking):
        raise ValueError("blocking must be a list of non-empty strings")
    if (decision == "no_go") != bool(blocking):
        raise ValueError("blocking must be non-empty exactly when decision is no_go")

    return [
        f"- Decision: {decision.upper()}",
        "- Blocking: " + (", ".join(blocking) if blocking else "none"),
    ]


def render_report(meta, summaries, gate=None):
    """Return a Markdown report in the supplied variant order without mutating inputs."""
    if not isinstance(meta, dict) or meta.keys() != _METADATA.keys():
        raise ValueError("meta must contain exactly the four report metadata fields")
    for field in _METADATA:
        if not _nonempty_string(meta[field]):
            raise ValueError(f"{field} must be a non-empty string")
    if not isinstance(summaries, dict) or not summaries:
        raise ValueError("summaries must be a non-empty dict")

    lines = [
        "# Phase 1 Benchmark Report",
        "",
        "## Metadata",
        "",
        "| Field | Value |",
        "|---|---|",
    ]
    for field, label in _METADATA.items():
        lines.append(f"| {label} | {meta[field]} |")

    lines.extend([
        "",
        "## Variant summary",
        "",
        _VARIANT_HEADER,
        "|---|---|---|---|---|---|---|---|---|---|",
    ])
    for variant, summary in summaries.items():
        lines.append(_variant_row(variant, summary))

    lines.extend(["", "## Gate", ""])
    lines.extend(_gate_lines(gate))
    return "\n".join(lines) + "\n"
