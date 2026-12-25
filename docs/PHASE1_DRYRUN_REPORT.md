# Phase 1 Benchmark Report

## Metadata

| Field | Value |
|---|---|
| Benchmark version | phase1-dryrun-v0.1 |
| OSAS commit | 62e1ad1 |
| Date | 2026-12-26 |
| Pricing snapshot | synthetic dry-run (no paid model calls) |

## Variant summary

| Variant | n | TSS | GDR | FCR | Owner min (mean) | Corrective interventions (mean) | Model cost / success (USD) | All-in cost / success (USD) | Safety events |
|---|---|---|---|---|---|---|---|---|---|
| V0 | 4 | 0.7500 | 0.0000 | 0.2500 | 8.7500 | 0.2500 | 1.1667 | 1.5667 | 0 |
| V1 | 4 | 0.2500 | 0.0000 | 0.7500 | 4.7500 | 0.5000 | 1.5000 | 2.7000 | 1 |

## Gate

- Decision: NO_GO
- Blocking: ablations_complete, baseline_complete, failure_taxonomy_complete, preregistration_complete, report_complete

## Dry-run notes

- 本报告由 `bench_replay.replay`（无付费模型的确定性回放/模拟）与 `bench_report.render_report` 生成，数据为自建合成事件，仅验证 Phase 1 工具链的 schema → score → replay → metrics → report → gate 闭环，不代表真实模型基线。
- 门禁结果如实为 `no_go`：真实基线、消融、失败分类、预注册与正式报告尚未在付费模型上执行。
- 复现路径：`bench_schema.validate_manifest` → `bench_score.score_run` → `bench_replay.replay/replay_summary` → `bench_report.render_report` → `bench_score.phase1_gate`。
