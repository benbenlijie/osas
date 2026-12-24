"""One bounded recovery per failure class. Never infer success or perform a write here."""

import json

import fault84
import remedy84
import syntax84
from channel import check
from supervise4 import digest, unique_fields


HINTS = {
    "early-close": "findings 后多了一个右花括号。gaps 仍是 survey 的成员。",
    "fence": "去掉 Markdown 围栏，直接输出 JSON 对象。",
    "comma": "最外层对象末尾不得有尾逗号。",
    "json": "工具答复必须是单个合法 JSON 对象，不要有尾随内容、重复字段或多余括号。",
}


def enabled(s):
    c = s["config"]
    return (
        c.get("autoRecover") is True
        and c.get("treeWrite") is True
        and c.get("oversight")
        and c["authority"] == "auto"
        and not s.get("result")
        and not s.get("ticket")
    )


def classify_reply(s, req, reply, now):
    """Only a durably received, malformed planning turn may request fresh output."""
    phase = req["phase"]
    if not (
        enabled(s)
        and phase in ("SURVEY", "PLAN")
        and req["role"] == "supervisor"
        and phase == s["phase"]
        and s["pending"] is None
        and not s.get("format84")
        and s["calls"] < s["config"]["maxCalls"]
        and now < s["deadline"]
    ):
        return False
    receipt = s["receipts"][-1]
    check(
        receipt["tag"] == req["tag"] == f"{s['id']}-{s['calls']}"
        and receipt["session"] == s["sessions"]["supervisor"]
        and receipt["outputSha"] == digest(reply),
        "格式回执不符",
    )
    try:
        json.loads(reply, object_pairs_hook=unique_fields)
        return False
    except json.JSONDecodeError as exc:
        kind = syntax84.classify(reply, req["tag"], phase)
        if kind not in HINTS:
            return False
        s["format84"] = dict(
            phase=phase, kind=kind, turn=s["calls"], offset=exc.pos, answerSha=receipt["outputSha"]
        )
        return True


def work_format_reply(s, req, reply, exc, now):
    """Allow one bounded re-answer when Main returns malformed JSON before any tool runs."""
    if not (
        enabled(s)
        and req["phase"] == "WORK"
        and req["role"] == "main"
        and s["phase"] == "WORK"
        and s.get("pending") == req
        and req["tag"] == f"{s['id']}-{s['calls']}"
        and not s.get("format84")
        and not s.get("encoding84")
        and s["calls"] < s["config"]["maxCalls"]
        and now < s["deadline"]
    ):
        return False
    s["format84"] = dict(
        phase="WORK",
        kind="json",
        turn=s["calls"],
        offset=exc.pos,
        answerSha=digest(reply),
    )
    return True


def protected_paths(s):
    from profile87 import is_test

    return [p for p in s["config"]["original"] if is_test(p)]


def guard_batch(s, batch):
    if not enabled(s):
        return
    for i, op in enumerate(batch):
        check(op["tool"] != "run_tests" or i == len(batch) - 1, "测试须是本批最后一项")
        if s.get("repair84", {}).get("stage") == "WORK":
            if op["tool"] in ("replace_source", "move_source", "delete_source"):
                check(op["path"] not in protected_paths(s), "返工不得修改测试")
            if op["tool"] == "move_source":
                check(op["to"] not in protected_paths(s), "返工不得修改测试")


def after_batch(s, rows):
    """Queue a durable probe only for the exact materialized, failed snapshot."""
    if not enabled(s) or rows[-1]["tool"] != "run_tests":
        return ""
    row = rows[-1]
    check(row["draftSha"] == digest(s["workingDraft"]), "测试结果与当前工作树不匹配")
    if row["status"] == "PASS":
        return ""
    if row["status"] != "FAIL":
        return "测试不完整、超时或环境不可用，不能作为可修复的用例失败。"
    previous = s.get("repair84")
    if previous:
        ac = s["assignment"]["order"]["ac"]
        archive = s.get("run85", {}).get("resolved", [])
        if (
            not s["config"].get("continuous")
            or previous["stage"] != "VERIFIED"
            or ac == previous["fault"]["ac"]
            or any(r["ac"] == ac for r in archive)
        ):
            return "自动返工次数已用尽，复测仍失败。保留现场，不再派发。"
        check(
            previous["retest"]["status"] == "PASS" and previous["retest"]["draftSha"] == previous["afterSha"],
            "缺少修复复测",
        )
        s["run85"].setdefault("resolved", []).append(
            dict(
                ac=previous["fault"]["ac"],
                fault=previous["fault"],
                diagnosis=previous["diagnosis"],
                verification=previous["verification"],
                retest=previous["retest"],
            )
        )
        s.pop("repair84")
    if set(protected_paths(s)) == set(s["workingDraft"]):
        return "仅授权测试文件，不能自动改测试以求通过。"
    s["probe84"] = dict(sha=row["draftSha"], offset=len(s["activeTools"]), order=s["assignment"]["id"])
    return ""


def plan_repair(s, receipt, files):
    """The normal test failed and the independent diagnostic replay agreed."""
    import supervision81 as sup

    sup.execution_ready(s)
    a = s["assignment"]
    card = a["order"]
    probe = s["probe84"]
    check(
        enabled(s)
        and not s.get("repair84")
        and receipt["status"] == "FAIL"
        and receipt["draftSha"] == probe["sha"] == digest(s["workingDraft"])
        and probe["order"] == a["id"]
        and probe["offset"] == len(s["activeTools"])
        and s["activeTools"][-1]["status"] == "FAIL"
        and s["activeTools"][-1]["draftSha"] == probe["sha"],
        "失败证据或原任务不符",
    )
    fault84.validate(receipt["rows"], files, nested=s["config"].get("target", {}).get("layout") == "auto86")
    check(
        all(files[p] == body for p, body in s["workingDraft"].items() if body is not None), "故障复现前件不符"
    )
    fault = {k: card[k] for k in ("ac", "issue", "method")}
    fault.update(id=digest([s["seal"], probe, receipt])[:16], rows=receipt["rows"], draftSha=probe["sha"])
    s.pop("probe84")
    s["repair84"] = dict(
        stage="PLAN", fault=fault, probe=probe, receipt=receipt, before=s["workingDraft"].copy()
    )
    sup.fail_method(s, "已独立复现测试失败。分析定位证据，改换方法，只返工原验收项。")
    s.update(phase="PLAN", assignment=None, ackId=None, idleBatches=0)
    s.pop("testReceipt", None)


def planning_ac(s):
    r = s.get("repair84")
    if r and r["stage"] == "PLAN":
        return r["fault"]["ac"]


def verify_fix(s, draft, tools):
    r = s["repair84"]
    check(
        r["stage"] == "WORK"
        and s["assignment"]["id"] == r["assignment"]
        and s["ackId"] == r["assignment"]
        and digest(r["before"]) == r["fault"]["draftSha"],
        "返工绑定失配",
    )
    split = r["probe"]["offset"]
    check(
        0 < split <= len(tools)
        and tools[split - 1]["tool"] == "run_tests"
        and tools[split - 1]["status"] == "FAIL"
        and tools[split - 1]["draftSha"] == r["fault"]["draftSha"]
        and r["receipt"]["rows"] == r["fault"]["rows"]
        and r["fault"]["id"] == digest([s["seal"], r["probe"], r["receipt"]])[:16]
        and r["diagnosis"] == s["assignment"]["diagnosis"],
        "故障记录变化",
    )
    recent = tools[split:]
    remedy84.validate_fix(r["before"], draft, protected_paths(s), recent)
    last = next(v for v in reversed(recent) if v["tool"] == "run_tests")
    check(last["draftSha"] == digest(draft), "复测对象失配")
    r.update(stage="REVIEW", afterSha=last["draftSha"])


def verify_review(s, confirmation):
    r = s["repair84"]
    t = s["testReceipt"]
    check(
        r["stage"] == "REVIEW"
        and t["status"] == "PASS"
        and t["draftSha"] == r["afterSha"] == digest(s["draft"])
        and s["assignment"]["id"] == r["assignment"] == s["ackId"]
        and type(confirmation) is dict
        and set(confirmation) == {"fault", "why"}
        and confirmation["fault"] == r["fault"]["id"]
        and type(confirmation["why"]) is str
        and 0 < len(confirmation["why"].strip()) <= 500
        and len(confirmation["why"]) <= 500
        and confirmation["why"].strip() not in (r["fault"]["id"], r["diagnosis"]["path"], "PASS", "why")
        and "\0" not in confirmation["why"],
        "缺少本轮修复复核",
    )
    r.update(stage="VERIFIED", verification=confirmation, retest=t.copy())


def prompt(s, phase, ctx, ins):
    if not enabled(s):
        return
    damaged = s.get("encoding84")
    if damaged and not damaged.get("submittedAt") and phase == "WORK":
        ctx["encodingFault"] = damaged["paths"]
        ins[phase] += (
            " 上次工具请求的 new 引入 U+FFFD 损坏字符，整批未执行。核对 encodingFault、原文和真实 sha 后重新给出正确的新请求，不能猜字或削弱断言。"
        )
    correction = s.get("format84")
    if correction and phase == correction["phase"] and not correction.get("correctedAt"):
        ctx["formatCorrection"] = dict(reason=HINTS[correction["kind"]], offset=correction["offset"])
        ins[phase] += (
            " 上次格式错误，整份未采用。按 formatCorrection 在本轮完整重新作答，使用末尾新 tag；不要输出任何解释或 Markdown。"
        )
    if phase == "WORK":
        ins[phase] += " run_tests 必须是本批最后一项。失败后由控制器组织诊断，不自行改换任务或放宽测试。"
    r = s.get("repair84")
    if not r or r["stage"] == "VERIFIED":
        return
    ctx["failure"] = r["fault"]
    ctx["frozenTests"] = protected_paths(s)
    ctx["repairRule"] = (
        "已在相同候选独立复现。位置仅供定位，不是根因或授权。保留所有原测试及断言。返工期间不得修改测试或新建文件，禁止跳过、伪造或减弱测试。证据不足时只回 ask。"
    )
    if phase == "PLAN":
        ctx["failedSnapshot"] = r["before"]
        ins[phase] += (
            " 当前是失败后的唯一返工机会。依据 failure.rows 和 failedSnapshot 诊断，在原验收项上重新派单给同一 main。"
            "不得沿用失败 method。除 acs、task、order 外，顶层还须有 diagnosis 对象，严格含 "
            '{"fault":"逐字复制failure.id","path":"原样复制一条失败记录的path","line":123,'
            '"cause":"原因与依据","change":"最小修复动作","verify":"如何验证反例与回归"}。line 须用对应失败行的真实整数替换 123。三段各1–500字符、互不相同。'
        )
    elif phase == "WORK":
        ins[phase] += (
            " 必须在返工接单后实际改动非测试源码并重新 run_tests，再等新回执后交 worked；禁止只重跑。"
        )
    elif phase == "REVIEW":
        ctx["repairPlan"] = r["diagnosis"]
        ins[phase] += (
            " 对照失败原因、变更及独立复测；确认故障已修复且全部通过时，在 checks、evidence 外，顶层另附 "
            'verification:{"fault":"逐字复制failure.id","why":"修复前后对照与反例核验依据，1–500字符"}；未解决则 REVISE，不带 verification。'
        )


def corrupted_batch(s, batch):
    """Reject damaged text before the first tool runs. Never edit or replay the batch."""
    if not enabled(s):
        return []
    edits = [op for op in batch if op["tool"] == "replace_source"]
    broken = [op["path"] for op in edits if op["new"].count("\ufffd") > op["old"].count("\ufffd")]
    if not broken:
        return []
    from job6 import sha

    rows = s.get("activeTools", [])
    check(
        not s.get("encoding84")
        and not s.get("repair84")
        and not any(
            r["tool"] in ("replace_source", "create_source", "move_source", "delete_source")
            for r in rows
        ),
        "已有写入或重复编码故障",
    )
    seen = {r["path"] for r in rows if r["tool"] == "read_source"}
    draft = s["workingDraft"]
    for op in edits:
        name = op["path"]
        check(
            name in draft
            and name in seen
            and sha(draft[name].encode()) == op["before"]
            and op["old"]
            and draft[name].count(op["old"]) == 1,
            "非当前操作",
        )
    return sorted(set(broken))
