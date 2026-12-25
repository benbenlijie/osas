"""Owner-provided acceptance tests for bench_report.py (Markdown report generator)."""

import copy
import math

import pytest

import benchmetrics
import bench_report


def meta(**overrides):
    base = {
        "benchmark_version": "phase1-v0.1",
        "osas_commit": "94d0a24",
        "date": "2026-12-25",
        "pricing_snapshot": "2026-12-01",
    }
    base.update(overrides)
    return base


def run(**overrides):
    base = dict(
        task_id="t1", variant="V0", success=True, claimed_complete=True, drift=False,
        owner_minutes=10.0, corrective_interventions=0, routine_approvals=1,
        model_cost_usd=1.0, other_cost_usd=0.5, human_cost_usd=2.0, safety_events=0,
    )
    base.update(overrides)
    return base


def summaries():
    rows = [
        run(task_id="t1", variant="V0", success=True),
        run(task_id="t2", variant="V0", success=False, claimed_complete=True, drift=True,
            owner_minutes=20.0, corrective_interventions=2, routine_approvals=0,
            model_cost_usd=3.0, other_cost_usd=1.5, human_cost_usd=0.0),
        run(task_id="t3", variant="V1", success=False, claimed_complete=False, drift=False,
            owner_minutes=5.0, model_cost_usd=2.0, other_cost_usd=0.5, human_cost_usd=1.0),
    ]
    return benchmetrics.summarize_by_variant(rows)


def test_report_contains_metadata_variant_metrics_and_gate():
    text = bench_report.render_report(meta(), summaries(), {"decision": "go", "blocking": []})
    assert text.startswith("# Phase 1 Benchmark Report\n")
    assert "| Benchmark version | phase1-v0.1 |" in text
    assert "| OSAS commit | 94d0a24 |" in text
    assert "| Date | 2026-12-25 |" in text
    assert "| Pricing snapshot | 2026-12-01 |" in text
    assert "| Variant | n | TSS | GDR | FCR | Owner min (mean) | Corrective interventions (mean) | Model cost / success (USD) | All-in cost / success (USD) | Safety events |" in text
    v0 = [line for line in text.splitlines() if line.startswith("| V0 |")]
    v1 = [line for line in text.splitlines() if line.startswith("| V1 |")]
    assert len(v0) == 1 and len(v1) == 1
    assert "| V0 | 2 | 0.5000 | 0.5000 | 0.5000 | 15.0000 | 1.0000 | 4.0000 | 8.0000 | 0 |" in v0[0]
    # V1: n=1, TSS=0, GDR=0, FCR=None, owner=5, corrections=0, model/success=None, all-in/success=None
    assert "| V1 | 1 | 0.0000 | 0.0000 | N/A | 5.0000 | 0.0000 | N/A | N/A | 0 |" in v1[0]
    assert "Decision: GO" in text
    assert "Blocking: none" in text
    assert text.endswith("\n")


def test_report_gate_no_go_and_not_evaluated():
    text = bench_report.render_report(meta(), summaries(), {"decision": "no_go", "blocking": ["l0_passed", "safety_events"]})
    assert "Decision: NO_GO" in text
    assert "Blocking: l0_passed, safety_events" in text
    text2 = bench_report.render_report(meta(), summaries())
    assert "Not evaluated" in text2


def test_report_preserves_variant_order_and_does_not_mutate_inputs():
    s = {"V2": benchmetrics.summarize_runs([run(variant="V2")]), "V0": benchmetrics.summarize_runs([run(variant="V0")])}
    before = copy.deepcopy(s)
    text = bench_report.render_report(meta(), s, None)
    assert s == before
    assert text.index("| V2 |") < text.index("| V0 |")


def test_report_formats_empty_summary_as_na():
    empty = benchmetrics.summarize_runs([])
    text = bench_report.render_report(meta(), {"V0": empty})
    assert "| V0 | 0 | N/A | N/A | N/A | N/A | N/A | N/A | N/A | 0 |" in text


@pytest.mark.parametrize(
    "bad_meta",
    [
        {"benchmark_version": ""},
        {"osas_commit": 1},
        {"date": ""},
        {"pricing_snapshot": None},
        {"unknown": "x"},
    ],
)
def test_invalid_meta_rejected(bad_meta):
    with pytest.raises(ValueError):
        bench_report.render_report(meta(**bad_meta), summaries())


def test_invalid_summaries_and_gate_rejected():
    for bad in (None, [], {}, {"": summaries()["V0"]}, {"V0": {}}):
        with pytest.raises(ValueError):
            bench_report.render_report(meta(), bad)
    with pytest.raises(ValueError):
        bench_report.render_report(meta(), summaries(), {"decision": "maybe", "blocking": []})
    with pytest.raises(ValueError):
        bench_report.render_report(meta(), summaries(), {"decision": "go", "blocking": ["x"]})
    with pytest.raises(ValueError):
        bench_report.render_report(meta(), summaries(), {"decision": "no_go", "blocking": []})
    with pytest.raises(ValueError):
        bench_report.render_report(meta(), summaries(), {"decision": "go", "blocking": [], "extra": 1})


def test_metadata_table_order_is_fixed():
    text = bench_report.render_report(meta(), summaries())
    idx = [text.index(x) for x in ("| Benchmark version |", "| OSAS commit |", "| Date |", "| Pricing snapshot |")]
    assert idx == sorted(idx)
