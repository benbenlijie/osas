"""Read-only local evidence for a stopped dispatcher. Never resume an agent or run tests here."""

import json
import os
from pathlib import Path
import re
import subprocess
import time

import binding71
from channel import check
import taskplan
from job6 import read_file
from supervise4 import digest, unique_fields
import takeover89
import workspace8
from transport import read_sql


def available(s):
    return s["status"] == "RECONCILE" or (s["ticket"] or {}).get("kind") == "diagnosis"


def _json(f):
    return json.loads(read_file(f, 4_000_000), object_pairs_hook=unique_fields)


def _receipts(s, folder):
    for number, r in enumerate(s["receipts"], 1):
        if r["tag"] != f"{s['id']}-{number}" or r["session"] != s["sessions"][r["role"]]:
            return False
        if s["config"].get("target") or s["config"].get("oversight") or r["phase"] == "MESSAGE":
            data = _json(folder / f"turn-{number:02}.json")
            if not (
                data["session"] == r["session"]
                and data.get("usage") == s.get("usageByTurn", {}).get(r["tag"])
                and data["request"] == {k: r[k] for k in r if k not in ("session", "end", "outputSha")}
                and digest(data["prompt"]) == r["inputSha"]
                and digest(data["reply"]) == r["outputSha"]
            ):
                return False
    return True


def _tools(s, folder, tools):
    groups = {}
    for row in tools:
        tag = row["tag"]
        check(re.fullmatch(re.escape(s["id"]) + r"-[1-9][0-9]{0,3}", tag), "工具编号不符")
        receipt = s["receipts"][int(tag.split("-")[-1]) - 1]
        check(
            receipt["tag"] == tag and receipt["role"] == "main" and receipt["phase"] == "WORK", "工具回执不符"
        )
        groups.setdefault(tag, []).append(row)
    for tag, expected in groups.items():
        lines = read_file(folder / ("tools-" + tag + ".jsonl"), 262144).splitlines()
        check(
            [json.loads(line, object_pairs_hook=unique_fields) for line in lines] == expected,
            "工具日志不一致",
        )


def _channel(c, role, sid):
    if c[role] != "codex":
        return "请到对应 CLI 核对是否仍在执行"
    try:
        home = Path(os.environ.get("CODEX_HOME", Path.home() / ".codex"))
        check(
            home.is_absolute()
            and home.resolve(strict=True) == home
            and re.fullmatch(r"[a-f0-9]{8}(?:-[a-f0-9]{4}){3}-[a-f0-9]{12}", sid),
            "未知通道",
        )
        check(
            read_sql(home / "state_5.sqlite", "SELECT 1 FROM threads WHERE id=? AND archived=0", (sid,))
            == [(1,)],
            "会话不在当前本机记录中",
        )
        takeover89._idle(home, sid)
        return "未发现写锁、排队或活跃自动化；不代表请求已完成"
    except takeover89.WriterBusy:
        return "存在写入者：等待原操作结束，禁止删锁"
    except (ValueError, OSError, RuntimeError):
        return "存在排队、自动化或本地状态无法确认，请检查原客户端"


def report(s, folder, target, known):
    check(available(s) and folder.name == "job-" + s["id"] and folder.resolve() == folder, "项目不可核查")
    c = s["config"]
    req = s.get("pending") or {}
    n = s["calls"]
    phase = req.get("phase", s["phase"])
    rows = []

    def add(title, value):
        rows.append(dict(title=title, value=value))

    raw = json.loads(read_file(folder / "state.json", 32_000_000), object_pairs_hook=unique_fields)
    check(
        raw["digest"] == known == digest(raw["state"]) == digest(s) and digest(c) == s["seal"],
        "记录摘要或授权不一致。暂停操作，保留原文件，不要编辑状态或重发。",
    )
    add(
        "项目时间",
        "已到截止时间，不能再使用原预算" if time.time() >= s["deadline"] else "尚在时限内，停止时仍计时",
    )
    add("本地项目", "状态与授权摘要一致；本次只读，不会请求模型或恢复项目。")
    add("监督方式", "接管原 Supervisor" if c.get("adopt") else "新建 Supervisor，未接管外部会话")
    if s.get("notice"):
        add("停止原因", s["notice"])
    cli = s.get("cliFailure")
    if cli and req.get("tag") == cli["tag"]:
        parts = [cli["stage"], cli["code"]]
        for key, label in (("exitCode", "退出码"), ("outputBytes", "输出字节"), ("lastEvent", "最后事件"),
                           ("hint", "错误提示分类"), ("errno", "系统错误码"), ("limit", "字节上限")):
            if key in cli:
                parts.append(f"{label} {cli[key]}")
        add("CLI 诊断", " · ".join(parts) + "。仅为本地观测，不确认供应商处理结果或费用。")
    failure = s.get("requestFailure")
    if failure and req.get("tag") == failure["tag"]:
        limit = "项目截止" if failure["projectLimited"] else "单次请求截止"
        output = failure["lastOutput"]
        last = time.strftime("%H:%M:%S", time.localtime(output)) if output else "未观测到"
        end = time.strftime("%Y-%m-%d %H:%M:%S", time.localtime(failure["cutoff"]))
        add("请求计时", f"配置 {c['requestMinutes']} 分钟 · {limit} {end} · 停止时用时 {failure['elapsed']} 秒。"
            f"最近 CLI 输出：{last}。输出不代表处理成功，静默不证明卡死。")
    if (s.get("ticket") or {}).get("kind") == "diagnosis":
        add("停损", "诊断或返工没有通过，不能将诊断结果当成验收。请核对最后的隔离测试和修改记录。")
    add("角色请求", f"登记 {n} 次，收到 {len(s['receipts'])} 份。回执仅证明收到，不等于验收通过。")
    try:
        verified = _receipts(s, folder)
    except (ValueError, OSError, TypeError, KeyError, RuntimeError):
        verified = False
    add(
        "已收到的回执",
        "编号、会话及已归档的输入输出摘要一致" if verified else "缺失或与归档不一致，不能据此放行",
    )
    if not verified:
        add("提示", "回执原件未通过核对。不要据此批准、恢复或重新发送。")
    if not req and s["receipts"]:
        last = s["receipts"][-1]
        add(
            "最后收到",
            f"{last['role']} · {last['phase']} · 第 {len(s['receipts'])} 次请求。回复存在不代表格式、目标或证据已验证。",
        )
    if req:
        role = {"main": "Main", "supervisor": "Supervisor"}.get(req.get("role"), "控制器")
        stopped = next(
            (e["at"] for e in reversed(s["events"]) if e["kind"] == "error"), s["events"][-1]["at"]
        )
        timing = f"至停止记录约 {max(0, round(stopped - req['at']))} 秒" if "at" in req else "用时未知"
        tag = f"第 {n} 次请求" if req.get("role") else req.get("tag", "编号未知")
        add("未确认步骤", f"{role} · {phase} · {tag} · {timing}")
        if req.get("role"):
            add(
                "本轮本地记录",
                "已存在轮次文件，须独立核对"
                if os.path.lexists(folder / f"turn-{n:02}.json")
                else "未找到正式轮次文件，不能判断供应商是否已处理或计费",
            )
            if phase == "WORK" and c.get("treeWrite"):
                check(req["tag"] == f"{s['id']}-{n}", "请求标识异常")
                add(
                    "本轮工具日志",
                    "存在，需核对部分改动"
                    if os.path.lexists(folder / ("tools-" + req["tag"] + ".jsonl"))
                    else "未找到本轮工具日志",
                )
    for role, sid in s["sessions"].items():
        add("Main 通道" if role == "main" else "Supervisor 通道", _channel(c, role, sid))
    if c.get("treeWrite"):
        tools = [t for log in s.get("workLog", []) for t in log] + s.get("activeTools", [])
        if tools:
            try:
                _tools(s, folder, tools)
                add("工具原件", "登记的工具记录与本地逐轮日志一致")
            except (OSError, ValueError, TypeError, KeyError, IndexError, RuntimeError):
                add("工具原件", "登记工具与逐轮日志不符或无法读取。保留现场，不要重试。")
        reads = sum(r["tool"] == "read_source" for r in tools)
        writes = sum(r["tool"] in ("replace_source", "create_source") for r in tools)
        add(
            "已登记的工具",
            f'读取 {reads} 次，写入 {writes} 次，测试 {sum(r["tool"]=="run_tests" for r in tools)} 次',
        )
        try:
            expected = s.get("workingDraft") or s["draft"] or c["original"]
            cfg, tree, files = workspace8.check_target(target, folder.parent, c["target"], expected)
            check(str(tree) == s["treeLocation"], "工作树路径变化")
            changes = [k for k in cfg["files"] if files.get(k) != c["original"][k]]
            add(
                "工作树",
                f"回读 {len(files)} 份文件，与登记现场一致。"
                + ("相对基线变更：" + "、".join(changes) if changes else "与原始基线相同。"),
            )
        except (OSError, ValueError, KeyError, TypeError, RuntimeError, subprocess.SubprocessError):
            add("工作树", "无法确认或与登记现场不符。保留现有目录和未提交改动，不要覆盖或清理。")
    add(
        "交付记录",
        "有操作回执，请与实际目标比对" if s.get("result") else "未登记执行或导出回执；不能据此排除外部副作用",
    )
    recoverable = bool(
        s.get("quarantineSha")
        and req
        and not c.get("treeWrite")
        and not s.get("result")
        and time.time() < s["deadline"]
        and n < taskplan.max_calls(s)
        and verified
    )
    if recoverable:
        try:
            q = _json(folder / f"quarantine-{n:02}.json")
            recoverable = (
                digest(q) == s["quarantineSha"]
                and n == len(s["receipts"]) + 1
                and req["tag"] == f"{s['id']}-{n}"
                and not os.path.lexists(folder / f"turn-{n:02}.json")
                and binding71.eligible(s, q, time.time())
            )
        except (ValueError, KeyError, OSError, TypeError, AttributeError, RuntimeError):
            recoverable = False
    steps = []
    if req.get("role"):
        if failure:
            steps.append("请核对最后一轮与本机工具日志。未确认前禁止重发，不能假定请求已撤回或未收费。")
        elif "超时" in s.get("notice", ""):
            steps.append(
                "这是单次请求超时或中断，和项目总时限不同。先检查模型服务和本机进程是否仍在运行，未确认前不要再次发送。"
            )
        if s["sessions"].get(req["role"]):
            steps.append(
                "按「运行状态」中的角色和会话 ID，只读查看原客户端末轮。核对请求编号、是否完成、有无其他写入者；不要在该会话追加消息。"
            )
        else:
            steps.append("该角色尚未绑定会话。按时间和请求编号在原客户端只读核对，不猜测会话，不另起请求。")
    if phase == "MESSAGE":
        steps.append("核对消息区的原问题及原 Supervisor 会话末轮；答案未核实，不能当作批准或派单。")
    if phase in ("EXECUTE", "MERGE") or s.get("result"):
        steps.append(
            "先核对原分支提交、导出补丁或作业槽位与执行回执。即使页面没有结果，也不要重复执行、合并或回滚。"
        )
    elif phase == "PREPARE":
        steps.append(
            "查看项目目录的 prepared/intent.json 和主仓 git worktree list，核对是否已建分支，不要重复创建。"
        )
    elif c.get("treeWrite"):
        steps.append(
            "在「项目工作区」所列工作树比对 git status --short、git diff 和新增文件。测试未通过或改动不明时保留目录，先人工审查。"
        )
    if recoverable:
        steps.append(
            "仅在确认与原会话完整回复一致后，对去首尾空白的回复按 UTF-8 计算 SHA-256，填入下方「离线重验并暂停」。不要直接照抄页面摘要。成功后仍须手动继续。"
        )
    else:
        steps.append(
            "本次不能直接恢复。核对是否存在在途任务和已产生的结果；有疑问就保持停止。确认无冲突、已保留需用的改动后，可在「运行状态」结束项目或结束接管，再重新检查目录并授权新项目。"
        )
    return dict(id=s["id"], rev=s["rev"], at=time.time(), rows=rows, steps=steps, recoverable=recoverable)


def previous(version):
    """Opt-in, summary only. Never instantiate Manager on an earlier state (it can resume jobs)."""
    check(version in ("8.10", "8.11", "8.12", "8.13", "8.14"), "不支持的旧版本")
    root = Path.home() / ".local/state" / ("osas" + version.replace(".", ""))
    check(
        root.resolve() == root
        and root.is_dir()
        and root.stat().st_uid == os.getuid()
        and not root.stat().st_mode & 0o077,
        "没有找到该版本的私有状态目录",
    )
    jobs = []
    for folder in root.glob("job-*"):
        check(
            re.fullmatch("job-[a-f0-9]{24}", folder.name)
            and folder.resolve() == folder
            and folder.is_dir()
            and folder.stat().st_uid == os.getuid()
            and not folder.stat().st_mode & 0o077,
            "旧项目目录异常",
        )
        data = json.loads(read_file(folder / "state.json", 32_000_000), object_pairs_hook=unique_fields)
        s = data["state"]
        if s["version"] == version and available(s):
            jobs.append((s, folder, data["digest"]))
    check(len(jobs) == 1, "没有唯一的待核查项目，请在旧版看板核对。")
    s, folder, known = jobs[0]
    check(s["config"].get("repository") and s["config"].get("treeWrite"), "旧版仅支持自动工作树停单")
    result = report(s, folder, folder / "prepared/target.json", known)
    result.pop("id")
    result["name"] = s["config"]["name"]
    result["steps"].insert(
        0, f"这是 {version} 的只读报告。请在原版看板查看运行状态、会话和工作树。不会导入、结束或恢复旧任务。"
    )
    last = json.loads(read_file(folder / "state.json", 32_000_000), object_pairs_hook=unique_fields)
    check(
        last["digest"] == known == digest(last["state"]),
        "旧状态变化，请重新核查",
    )
    return result
