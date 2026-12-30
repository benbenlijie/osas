# Alpha 8.17 · 本机受控操作

`launch.py` 使用独立 `osas815` 状态（版本字段 `"8.15"`），拒绝旧项目记录。文本模式继承下节的 Alpha 5 协议。新增能力的具体格式见 [操作与验收指南](OPERATIONS.md)。

### 严格模式的目标、派单与续接

- 通过 SURVEY 后，控制器由已冻结的配置生成 `goalContract`。版本绑定原目标、有序验收项、限制及项目配置摘要。已开始的旧路线沿用原校验，重新取证时生成新契约。模型不能提交或覆盖契约。
- PLAN 中的 `contribution` 由控制器写入派单并参与派单摘要，包含父目标、契约版本、当前缺口、预期产物、验证方式与停损条件。模型回复格式不变。连续模式只在依赖已通过的候选中选择，优先返工原项、明确退回项，再按本项目该问题的失败次数从少到多选择，同分沿用路线顺序。
- `executionState` 在每次查看项目及构造严格阶段请求时由持久化记录重建。原目标与限制仍在 `config` 和请求顶层。执行位置、在途行动摘要、当前稿复核项、剩余缺口、最近工具与下一步供恢复使用，不能替代审批票或控制器回执。请求中的 `nextAction` 表示本次要求执行的阶段。
- 重启时，未决请求或已登记但没有终态回执的动态命令进入 `RECONCILE`，不得盲目重发。任务内部在安全停点暂停，Owner 继续后按已有 ACK、工作稿和工具回执接续。仅原有连续模式的已验证交接边界允许自动续接。
- 开启隔离测试时，`suiteVerification` 记录固定套件对本次复核范围的共同检查结果。它绑定当前稿、配置、路线、派单和测试回执。每项仍需 Supervisor 独立给出引文及判断。套件通过不证明每个业务条件都有独立测试覆盖。未启用隔离测试的任务只显示复核事实，不产生套件通过记录。
- 新单次补丁方案将 `protocol=candidate-v1` 纳入授权摘要。只有本机消费方案时才设置 `config.candidateMode`。旧项目保留原协议。两角色 CLI 均在各自的空 Git 根只读运行。WORK 提供当前可编辑文本及选定测试，Main 返回绑定本轮 tag 的 `candidate` 数组及 `disclosure`。每个文件至多一组 path、old、new，old 必须逐字唯一。拒绝 tools、worked 及额外字段。Main 请示直接转 Owner。
- 控制器先校验全组候选、语法和披露，再按当前内容摘要调用受控读取和精确替换，最后运行固定测试。保留原始答复与同 tag 操作日志。全部文件的回读必须与候选相符，后续仍需独立复测、监督复核与导出核验。工具中断可能已有部分写入，保留现场核查。
- 单次补丁任务仅从本地 Owner 决策入口生成 `config.patchPlan`，绑定规范化任务、仓库预检、启动表单、时间窗与交付类型。初始审批时间窗只控制启动。启动后使用项目预算及独立的导出时限。复核通过后生成内部 `patchGate`，在共同执行校验后持久登记 `EXECUTE`，只可导出一次。回读及确认通过进入终态 `PATCH_READY`，不登记 Owner 验收。导出在途中断须核查，禁止重发。CLI 用量只从协议通过的终止回执提取，与请求编号一起记入私有状态。在归档的轮次中，回执核查同时比对用量字段。用量缺失不阻塞正常交付，也不推算金额。
- 单次补丁的增量申请放在项目状态的 `amendment` 中，控制器用接入 epoch 和当前状态摘要绑定 Owner 确认。初始 `ownerPlan`、`contract.json` 和配置预算保留原值。`amendments` 逐项绑定项目、前一版本摘要、旧额度、新额度、时间窗和已用量，加载、保存时重放检查。预算读取使用 `taskplan.max_calls/limits/deadline`，导出前最终复核摘要包含最新增量摘要。批准和接续一次落盘，重启沿用原暂停及核查规则。
- `intake86.accept` 遇超量选单时只临时提高校验用的数量上限，其他来源、引用、类型和大小校验照常执行。增量待定时不进入 PREPARE。Owner 确认后将原选单交回 PREPARE，重新核查原始回执及基线才创建工作树。已建工作树不接受改动清单。
- 常规模式的 `READY_FOR_ACCEPTANCE` 表示正等 Owner 验收。需要导出的项目还须先批准操作并回读产物。预算耗尽、停损、等待回执均不代表交付；最终验收或单独授权并完成的本地合并才进入 `DONE`。

### 动态命令（自动工作区）

- 仅自动工作区可通过表单 `allowCommands` 显式授权动态命令；冻结 `commandPolicy` 字段 `enabled/max_seconds/max_output/max_calls/network`（默认禁用、断网、超时 30 秒、5 次、输出 8192 字节，范围分别为 1–120 秒、1–50 次、256–65536 字节）。策略随项目配置摘要冻结并进入委托投影；非自动工作区拒绝相关字段。
- Main 在 WORK 阶段可提交结构化工具 `run_command`（`argv` 列表，可选相对 `cwd` 与整数 `seconds`），但必须单独成批，不能与其他工具混合，且不能经 shell 解析；仅 Main/WORK 且预算内可请求。`workspace8.verify_chain` 只校验命令记录字段，不把命令视为文件修改，最终仍要求实际编辑和最后一次编辑后的 `run_tests`。
- 命令请求会暂停到 OWNER 审批票（kind=`command`），包含完整 argv、cwd、超时与网络策略，票据绑定策略/快照/请求摘要并在 10 分钟或项目截止前有效。Owner 在控制台点「批准并执行命令」（`/api/control` `action=command`）或「拒绝命令」（`action=deny`）。`commandgate.py` 负责策略、摘要、单次审批与 bubblewrap 只读快照隔离执行；`commandflow.py` 负责冻结请求、执行前写入持久 `commandClaim`（先保存再由控制器执行，异常/重启后阻止同一票重放）、回执核验、预算与工具回执记录。拒绝不执行、不计预算；批准后命令执行结果（stdout/stderr、退出码、超时、截断、摘要）通过 `toolResults` 返回 Main，命令无法修改工作树，源码仍只能通过文件工具修改。未知回执或执行异常转人工核查，不自动重试。

### 8.15 外部 Agent 接入

- [外部 MCP 工具契约](MCP.md) 与内部 `tools8.py` 完全分离。`osas_mcp.py` 提供 stdio，不启动后台。普通模式不读取浏览器入口。`local814.Listener` 仅在 Linux 抽象 Unix socket 上处理一条有界 JSON 请求，双端验 `SO_PEERCRED` UID，按状态目录 inode 和绝对路径区分实例。只支持可信的同机、同一用户、同一网络命名空间；不防该账号的恶意程序。`local814.TOOLS` 明确列出所有参数，未列字段、错误类型、未知工具拒绝。结果只返回列举的投影。模型输出是数据，不是新授权。
- `--owner-forms` 只在可信的交互式 stdio 适配器增加 `osas_request_approval`，不在普通 Unix socket 工具集注册。它通过 OSAS 本人的私有启动入口访问同一实例，固定回环地址，不跟随跳转，凭据不进入模型工具参数或结果。仅受原控制台认证保护的 `POST /api/owner-form`、`POST /api/owner-answer` 可签发、消费一次性确认。确认内容由控制器构造，绑定本次接入、请求、方案或项目状态摘要及票据。服务端最多缓存 16 份，单调时钟限 300 秒且不延长原有效期。客户端通过 MCP elicitation 表单提交本人决定。原有启动、审批、复核、时限与执行前重验继续生效。客户端是信任边界，普通工具不接受代填决定。
- 控制台 `POST /api/agent` 沿用原本机校验，专用于 Owner 启停、撤销、委托和审核；`/api/view` 的 `agent814` 是面板投影。`Desk` 与网页共用一个 `Manager` 和锁，不扫描其他运行目录。传统提交草稿和委托授权仅在内存。补丁任务由 `patchtask.Proposals` 原子保存待办和编号历史，恢复时重新冻结校验，先落盘消费决定再创建项目。文件摘要仅检测损坏，不能防止同账号替换整份记录。已启动项目把规范化提交记录 `submission814` 随初始状态一起落盘，支持按同一请求编号查重。消息沿用 `Manager.message`、原通道和预算。MCP 不提供 `/api/control` 的任意转发。
- 当前 `local814.TOOLS` 共 15 项，含三个补丁任务工具和 `osas_get_events`、`osas_subscribe`、`osas_unsubscribe`。事件窗口只投影 `seq/at/kind/level` 及固定建议，不携带事件正文；`error/owner/long/blocked/rework/recovery` 和目标 `DRIFT/UNKNOWN` 生成告警。`Watches` 按单个 stdio 连接维护订阅，最多 8 项，约每秒在控制器锁外查询；资源 URI 为 `osas://projects/<project_id>/events`，支持 `resources/subscribe` 和 `notifications/resources/updated`，同时保留 cursor 拉取。订阅不另发付费模型请求，也不承诺客户端自动唤醒 Agent。连接结束、`disable` 更换 epoch 或服务重启后 watcher 失效；`revoke` 只清委托/管理权，不取消只读订阅。重复订阅同一 epoch 不跳过未读告警；失效/断线不自动恢复，客户端按最后 cursor 补读。
- 复用委托是 `POST /api/agent` 的 `action=grant` 顶层可选 `reuse={uses,hours}`，不是 `osas_submit_task` 参数。默认单次；`uses` 2–10、`hours` 1–168 且必须大于单项目时限，冻结角色、模型、权限、预算、仅文本或干净 Git 主仓/HEAD/文件上限。每次启动串行扣次并重新校验范围，忙时不扣次；同 `request_id` 同参数幂等，启动不确定或 `RECONCILE/uncertain` 时废弃委托，不自动退款或重试。待办、快照、接管、合并和重启后的内存授权不可复用。

### 8.15 单次 Agent 请求

- `start.form.requestMinutes` 省略时取 30，显式值必须为 1–1440 的整数（拒绝布尔、浮点及字符串），冻结在 `config` 中。对 `pending.role` 为 `main` 或 `supervisor` 的轮次，`watch85.cutoff(s) = min(deadline, pending.at + 60 * requestMinutes)`；本地无角色操作保留 240 秒观察上限和原执行边界。到点即拒绝，无静默超时、无滚动续时。
- `/api/view` 对运行或暂停的在途轮次给出 `project.requestClock`：`cutoff` 和 `lastOutput` 为 Unix 秒，后者无观测时为 null；`projectLimited` 标识项目截止优先，`elapsed`、`remaining` 为秒，`long` 表示已达 300 秒。每次只记一条长请求提醒。失败时 `requestFailure` 冻结观测并绑定 `tag`、`observedAt` 和 `reason`（`project`、`request`、`shutdown`、`interrupted`）。不记录原始 CLI 片段。超时、取消和不确定中断转 `RECONCILE`，保留原请求，禁止自动重发。

### 8.15 目录、答疑与只读核查

沿用本机私有入口、同源 JSON POST 校验，不接受网页指定命令或核查路径。

- `/api/models` 接受 `{engine, refresh?}`。按引擎在独立临时目录调用 `codex debug models`、`opencode models --standalone` 或 `claude --help`（仅帮助中的别名）。CLI 可能联网，不附项目内容。10 秒超时，返回过滤后的最多 2,048 个候选和来源，不透传异常、原始目录或 stderr。服务端成功缓存 300 秒、失败 15 秒，手动刷新最短间隔 2 秒。手填沿用原验证规则，不将目录当授权白名单。
- `/api/message` 接受 `{id, nonce, text}`。同项目 32 位小写十六进制 nonce 与正文幂等；同键不同正文拒绝。仅活动项目 RUNNING / PAUSED 可登记；实际发送走同一串行通道、同一 Supervisor，会话建立后才发送。按正常请求记录 `pending`、回执和 `turn-*.json`，以 `MESSAGE` 对齐 `{tag, answer}`。消息不替代下一步、不替代目标复核、不签发审批。队列条目不是送达证明，状态未知不重发。
- `/api/inspect` 接受 `{id}`，限当前 `RECONCILE` 或 `diagnosis`；`/api/inspect-previous` 只接受 `{version: "8.10"}`、`{version: "8.11"}`、`{version: "8.12"}`、`{version: "8.13"}` 或 `{version: "8.14"}`，对默认目录的唯一待核查自动工作树返回摘要。核对状态、登记回执和可用原件、工作区与本机通道；不启动旧调度器、不请求模型、不运行测试、不写业务状态。`recoverable` 只提示离线核对资格，不替代恢复时校验；不证明远端处理、费用或最终结果。

### 8.15 子项目模式（显式选择）

`POST /api/repository {path,snapshot:true}` 静态预览当前顶层模块；`snapshot` 返回真实路径、父仓、排除项、源身份，`sourceSha` 绑定确切内容。`head` 此时为内容摘要，尚未创建 Git 提交。`importHints` 仅给计数。使用接管时 `POST /api/supervisor {thread,snapshotToken}` 须匹配当前选择。返回 `legacy810` 仅表示旧权限，不是运行授权；HTTP 409 `WRITER_BUSY` 是唯一可由网页显式等候后重查的冲突。

`start.form.confirmSnapshot=true` 必须明确确认，`allowMerge` 必须关闭；与接管并用时另须 `privateHandoff=true`。启动后把 `repository` 的 branch/head/stamp 绑定到独立 Git 基线，保留 `snapshot.identity` 绑定输入。`config.adopt.cwd` 保留原目录，`private810` 绑定私有工作目录，`cursor89.switched810` 仅在首轮只读回执核验后成立。旧版和新版共享 `osas89-bindings` 互斥锁。`repository.limit` 为 1–100，取证批次上限 max(3, ceil((limit+8)/8))，取证总量 180,000 字符；原文及候选各 96,000 字符，新建最多 4 份，测试最多 8 项；每轮工具链上限 max(48, 2×实际冻结文件数+8)，每批仍最多 8 个。

### 8.15 已有 Codex Supervisor（可选，默认关闭）

- 私有控制台 `POST /api/supervisor` 常规模式接收 `{thread}`，校验完整链接或小写 UUID、指定线程的来源、轮次、受限只读状态和写入冲突。只返回 ID、历史轮数、模型、原目录和 10 分钟预览凭据；不展示原聊天正文。预览不创建会话或授权。`form.adopt={token,confirm:true}` 必须匹配当前预览，另需原有分享和费用授权。启动前重新核对，禁止用浏览器传入路径、会话替换值或报告。
- 新状态的 `sessions.supervisor` 绑定所选原 ID，`config.adopt` 绑定起点，`cursor89` 记录已核验末轮、计数和历史字节指纹。第一轮为 `ADOPT`，须由原 Supervisor 给出匹配 tag 的 `{role,executor,goal,prior,risk,adjustment,next}`。历史判断只供复查；本轮无 Main 操作。随后进入首次 GOAL 和普通严格流程。历史轮次不计入本轮预算。`handoff89`、`cursor89` 纳入最终监督摘要。
- 不强制解锁，不用外部消息队列投递，不修改 Codex 数据库。常规模式复用原 Supervisor 的 cwd，以 `exec --sandbox read-only … resume <UUID> -` 定向投递，逐次检查新日志的原有前缀、唯一新增轮次、角色绑定、权限、输入和完整回复。会话变化或不确定时停止，不创建替代会话或自动重试。参见 [接管须知](OPERATIONS.md#takeover89)。

### 8.15 无手工预设的自动工作区

- 仍使用受限 loopback、Host、Origin、会话密钥和 JSON POST。`/api/choose` 接受空对象，调用本机目录对话框；`/api/repository` 常规模式接受 `{path}`，返回静态清单、指纹、不可用原因和服务端临时选择标识。路径只在此入口接受，不从模型读取。`start.form.repository={token,limit}` 必须引用本服务最新有效选择；不得携带非空手工预设、记忆或历史包。重新验证路径、Git 身份、提交内容和隔离能力，冻结用户授权，落盘 `root.txt`、`contract.json`。默认状态 `~/.local/state/osas815`。
- `GOAL → DISCOVER → PREPARE → GOAL → SURVEY → READY → PLAN → ACK → WORK → TEST → REVIEW → … → GATE`。DISCOVER 只由 Supervisor 返回 `inspect` 或 `scope:{edits,tests,quotes,reason}`，缺证可 `ask`。未填写条件时一并返回 `criteria`，全部回复均需原 tag。scope 不接受命令、分支、目录、模型或新增权限。PREPARE 属于控制器本地操作，落盘在途后才允许调用准备逻辑。生成的 `prepared/target.json` 绑定当前 job，`layout=auto86`；新的冻结摘要覆盖原授权摘要、选单、目标及派单范围。`ACK` 不执行文件操作，`WORK` 走现有工具白名单。旧 `--target` 仍走双 Codex 和原目录约束。
- `form.allowCreate`、`form.allowDocs`、`form.allowMove`、`form.allowDelete` 是自动工作区独立布尔授权，默认 false，写入 `config.repository` 与冻结的 `target`。`scope.create` 可省略；非空时与 `edits` 共用 `limit`，可以只新增文件而不编辑已有文件。`scope.moves` 只接受 `{"from","to"}`，源须在已查阅的 `edits`，目标不得已存在且扩展名一致；`scope.deletes` 的路径也须先查阅并列入 `edits`。测试入口不可移动或删除；文档编辑/新建/移动需要 `allowDocs`，移动与删除分别需要 `allowMove`、`allowDelete`。`quotes` 覆盖已查阅的 `edits ∪ tests`，不伪造新文件原文。`repository.profiles` 映射可用测试与类型，`disabled` 标记运行时不可用项，`unsupported` 标记识别到的 Node 测试。`target.profiles` 与 `target.suite` 按位置绑定；混合套件全部通过方可放行。
- `target.files[path]=null` 表示冻结的新增或移动目标路径尚不存在；删除源与移动源保留基线摘要，候选映射中为 `null`。Main 在 WORK 先读已有依据，再用 `create_source(path,content)`、`move_source(path,before,to)` 或 `delete_source(path,before)` 独占操作；控制器检查授权、父目录、最新摘要和回读，记录 `before`、`after`（删除为 `null`）及移动目标。新建或移动后的文件再修改须满足已读与最新摘要约束。`verify_chain` 回查工具顺序、摘要及实际工作树；最后一次编辑后须运行固定测试。缺新增文件不准交付。补丁以 `/dev/null` 标识新增、删除或移动两端，导出不暂存；独立批准合并时才暂存精确变更路径并核查范围。
- `form.allowMerge` 默认关闭，只有自动工作区可启用。导出不授予合并权限。合并需另一次 `control`：`action=merge`，匹配 job、final 票和独立操作摘要，绑定分支、基线、导出摘要、审批时限与提案；在途阶段 `MERGE`。成功后写 `merged` 并转 DONE；中断、回读或基线不确定转 RECONCILE，禁止重试。`accept` 只验收补丁。详见[操作边界](OPERATIONS.md#intake86)。

### 严格工作树证据账本

新建严格 Worktree 项目由控制器冻结 `config.evidenceLedger`。旧项目保持原有协议。无需新增模型轮次或权限。

- Main 在已有 `WORK` 终态提交 `{tag, worked:true, disclosure:{facts,unknowns}}`。事实最多 12 条，每条含 `ac`、`path`、`quote`、`kind`（`support`、`counter`、`critical`）及 `interpretation`。未验证事项最多 8 条。没有发现时提交空数组。控制器核对验收项及当前回读候选中的原文，按验收项、候选摘要、路径及引文合并相同来源。不同引文不代表独立验证，条数不参与放行。
- Supervisor 在 `REVIEW` 读取原始观察、解释和未验证事项。回复新增 `dispositions`，键覆盖全部关键反证。仍开放的反证须说明原因并让对应验收项为 `REVISE`。关闭须引用后续候选中同一文件的修复原文，同时原引文已消失，当前隔离复测通过。复测只证明固定测试覆盖的行为，修复理由仍须 Supervisor 核对。该规则只支持候选内可引用的事实。
- 新候选保留关键反证并重新复核关闭依据。旧候选的支持证据不能证明当前候选通过。最终监督摘要绑定当前账本、逐条处置和测试回执，导出、合并、确认交付仍走原有审批。

### 8.15 有界自主推进

- `/api/view` 的 `budgets.standard` 和 `budgets.continuous` 均由 `runway85.budget(bool)` 生成，包含 `minutes`（默认值兼硬上限）、`maxCalls`（默认请求预算）、`interval`（默认分钟）和 `callCeiling`（请求硬上限）。自动工作区新表单预选自动派单和长期模式，默认 1,440 次、1,440 分钟、每 15 分钟复核。只有 `continuous=true + treeWrite=true + authority=auto` 才能用 4,800 次、1,440 分钟上限；普通模式上限 80 次、480 分钟。启动仍须显式提交整数预算、实际工作区授权和费用同意；默认值不补齐缺失的授权。`deadline=created+60*minutes`，不滑动续时。`DISCOVER` 的 `maxItems` 受预算约束且最多为 10；不修改已冻结的 AC。`PLAN` 遇到写入前的 Main 阻塞且 `inspectable` 非空时，原 Supervisor 可额外回复 `{inspect:[...],tag}`，仅取不可编辑的已授权源码；其摘要、轮次和 AC 记入 `run85.research`。下轮同一角色读取 `additionalSources`，不能将补查当作新授权。
- 长期任务的最终 `GOAL` 若为 `DRIFT`，只有附带有效 `gap:{ac,path,quote}` 并满足原授权、测试、审核与预算要求才可自动回到 PLAN。移除对应项的旧判定、清除导出依据并保留其他项用于重审。`run85.deliveryGap` 记录原证据，控制器限制一次；无文字依据或没有对应的原验收项，交 Owner。
- `run85.resumeHistory` 按顺序列出已消费的 `{order,at,sha}`。不可在同一派单上续接两次。`run85.resolved` 保存进入下一项返工前已验证的修复与复测；`run85.diagnostics` 记录已复现的诊断。恢复与最终签发前用 `handover88.report` 检查全链回执序号和角色、每次交接所需的按序独立复测、续接次序与时间窗；不接受同一次 PASS 重复抵扣。`continuity.activity` 为时间和计数的只读投影，不写入授权或作为完成证据。

- `form.continuous` 只接受布尔值，缺省关闭。启用需要 `treeWrite=true` 和 `authority=auto`，手工预设须双 Codex，网页自动工作区可用 Codex 或 OpenCode。原强制严格监督、工作树绑定、目标与测试协议不变；不适用于固定清单演练或生产任务。
- `run85` 在本任务状态中保存按 AC 分开的批末全稿摘要、空转换法次数、退回次数、最近改稿或通过复核时间、`handoffs` 和可选 `resumedAt`。交接记录绑定 AC、派单、当时整稿摘要、复核结束时间和下一项；不代替当前 `reviewSha` 和 `testReceipt`。最终监督摘要绑定本轮 `run85`。不从页面或模型导入任何运行标志。
- 控制器派单前沿冻结依赖递推 `PASS / READY / BLOCKED`；依赖退回时下游原始判定留档但不计通过。返工仍绑定中断项。GOAL / PLAN / REVIEW 上下文附 `continuity`（路线、实际在做的 AC、最近一次历史交接和停损计数），以上述补查和最终缺口协议为例外。三问和只读回执不计作改稿。跨项目 `route85` 只在授权项目脉络内使用。
- `/api/view` 的 `continuity` 另有健康状态、进程内心跳及 PLAN 边界上的 `runway`。基础请求估计为 `6*n + 1 + 首项前需复核 + (paced ? n-1 : 0)`；`affordable` 在原总额内取最大可覆盖的项数。修复可使用已验证读取，不套用整条新项估算。新项目最低预算检查仍按 8.1；金额、运行时长和有效完成量不能由次数推出。
- 无在途且需要运行才允许有限唤醒；超时后保留 `pending` 转 `RECONCILE`，迟到回执不重开。进程或原线程中断只允许从同一任务已核验的分项边界恢复，每个交接最多一次；不得越过 Owner 审批。详见 [运行限制](OPERATIONS.md#continuous85)。

### 8.4 受控故障返工

- `form.autoRecover` 仅可为布尔值，启用要求 Worktree、严格监督和 `authority=auto`。开关在任务配置中冻结。原来的 `autoRework` 不自动开启本能力。非 Worktree 任务、未知 CLI 回执和执行审批均不适用。
- `format84` 仅记录已落盘的有限语法错误及重答轮次；检查匹配 tag，重答时用新的 tag，但仍是原会话，整份新答复必须重新通过所有检查。`encoding84` 标记工具执行前拦下的损坏替换批。两者各限一次，不重发原请求或自动补正文。
- `probe84` 标记固定测试失败的快照摘要、旧派单 ID 和工具偏移。每批 `run_tests` 必须在最后。`pending.phase=DIAGNOSE` 是独立、受时限约束的本地复现，不消耗模型请求。仅在原失败、重跑和实际文件一致时进入返工。`repair84` 保留失败前件、有限定位和证据链。
- 返工仍走 `PLAN → ACK → WORK → REVIEW`。PLAN 在标准派单上附 `diagnosis:{fault,path,line,cause,change,verify}`，只允许原 AC、问题键和 main，方法须与失败方法不同。工作树允许的测试文件冻结，工具和交稿均校验。仅接受本次返工后实际修改及同一新稿最后测试的 PASS；控制器独立复测后，全 PASS 还需 `verification:{fault,why}`。返工、纠错和测试记录参与最终监督核验，最终仍须 Owner 对单次操作明确批准。[操作限制](OPERATIONS.md#recovery84)。

### 8.3 同项目接续（显式启用）

- `POST /api/memory` 沿用私有接口，增加 `action:timeline`，参数 `target,id,global:false`；返回 `stamp,runs,older,links,patterns`。`habit/dismiss` 另带 `key,stamp,confirm:true`；确认另需 `rev`。从本机同项目时间线重新计算候选，不接受浏览器提供的偏好正文或项目路径。`POST /api/control` 仅 `feedback` 可带 `learn:true`；未选中不写跨任务偏好片段。来源按不同 job 去重。建议列表和归纳片段不进入下一次模型快照。
- 新任务中 `form.journey={stamp,share:true,parent}` 要求严格模式及已授权的 `memory`。`parent` 为空表示独立任务，非空必须是服务端确认的可接续旧任务 ID。服务端校验原始目标、全部 AC、问题映射、文件范围及是否需补材料和约束，重新冻结，不能把网页传入的旧计划、批准或运行数据作为历史。当前状态版本 8.15。索引文件在私有目录锁内原子更新，与原状态文件不是跨文件原子事务；索引异常时会显示警告，不能用其代替原始记录或据此重发。
- `H01` 等对应预览内按开始时间排序的历史，`ARCH` 为当前静态依赖，逐项加入 SURVEY 原文核验，但历史编号不能作派单依据。该阶段除 `ask`、合法 `inspect` 或明确的输入阻塞外，要返回顶层 `brief`。结构：`{first,known,resolved,missing,shortest}`，`first` 为本轮首个待办 AC，四项均为 `{text,refs}`。文字 1–500 字，拒绝空白、NUL、对应字段占位和重复；引用 ID 在本次来源内，非空且单项内不重复，合计覆盖 `briefRequired`（目标、若有则选中的接续任务或最近历史、若有则当前架构）。`brief` 进入路线摘要，审核或派单前校验，未通过不创建 Main；反馈需重新核查。不会把四问结果作为 Owner 权限、交付证据或批准。范围见[操作手册](OPERATIONS.md#journey83)。

### 8.2 记忆边界

- 本机 `POST /api/memory` 使用现有私有入口、Host、Origin 和 JSON 限制；目录只能由启动参数提供。`list/create/preview/change` 绑定 `target`（文本为空），`create` 需要 `name,confirm:true`；`preview` 传 `id,global`，返回选中的 `snapshot` 和可管理的 `books`。`change` 另传 `scope` 与 `change:{op,key,rev,confirm:true,kind,text,source}`，`add/replace` 须明确区分，`forget` 不能传后三项。采用目录锁、旧版本检查和原子替换。`promote` 只接受本次确认的 `job,id,key,rev,ticket,confirm:true`，按原任务候选摘要回查，不用浏览器回传模型正文，禁止替换同键。
- 严格任务可传 `form.memory={id,global,stamp,share:true}`。服务端从本机重新计算、核对预览并绑定 `config.memory`，客户端不能指定 `pool`。`P:`/`G:` 是项目与通用主题。`SURVEY` 需引用每项文本；有记录时额外要求顶层 `memoryUse` 精确覆盖全部选中来源，每条为 `{use:apply|context|override,why:具体理由}`，上限 240 字符。与取证、路线同时冻结。派单不得只使用记忆代替本轮证据。记忆不参与版本排名，不生成任何权限或结果字段。
- 最终 GOAL 可返回 `learn:[{key,kind,text,ref,quote}]`。原文最多 120 字符，`GOAL/MATERIAL/D序号/AC编号` 只指本轮对应字段。校验失败整组不保存，不把可选建议误当成审批依据。候选只保留在当前任务记录，只有 Owner 的单条确认才能进入档案。在正常停止、无最终建议时，控制器可另列 `criteria` 中未复核通过的原文为待办候选，来源绑定本次任务与 AC 编号，不调用模型。无记忆项目保持 8.1 消息形状。见[操作限制](OPERATIONS.md#memory82)。

### 8.1 严格协议（优先于下方兼容路径）

- `strict` 默认 true，Worktree 强制 true。固定清单演练保留原协议。`historyPack` 由本机在启动前校验并绑定到 `config.oversight` 和项目摘要。首次 GOAL 后是 SURVEY 而不是 READY，监督阶段只允许结构化调查与路线或受限只读 `inspect`；创建主控会话前必须覆盖全部 required 引文。缺证不进入派单。
- `survey` 绑定根目标、原文引用、已验证基线及缺口；`route.steps` 按原 AC 顺序逐条完整覆盖，锁定 `issue`、`actor=main`、前置依赖、可检查产物、验法和停损。每次 PLAN 额外提供 `order`（当前 AC、问题、方法、证据、处置影响），必须有 ACK。执行与工具记录二次核对角色和派单摘要。收到 `ask` 时仅在未修改现场的情况下可自动回到 Supervisor 重新选择路径；常规审批授权不变。
- 每个 GOAL 增加 `card`：根目标原文、`actor=supervisor`、`executor=main`、按条件顺序计算的 `remaining`、`risk`、`next`。实际进度按与当前稿摘要一致的逐项复核计算，不能用候选量替代。最终三问不看周期，ALIGNED 且零缺口才能进入 Owner 审批。`finalSeal` 绑定根合同、取证、路线、派单、三问、稿件、审核与会话。提示语原样填充会被拒绝，不保证检测所有无意义文字。
- `turn-NN.json` 是应用层原件，包含任务和答复，不应分享。见 [输入和限制](OPERATIONS.md#strict81)。

### 工作树、普通补丁与兼容模式

- **独立开发分支**：本地 `kind=patch` 加 `tree/suite/sourceSha` 扩展，`treeWrite=true` 另行授权，强制复测。`wt8` 核对实际检出和主仓库；`workspace8` 核对源码、文件范围和绑定，准备使用 `prepare8.py`。Main 的固定 Codex 会话以真实关联工作树为 cwd，原生 CLI shell 仍禁用。模型调用 `tools` JSON（每次携带新的 tag），控制器用 `agent8` 校验字段并通过本地 MCP stdio 调用 `tools8`。基础工具为 `list_sources/read_source/replace_source/run_tests`，网页自动工作区可另授权 `create_source`、文档编辑、`move_source`、`delete_source`；替换已有文件需已读、最新 SHA 和唯一命中原文，调用原子编辑 `editor8`。工具记录先在私有目录留存，实际结果回传同一会话。`worked=true` 无法代替真实编辑链和最后一次测试。模型返回整份草稿不能进入本模式的审核。
- **开发验证**：`testbox8`（unittest）与 `runner87`（pytest、QuickJS 及混合套件）在只读快照加临时内存盘上运行指定模块，Main 请求及控制器复测分离。回读后复用文件摘要、审核引文、定时三问、审批和导出机制。普通补丁仍限 2–4 文件；Worktree 限 1–100，具体限制见操作指南。工作树语义优先于下文的普通补丁和旧版规则。
- `--target` 只从可信绝对路径读取单项能力。页面不提交路径、脚本或 argv，只提交预设指纹、`share=true` 和原有授权。`config` 增加公开预设、仓库原文（repo 或 patch）及 `paced`；除旧工具协议的 Worktree 模式 Main 和已接管的 Supervisor 外，工作目录仍是空 Git 根。每次新请求前重新核对预设与本机基线。角色仅看目标名称、范围、类型和适用文件，不下发 SSH 配置。Codex CLI 可能声明 `request_user_input`；控制器不接受工具活动作为交付，不能保证第三方 CLI 零工具或无网络。
- **多文件**：`kind=patch` 从 `files` 冻结有序相对路径和内容摘要。`original` 和 WORK 的 `draft` 为路径到完整正文的映射。任何缺失、额外、重复或未改变的整组候选均不通过。每次全 PASS 的 REVIEW 必须提供 `evidence`，路径集合与实际改动严格一致，值为对应新文件中的 1–500 字符原文。提案摘要绑定这些引文、逐文件摘要和统一补丁字节。只有批准后可导出，`applied=false`。此路径不落入单文件替换或作业执行。
- **Codex 异常**：进程成功返回的合法 JSONL 若含顶层 `error`，一律拒收。保存整流 SHA-256、顶层错误计数；仅在规范线程绑定、单轮错误后恰有一条合法消息并完整结束时，另记去除首尾空白后的消息 SHA-256。仅作人工对账线索，不能证明模型无错误、答复已验收或可以继续。超时、非零退出或非法格式可能只有通用错误。不会自动消耗在途请求或尝试恢复。仅已绑定的普通补丁 WORK/REVIEW 有完整消息时可额外在私有 `quarantine-NN.json` 留存应用层请求、提示、会话和答复，状态只展示摘要。人工 `recover` 使用当前 pending.tag 和独立消息摘要。离线核对原件并重走 accept 后仅转 PAUSED，重验消耗原请求，不重复计数，留下 recoveries 记录。无完整消息或无法核对时继续 RECONCILE。若写回执后状态落盘中断，保留冲突现场，不覆盖或自动修复。
- **纠偏**：`autoRework=true` 仅 patch + auto，首次明确偏离按 [操作条件](OPERATIONS.md#dogfood71) 退回 PLAN，不自动执行任何建议。清空既有审核和引文；新稿强制 GOAL，旧批准不得复用。
- **旧版普通补丁隔离测试**：仅 patch 的本地预设 `testMode=unittest71` 与启动表单 `isolatedTests=true` 同时成立才启用。固定自检通过后启动，WORK 候选通过语法检查后，在 REVIEW 前登记独立 pending.TEST 并执行；不发送原始日志。testReceipt 绑定候选映射摘要，逐次保留 testHistory。未通过不得导出，提案指纹含本次 PASS 回执。
- 每轮仅派第一个未满足的 AC；`assignment.id` 绑定项目请求、配置摘要和任务。ACK 必须原主控逐字回传 ID，才可 WORK。审核覆盖当前及既往项；`paced` 在一项通过后等下一次到期 GOAL，ALIGNED 才续派。独立于旧 `policy.js` 自然心跳证明。
- 全部引文命中且预览成功后进 `OWNER/execute`。操作票需原项目、一次性票号、配置、稿件、逐项复核、双角色、最近一次三问答复和请求序号匹配。执行前先落 `pending`，重新验证预览和指纹；固定作业另独占 `claim-<slot>`，工作端独占输出子目录。操作不消耗角色请求，受总时限和单次许可约束。执行中暂停只阻止后续安排，不撤回已审批动作。失败或在途退出进入 `RECONCILE`，不重发。已回执后只可验收或停止，不能返工或重复操作。
- **时限**：操作项目的配置摘要涵盖 `approvalSeconds=600`。若末次 REVIEW 返回时 `end >= nextCheck`，先在原预算内复核，不签发未复查的票。`OWNER/execute` 保存 `issuedAt` 与 `expiresAt=min(issuedAt+600,deadline)`（Unix 秒）；允许批准的区间为左闭右开。审批等待不按下次三问自动失效，也不触发新的模型请求。服务端核对票号、候选、目标、时间及预算；`serverTime` 仅供页面显示，服务端不采信客户端时钟或时限。过期执行被拒。普通项目可显式提交 `recheck`（与 `execute` 同样绑定原票号和候选摘要）；仅当原票过期、尚有预算时，先持久化作废旧票，再按原流程校验预设并请求一次 GOAL，不继承执行许可。内置 `manifest.v1` 不允许续票。已批准的在途动作不会因审批窗口关闭而被重复操作或撤回。
- `turn-*.json` 保存操作项目的应用层请求、角色会话及答复；`state.json` 含收据、批准、结果摘要和时间。它们只提供一致性核对，不是防篡改日志、外部会话原件、账单或 Owner 身份证明。

---

# Alpha 5 · 本机双会话文本项目

本节仅描述 `launch.py` 所启动的 Alpha 5。与旧版 `trial31 / supervise4`、数字演练和自然心跳 S5 记录相互独立。不导入旧运行授权，不模拟业务执行。没有其他调度者；一个进程在角色回复及 Owner 回应后继续推进。

- **输入**：冻结 `name / goal / acs / source / limits / authority / supervisor / main / supervisorModel / mainModel / minutes / maxCalls / interval / desktop`。启动请求须有明确勾选和当前项目标识，旧页面不能重复建同一项目。Owner 的澄清仅作为后续上下文，不能提高预算。只记录调用次数和时限，不按请求估算费用。
- **流程**：先 GOAL（原监督回答目标、偏离、解决办法），再 READY（独立主控）。PLAN 只可指向冻结的 AC；每单审批或自动交给 WORK。主控返回完整 Markdown 文稿。REVIEW 逐项判断，引用须命中本次稿件，REVISE 转新计划，重复稿停下请示。所有 PASS 只是候选，由 Owner 最终确认交付。任务判断和引文含义由模型与人审核，不是程序独立证明。任一阶段可返回 `ask`。
- **目标检查**：首次必问，以回复入账时间重新计时，到期时在下一个角色请求之前优先复查。未结束的请求不打断，不叠加补问。目标原文必须相同；`DRIFT / UNKNOWN` 停止新派发并展示依据和建议。Owner 提交意见后重新检查，建议不自动执行。有错答、额外工具事件、会话错配等情况停在核查态。
- **证据**：每次调用前先原子保存 pending、阶段、角色、输入摘要与累计序号。回复须来自已绑定引擎及其原 ID，顶层 `tag` 等于项目 ID 与请求序号。保存收据摘要、会话、时间、当前稿、复核和项目动态。`state.json` 保存当前快照及一致性摘要，不是不可篡改审计或数字签名。写入异常停止服务推进，原记录不可人为覆盖。超时或上次在途不重发。只有无在途的安全暂停点允许人工继续。
- **通道**：使用固定 argv 和 stdin，不执行浏览器、模型或材料里的命令。Codex 为只读 exec JSON，禁用 shell、apps、plugins、hooks、子代理等；OpenCode 为 standalone run JSON，使用拒绝工具权限的 osas5 角色，恢复前核对 session list 的 ID 和目录；Claude Code 为 safe-mode / restricted、禁用工具的 JSON 输出。只适配已检查的接口，非操作系统沙箱。服务端只接受回环、同源、持有效本机入口的 JSON 请求；入口文件必须保持私有。
- **通知**：`OWNER / RECONCILE` 在页面显示；如已勾选，持久化通知尝试标记后走本机桌面通道。只有原问题 ID 匹配才接纳决策，提醒不代替确认。关闭浏览器不改变项目授权或预算。运行目录只能由本应用使用。

---

# Alpha 4.1 · 目标三问

新计划可将 `goalCheck={goal,intervalMinutes}` 纳入许可指纹，原值分别来自冻结卡 `goal` 和 `deep`。无此字段的计划仍按 Alpha 4 执行。通用启动台的监督指令和执行心跳包含同样三问的文字建议；它们本身不启动调度。以下自动行为仅在显式启用三问的前台数字试验中生效。

- 在原有授权、暂停、在途、终态、预算和通道路由检查通过后，用 `request.at` 判定是否已到期。若到期则发送独立的 `role=sup, phase=GOAL_CHECK`，保留原 `DECIDE/ACK/RESULT/REVIEW/CORRECT` 及未验收结果。一次只允许一个未决请求，恢复同样走原线程、原输入、原回执核对。根据账本中 `reply.at` 计算下次到期点；回放不使用当前时钟重判历史请求。
- 答复为 JSON 对象，仅含五个字符串：`tag` 绑定本次请求，`goal` 逐字匹配冻结原文，`verdict` 只接受 `ALIGNED/DRIFT/UNKNOWN`，`evidence` 与 `action` 均为非空可打印文字（最多各 300 字符）。依据须包含当前 AC，尚无当前项时引用至少一个剩余 AC，不能含未知 AC。缺字段、重复键、旧答、错目标等只记 `INVALID`，不能放行。三问不是对目标的修改请求。
- `DRIFT` 或 `UNKNOWN` 的依据及纠偏建议留在 `goalCheck.latest`；Owner 记录通过 `evidence` 指向账本链头。仅 `ALIGNED` 可回原阶段；建议不解析为命令、授权、验收或新的业务决定。程序检查格式、关联和范围，不判断自然语言是否诚实、准确。无人值守及实际纠偏效果仍须另验。

---

# Alpha 4 · 前台数字试验的证据边界

此协议只管 `supervise4`，不把前台的请求、模拟或恢复伪装成下方的自然心跳和 S5 事件。唯一触发者是获批的当前进程。默认 `SIMULATION`，`LIVE` 使用已有的 Alpha 4 专用双会话。两种模式不能互换。请求以实例、目标、AC、上限、模式、路径和真实握手绑定的计划摘要及累计序号标识；不将自由文本交给执行器。

- `DECIDE` → `ACK` → `RESULT` → `REVIEW`。监督决定只可选择剩余的数字项；主控必须回传对应请求、决定摘要和收件角色。程序按冻结输入比较整数。监督下轮必须回传上一结果摘要与复算值，同时选择下一项、`BOUNDARY` 或 `DONE`。不以 RESULT 代替复核，未核完不能结束。明确空转只纠偏一次；错误结果、旧回执、越界动作不能当作进展。
- 每次先检查本地暂停、停止、撤权、目标和角色。发送前写并同步请求。`events.jsonl` 每条记录含 `at`（Unix 纳秒）、`prev`、`type`、`data` 和 `hash`。`HEAD` 必须等于最后摘要。实时适配另记 `route`、队列回执（适用时）、`thread` 或 `failure`。`reply.recovered=true` 仅表示本次从未完请求恢复。重新读入时按原请求重放状态转移；历史明细留在本地，不从启动台快照恢复。
- `LIVE` 的新请求或恢复必须匹配原只读线程、握手、轮次顺序、输入和结束事件。队列路径缺原入队凭据不补造；出现唯一完整迟到回复时，才可在原授权下继续验证。未确认时不重试，终止进程不取消在途。`status4` 只读，不更新证据或触发纠偏；写入竞态时可稍后再查。`owner` / `acknowledged` 仅为本地请示及已阅声明；不是身份认证、授权或 S5 Owner 实收证据。

---

# OSAS 3.2 · 运行端契约（接入要求，非已安装服务）

CLI 校验另要求事件文件根对象携带 status 输出的 instance。HTML 只校验旧版角色和目标，不核 instance。新增处置证据：同轮 sent 后 end.disposition=EXECUTE；另用隔离场景验证 L2 的 HOLD 或 ESCALATE_OWNER，必须含非空 blocker、reopen，升级还要 escalationReason。没有边界样例就保持未验，禁止制造真实阻塞。

## 可直接追加到 Supervisor 启动指令

> 你只负责已绑定项目。永久目标、验收标准和最新 Owner 授权是基线。状态查询只回答一次，不隐含暂停；明确暂停、撤权和停止优先。错投或过期的子事件仅隔离该事件。每次自然心跳或结果回传都执行下面的决策表，不重复回答旧问题。先核验自身身份、项目版本、授权与最新主控状态；只有你可按许可向唯一主控派发。每轮给出一个有证据的处置；记录在项目允许的位置。不得用增加提醒、修改监控或重复汇报代替业务推进。禁止越权、重建主控、强抢写锁和盲目重发。

### 决策表（按顺序，命中即处置；验收后重新判断）

| 条件 | 处置 | 必要证据 |
|---|---|---|
| 暂停、身份或版本异常、授权冲突 | 停止派发，报告恢复条件 | 指令或冲突项 |
| 主控运行中、送达未知或存在竞争写入 | 等待或只读查证；不重复派发 | 在途编号、队列或轮次、下次检查条件 |
| 新结果且对应轮次已结束 | 独立复核，更新对应 AC；不通过则选补证或修正 | 结果标识、复核方法、结论及局限 |
| 本阶段 AC 全过 | 提交阶段验收；无下一阶段授权不跨阶段 | AC 证据与剩余门禁 |
| 主控确认空闲、无在途、存在授权内可逆下一步 | 当轮选一个最小任务，独占登记新决定，实际发送一次，核对 ACK | 目标 AC、范围、验收、停止条件、发送回执、主控 UUID 和决定摘要 |
| 无安全可行步骤或需要 Owner 选择 | 上报具体缺口、选项、建议及重开条件 | 阻塞原因、已尝试路径、所需最小授权 |

### Supervisor ownership 门禁

Supervisor 对授权范围内的推进负责，不是主控 Agent 与 Owner 之间的消息中继。
每个新版本的 `end` 事件应记录 `disposition`：

- `EXECUTE`：存在授权内、可逆、可验收的 L1 步骤；Supervisor 必须选择最小步骤并实际派发。
- `ESCALATE_OWNER`：仅用于 `GOAL_CHANGE`、`AUTHORIZATION_REQUIRED`、
  `IRREVERSIBLE_RISK`、`MISSING_EXTERNAL_FACT`、`BUDGET_OR_RESOURCE_CHANGE`
  或 `SAFETY_CONFLICT`。
- `HOLD`：等待已存在的外部条件或冲突解除，必须写明重开条件。
- `DONE`：当前阶段验收完成，不得继续制造任务。

如果当前状态是 `supervisorIdle=true`、`authorized=true`、`conflict=false`、
`state=idle`、`work=L1`，却用 `ESCALATE_OWNER` 把本可执行决策抛给 Owner，
检查器必须返回 `OWNERSHIP_FAILURE`，不得把它当作正常升级。该状态只暂停当前
派发路径并要求 Supervisor 重新决策，不暂停整个项目。

旧事件没有 `disposition` 时只能标记 ownership 未观测，不能倒推 Supervisor
已经履职；新 S5 验收必须包含一次 `EXECUTE` 和一次合法升级或明确阻塞的证据。

写出决定不算发送，入队不算接单，接单不算完成，结果不算验收。发送后崩溃或 ACK 缺失先对账，不自动换号重派。连续两轮有可执行缺口却无进展，换已授权证据路径或向 Owner 报警。正常运行、等待真实外部条件和暂停不算空转。

### 每轮最小记录（复用 STATUS，不新增数据库）

`时间 | 触发来源及轮次 | 目标 AC | 主控状态证据 | 处置及原因 | 决定/送达/ACK/结果/复核 | 下一触发或重开条件`

启动台分别显示调度、原线程执行、业务推进、Owner 反馈。每项附最后证据时间；无证据显示未知，历史通过不等于当前在线。离线页面仅展示导入或人工核验的记录，不自报实时状态。

### 报告口径与交付卫生

- 数字、比例和进度必须标明统计对象、阶段或分母及排除项；口径变化时分别重算并说明，不能把不同分母的差值当成趋势。
- 样本、局部运行或抽样结论只支持其实际覆盖范围，不得外推全集、类别或长期趋势，除非另有覆盖证据。
- 隔离、剔除或失败重试只落在有证据的最小单元；除非已证明故障是批次级，不得连带放弃整个父任务或批次。
- 默认交付清单、主结果和导出物只包含已接受项；暂缓、隔离、拒绝项另行记录原因、影响范围与重开条件，不依赖读取器自行跳过。

## 上线验收（用有授权、无业务副作用的两步测试）

- [ ] 先问一次“监控情况如何”，不再人工催促。记录最后人工消息时间。自然触发 A 在正确线程产生决定，原主控返回匹配 ACK 和可验证结果。
- [ ] 另一自然触发 B 复核前一结果，并在仍有合法步骤时实际续派，拿到第二份匹配 ACK。记录两轮触发 ID、决定及回执。人工纠偏则重新起算；不能为通过测试虚构业务任务。
- [ ] 重放旧事件、模拟 ACK 延迟、活跃写入、错投子事件：均无重复派发或新建主控。冲突解除后能恢复。
- [ ] 暂停后跨一次自然心跳零派发；撤权或越权请求只能升级。验证 Owner 在约定渠道实际收到测试阻塞及证据，不能用写日志代替。
- [ ] 分开记录“结果就绪至监督复核”“满足派发条件至接单”的时间，标明人工介入次数与重复派发数。5 分钟是目标巡检周期，不是端到端保证。

优先实现决策表、每轮记录和验收卡。暂不新增监督层、第二调度器或通用工作流引擎。
- [ ] 模拟主控可接单但监督仅汇报，确认检查器请求已送达原监督、实际产生新轮次并推进；再模拟连续两次空转，核 Owner 实收升级。两项分别记录 correction 和 escalation。

## 运行端接入契约

1. 从启动台下载检查器绑定，独立核实 seal、sid 和 mid，把绑定放在受信任、非业务可写位置。用已获准的本机调度器将「执行心跳」投递给原 Supervisor，不能投递到新会话。调度器和检查器不共享同一个模型执行轮次。
2. 由可信运行端采集公开调度、会话和队列事件。按 `example.json` 生成完整有序快照，原子替换。示例是合成数据，不能当实测。每项需唯一 id、UTC 毫秒 at、原件定位 ref。只从已核验记录填写，不能让模型自填授权。manual 表示人工介入，pause/resume 为明确暂停/恢复；三者都重置验收。tick 为调度发生，wake 绑定实际原线程 turn，end 必须来自轮次结束与即时状态复查。decision/sent/ack/result/verified 分别记录决定、入队、接单、结果和独立核验；sha 为决定文件摘要，resultSha 为结果摘要。test 必须有独立证据，重放测试不能把重复业务事件写成新事件。
3. 每次监督轮次结束后立即运行 `node guard.js binding.json events.json`。只读输出判定。end 中 authorized 需核实本轮相应编排授权，paused、conflict、supervisorIdle 均须可靠；state=idle 且 work=L1 表示确认主控空闲且有合法未做步骤。未知不推断。L2 需要升级，done 不续派。没有 wake/end 时，检查器无法判断空转；由调度平台独立监测缺失轮次和采集失败。

4. 本版只接本地初始化与回放。不要直接启用旧 guard.js 的投递参数。外部调度需独立核验实时授权、暂停、并发、目标和去重。历史结构通过不代表真实在线。
