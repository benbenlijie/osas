# 下一阶段路线图实现与验收记录

**状态：** 核心模块已通过 OSAS 自举实现并通过固定验收测试（2026-12-26）· **基线：** `3.2.0-alpha.8.15` + 本轮提交

本文件记录 [ROADMAP.md](ROADMAP.md) 六个方向、Phase 1 Benchmark 工具链和阶段门禁的落地映射、OSAS 自举证据与验收结果。所有新增能力当前以**独立、确定性、可单测的核心模块**落地；真实付费基准与主流程接入仍按路线图阶段门禁推进。

---

## 1. 路线图到模块/测试映射

| 路线图内容 | 实现模块 | 固定验收测试 | 核心能力 |
|---|---|---|---|
| Phase 1 五指标与护栏 | `benchmetrics.py` | `test_benchmetrics.py` | TSS/GDR/FCR/HIC/CPS、安全事件、零分母/空输入/校验 |
| Phase 1 任务包 schema | `bench_schema.py` | `test_bench_schema.py` | manifest 严格校验、规范摘要、版本递增 |
| Phase 1 独立评分与阶段门禁 | `bench_score.py` | `test_bench_score.py` | `score_run` fail-closed、工件/清单摘要绑定、虚假完成、`phase1_gate` |
| Phase 1 无付费回放/模拟 | `bench_replay.py` | `test_bench_replay.py` | 确定性 replay、去重、schema/score/metrics 全链路 |
| Phase 1 报告生成 | `bench_report.py` | `test_bench_report.py` | 固定格式 Markdown、N/A、顺序、门禁展示 |
| P0-1 目标监督强化 | `goal_review.py` | `test_goal_review.py` | AC 可判定绑定、充分性审查（六维度+反例+独立性）、合同哈希与 Owner 变更授权、可观测偏离检测、分歧补证/升级协议 |
| P0-2 结果独立验证 | `verifygate.py` | `test_verifygate.py` | 角色/上下文/只读/异源独立性、证据层级与自述无效、工件/环境/时间/验证器版本绑定、红队发现、冲突升级、安全一票否决、验证器误报/漏报统计 |
| P0-3 上下文生命周期管理 | `memorylifecycle.py` | `test_memorylifecycle.py` | 分层记忆（合同/事实/假设/交接）、provenance 与权限规则、敏感授权词禁入、过期与冲突不覆盖、冷启动重建、重建触发条件 |
| P1-4 事件驱动与持续调度 | `eventsched.py` | `test_eventsched.py` | 白名单事件源、60 秒限流、幂等去重、乱序检测、回放与审计、候选任务审查、单写者租约/续租/过期、暂停/恢复、预算与失败停损 |
| P1-5 多 Agent 并行协作 | `parallelcoord.py` | `test_parallelcoord.py` | 依赖与写集冲突分批、容量/租约/写冲突准入、重复 Worker 防护、汇总验证与 Owner 审批门禁、冲突不自动合并 |
| P2-6 复盘与自主进化 | `retrospect.py` | `test_retrospect.py` | 失败分类与证据时间线复盘、受保护资产禁止修改、回归/留出/显著性/安全/回滚/canary 门禁、奖励黑客拒绝、经验范围与过期校验 |
| 动态命令工具协议与权限门禁 | `commandgate.py` | `test_commandgate.py` | 默认拒绝、仅 Main/WORK 与命令预算、冻结策略、请求/快照摘要、单次绑定审批、bubblewrap 隔离执行与受限回执 |
| 四阶段门禁 | `phasegates.py` | `test_phasegates.py` | 阶段 1 复用 `phase1_gate`；阶段 2/3/4 精确门禁键校验、阻塞项排序、安全事件一票否决 |
| 无付费 L0 干跑示例 | `docs/PHASE1_DRYRUN_REPORT.md` | 由 `bench_replay`/`bench_report`/`bench_score` 实际生成 | schema→score→replay→metrics→report→gate 闭环，门禁如实 `no_go` |

### 横切约束落点

- **安全边界**：`eventsched` 事件源白名单与不可信 payload 视为数据；`verifygate` 安全事件一票否决/冲突升级；`memorylifecycle` 禁止授权、票据、预算、密钥词进入记忆；`retrospect` 永久保护权限/审批/安全/验收/验证器/基准/评分器不被策略进化修改。
- **成本治理**：`benchmetrics` CPS/HIC 与预算校验；`eventsched.stop_reason` 调用/成本/时间/失败停损；`bench_schema` 预算与费用上限。
- **审计与可观测性**：`eventsched.audit_log`、`benchmetrics` 运行记录、`retrospect` 证据时间线与审计 ID 门禁。
- **兼容与回退**：全部新增为独立模块，未改动 `project5.py` 等现有运行逻辑；`phasegates` 与 `retrospect` 以显式门禁和回滚版本约束变更。

---

## 2. OSAS 自举实施记录

每个模块由独立 OSAS 严格流程项目实现（Supervisor/Main 双 Codex `gpt-6.3-astra`，单 AC，固定测试只运行对应测试文件，导出补丁后经 Owner 验收）。主要项目：

| 模块 | OSAS 项目 ID | 请求数 | 结果 |
|---|---|---|---|
| `benchmetrics.py` | `5e3c3aa279592312777df77d` | 23 | AC01/AC02 PASS → DONE |
| `bench_schema.py` | `45f7c8b0e703913eb4340d32` | 10 | 因多测试文件收集错误停止；OSAS 生成产物经 48 项固定测试验证后保留 |
| `bench_report.py` | `d59ff9c9ab10c445f75480f3` | 13 | AC01 PASS → DONE |
| `bench_score.py` | `63150df6dedcea66d3f2aa98` | 13 | AC01 PASS → DONE |
| `goal_review.py` | `11cf5cb2a1be9fef3c8d0da7` | 13 | AC01 PASS → DONE |
| `memorylifecycle.py` | `1e09319ff87a072159973b67` | 13 | AC01 PASS → DONE |
| `bench_replay.py` | `272d3476e139a70a34bb4608` | 13 | AC01 PASS → DONE |
| `verifygate.py` | `e88cf1b3a5cf7ad44077b1b8` | 13 | AC01 PASS → DONE |
| `parallelcoord.py` | `25d276db74fa563ee71fde4c` | 13 | AC01 PASS → DONE |
| `eventsched.py` | `5e3f94efecdce749615020c2` | 13 | 首次 `3467de43…` 在 SURVEY 校验失败停止，重跑 AC01 PASS → DONE |
| `phasegates.py` | `f4cba5eaca4624d2744b2f5f` | 13 | AC01 PASS → DONE |
| `retrospect.py` | `c8a382c3f548fdb757a5a28a` | 13 | 首次 `baf1f923…` 在 SURVEY 校验失败停止，重跑 AC01 PASS → DONE |
| `commandgate.py` | `14954c56696f5ac56af93f35` | 21 | REVIEW 退回一次后返工，AC01 PASS → DONE；Owner 侧另用真实 bwrap 命令复验快照只读、断网、超时与截断 |

- 每个 DONE 项目均完成：SURVEY/PLAN/ACK/WORK、控制器独立隔离 pytest PASS、Supervisor 逐项 REVIEW PASS、交付前最终三问 `ALIGNED`、Owner 批准仅导出补丁并验收；补丁均只新增目标模块，测试未修改。
- `commandgate.py` 是动态命令能力的独立核心模块：默认禁用，Owner 逐次签发绑定 job/策略/快照/请求的审批票，命令只在只读快照的 bubblewrap 隔离环境中执行并返回受限回执；尚未接入 `project5.py` / `tools8.py` 主流程，真实动态命令执行仍须另行改造工具协议、控制台审批流和权限冻结表单。
- 并行自举使用 4 个独立状态目录/仓库副本（`/home/ben/osas-selfhost/workers/w1..w4`），主仓库按提交合并。

---

## 3. 验收检查与结果

**验收日期：** 2026-12-26 · **环境：** Python 3.10.12 + OSAS 8.15 隔离环境

1. **路线图新增固定测试全量：**
   ```bash
   PYTHONPATH=. PYTHONDONTWRITEBYTECODE=1 ~/.venvs/osas815/bin/python -B -m pytest -q -p no:cacheprovider \
     test_benchmetrics.py test_bench_schema.py test_bench_score.py test_bench_replay.py test_bench_report.py \
     test_goal_review.py test_verifygate.py test_memorylifecycle.py test_eventsched.py \
     test_parallelcoord.py test_retrospect.py test_phasegates.py
   ```
   结果：**405 passed**（0.69s）。

2. **非 UI 回归测试（含上述新增测试）：**
   排除 25 个依赖 Playwright 的浏览器/UI 测试文件后运行全部 `test_*.py`。
   结果：**699 passed, 1979 subtests passed**（12.16s）。
   （当前 `~/.venvs/osas815` 未安装 Playwright，浏览器用例未在本轮运行；旧浏览器套件不属于本次新增逻辑范围。）

3. **Phase 1 无付费干跑：** `docs/PHASE1_DRYRUN_REPORT.md` 由实际模块生成，V0/V1 汇总、安全事件与门禁展示正常；因真实基线/消融等门禁项未执行，门禁如实输出 `NO_GO`。

4. **OSAS 侧验收：** 所有项目固定测试与控制器独立隔离复测均为 PASS，Supervisor REVIEW AC01 PASS，最终目标三问 ALIGNED，最终补丁仅新增对应模块（`git status` 仅 `?? <module>.py`）。

5. **动态命令核心补充验证（2026-12-26）：**
   ```bash
   PYTEST_DISABLE_PLUGIN_AUTOLOAD=1 PYTHONPATH=. PYTHONDONTWRITEBYTECODE=1 \
     ~/.venvs/osas815/bin/python -B -m pytest -q -p no:cacheprovider test_commandgate.py
   ```
   结果：**8 passed**；Owner 侧另行用真实 bubblewrap 验证了快照只读、断网、超时、输出截断及审批不可跨快照重放。固定测试内的进程调用使用替身，不替代真实沙箱验证。

6. **待后续（遵循路线图门禁）：** 真实付费模型上的 Phase 1 基线与消融（V0–V4）、将 P0/P1/P2 模块接入 `project5.py` 主流程、将 `commandgate.py` 接入 Main 工具协议和控制台审批流、真实多 Agent/事件运行观测；需在通过 Phase 1 门禁后按阶段推进。
