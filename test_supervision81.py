"""Redacted supervision regressions. No interaction with real threads, accounts, or systems."""

from copy import deepcopy
import json
from unittest.mock import patch
import uuid
import pytest

import project5
from project5 import Manager
import inbox812
import supervision81 as sup
from test_project5 import ALL, FORM


def reply81(c):
    phase = c["supervisionPhase"]
    goal = c["goal"]
    mandatory = c["criteria"]
    if phase == "GOAL":
        return dict(
            goal=goal,
            verdict="ALIGNED",
            evidence="当前记录无越权",
            action="处理下一缺口",
            card=c["checkpointTemplate"] | dict(risk="避免用候选代替交付", next="核验未过项和证据"),
        )
    if phase == "SURVEY":
        quotes = {name: body.strip()[:20] for name, body in c["sources"].items()}
        steps = [
            dict(
                ac=k,
                criterion=v,
                actor="main",
                issue=c["mandate"]["ownerIssues"].get(k, k.lower()),
                depends=list(mandatory)[:i],
                deliverable=v,
                verify="检查实际输出",
                stop="不符即停",
            )
            for i, (k, v) in enumerate(mandatory.items())
        ]
        return dict(
            survey=dict(
                goal=goal,
                quotes=quotes,
                baseline=c["mandate"]["baseline"],
                findings="核对历史方案及限制",
                gaps=[],
            ),
            route=dict(goal=goal, steps=steps),
        )
    if phase == "PLAN":
        k = c["nextAC"]
        step = c["currentStep"]
        return dict(
            acs=[k],
            task="依据验收约束形成可核实的交付",
            order=dict(
                ac=k,
                issue=step["issue"],
                actor="main",
                method="apply",
                basis=c["allowedBasis"],
                impact=step["deliverable"],
            ),
        )
    if phase == "READY":
        return {"ready": True}
    if phase == "ACK":
        return {"ack": c["assignment"]["id"]}
    if phase == "WORK":
        return {"draft": "核查过的交付内容 " + c["nextAC"]}
    if phase == "REVIEW":
        return {"checks": {k: dict(verdict="PASS", reason="符合", quote="交付内容") for k in c["reviewKeys"]}}
    raise AssertionError(phase)


class Fake:
    def __init__(self, modify=None):
        self.modify = modify
        self.phases = []
        self.roles = []

    def __call__(self, folder, engine, model, sid, prompt, timeout, cancel, **kwargs):
        c = json.loads(prompt.splitlines()[1])
        p = c["supervisionPhase"]
        self.phases.append(p)
        self.roles.append(folder.name)
        assert folder.name == ("main" if p in ("READY", "ACK", "WORK") else "supervisor")
        obj = reply81(c)
        if self.modify:
            obj = self.modify(c, obj) or obj
        return sid or str(uuid.uuid4()), json.dumps(
            dict(tag=prompt.rsplit('"tag":"', 1)[1].split('"')[0], **obj)
        )


def start(root, mod=None, **opts):
    m = Manager(root)
    f = Fake(mod)
    with patch("engines5.installed", return_value=ALL):
        m.start(FORM | dict(main="codex", strict=True, maxCalls=30) | opts, None)
    return m, f


def drive(m, f, steps=40):
    with patch("engines5.turn", f):
        for _ in range(steps):
            if not m.step():
                break
    return m.view()["project"]


def test_goal_survey_before_main_and_no_heartbeat_required(tmp_path):
    m, f = start(tmp_path)
    s = drive(m, f)
    assert f.phases == ["GOAL", "SURVEY", "READY"] + ["PLAN", "ACK", "WORK", "REVIEW"] * 2 + ["GOAL"]
    assert s["ticket"]["kind"] == "final" and not s["checkpoints"][-1]["card"]["remaining"]
    assert [a["order"]["ac"] for a in s["orders"]] == ["AC01", "AC02"]
    assert s["checkpoints"][0]["card"]["remaining"] == ["AC01", "AC02"]
    assert s["reviewSha"] == s["currentDraftSha"]


@pytest.mark.parametrize(
    "phase,field",
    [
        ("GOAL", "goal"),
        ("GOAL", "executor"),
        ("GOAL", "remaining"),
        ("SURVEY", "gaps"),
        ("SURVEY", "miss"),
        ("SURVEY", "actor"),
        ("SURVEY", "quote"),
        ("SURVEY", "tool"),
        ("PLAN", "actor"),
        ("PLAN", "tool"),
        ("PLAN", "issue"),
        ("PLAN", "basis"),
    ],
)
def test_invalid_supervision_never_reaches_work(tmp_path, phase, field):
    def mutate(c, o):
        if c["supervisionPhase"] != phase:
            return
        if field == "goal":
            o["card"]["goal"] = "一次性会话恢复"
        if field == "executor":
            o["card"]["executor"] = "supervisor"
        if field == "remaining":
            o["card"]["remaining"] = []
        if field == "gaps":
            o["survey"]["gaps"] = ["缺少跨项目历史"]
        if field == "miss":
            o["route"]["steps"].pop()
        if field == "actor":
            (o["order"] if phase == "PLAN" else o["route"]["steps"][0])["actor"] = "supervisor"
        if field == "quote":
            o["survey"]["quotes"]["OWNER"] = "不存在的证据"
        if field == "tool":
            o["tools"] = [dict(tool="run_tests")]
        if field == "issue":
            o["order"]["issue"] = "renumbered"
        if field == "basis":
            o["order"]["basis"] = []

    m, f = start(tmp_path, mutate)
    s = drive(m, f)
    assert s["status"] in ("RECONCILE", "OWNER") and "WORK" not in f.phases and "ACK" not in f.phases
    if phase != "PLAN":
        assert "main" not in s["sessions"]


def record(name, status, rank, text):
    return dict(id=name, status=status, rank=rank, text=text)


def test_beta_closed_issue_and_deferred_vs_required(tmp_path):
    old = record("original", "verified", 1, "已解决的问题")
    pack = dict(records=[old], closed={"timing": ["original"]}, issues={"AC01": "timing"}, deferred=["roi"])
    for add in [
        None,
        record("copy", "verified", 2, " 已解决的问题 "),
        record("copy", "unknown", 2, "没有证明"),
    ]:
        h = deepcopy(pack)
        if add:
            h.update(records=[old, add], reopen={"timing": "copy"})
        with pytest.raises(ValueError):
            start(tmp_path, criteria="生产", historyPack=json.dumps(h))
    new = record("update", "verified", 2, "新证据改变处置")
    pack.update(records=[old, new], reopen={"timing": "update"})
    m, f = start(tmp_path, criteria="生产", historyPack=json.dumps(pack))
    assert drive(m, f)["ticket"]["kind"] == "final"
    assert m.view()["project"]["orders"][0]["order"]["basis"][-1] == "update"


def test_wo_verified_not_experiment(tmp_path):
    pack = dict(
        records=[
            record("v33", "verified", 33, "历史"),
            record("v42", "verified", 42, "已生产"),
            record("v43", "experiment", 43, "仅离线试验"),
            record("v5", "unknown", 50, "尚未证实"),
        ],
        issues={"AC01": "core", "AC02": "roi"},
    )
    m, f = start(tmp_path, criteria="主产品\n必须补充标注", historyPack=json.dumps(pack))
    s = drive(m, f)
    assert s["survey"]["baseline"] == "v42" and len(s["orders"]) == 2
    for order in s["orders"]:
        assert "v42" in order["order"]["basis"] and not {"v43", "v5"}.intersection(order["order"]["basis"])


def test_stall_forces_new_method_not_new_number(tmp_path):
    loop = {"n": 0}

    def modify(c, o):
        if c["supervisionPhase"] == "PLAN" and len(c["failedMethods"]) == 2 and loop["n"] == 2:
            # first bad repeat is refused without ever going to Main
            loop["n"] += 1
        elif c["supervisionPhase"] == "PLAN" and len(c["failedMethods"]) == 2:
            o["order"]["method"] = "narrow"
        if c["supervisionPhase"] == "WORK":
            o["draft"] += " " + str(loop["n"])
        if c["supervisionPhase"] == "REVIEW" and loop["n"] < 2:
            o["checks"]["AC01"]["verdict"] = "REVISE"
            loop["n"] += 1

    m, f = start(tmp_path, modify, criteria="完成产品")
    s = drive(m, f)
    assert s["ticket"]["kind"] == "final" and [x["order"]["method"] for x in s["orders"]] == [
        "apply",
        "apply",
        "narrow",
    ]
    assert f.phases.count("PLAN") == 4 and f.phases.count("ACK") == 3


def test_main_ask_returns_to_supervisor(tmp_path):
    first = [True]

    def modify(c, o):
        if c["supervisionPhase"] == "WORK" and first:
            first.pop()
            return {"ask": "主控误以为需要额外权限，能否选用已授权路径？"}

    m, f = start(tmp_path, modify, criteria="完成产品")
    s = drive(m, f)
    assert s["ticket"]["kind"] == "final" and f.phases[6:9] == ["GOAL", "PLAN", "ACK"]
    assert len(s["orders"]) == 2


def test_reject_unknown_unbound_inputs():
    s = {"config": {"treeWrite": True, "oversight": {"sources": {"OWNER": "需求"}}}}
    for names in (["../x"], ["unknown"], ["f", "f"]):
        with pytest.raises(ValueError):
            sup.collect(s, {"inspect": names}, {"f": "说明"})
    sup.collect(s, {"inspect": ["f"]}, {"f": "说明"})
    assert s["inspected"] == {"f": "说明"}


def test_two_identical_inspections_are_not_progress():
    s = {"activeTools": []}
    r = {"tool": "read_source", "path": "x", "sha": "abc"}
    for expected in (False, False, True):
        s["activeTools"].append(r)
        assert sup.stalled(s, [r]) == expected


def test_final_goal_drift_cannot_be_overridden_by_pass(tmp_path):
    def modify(c, o):
        if c["supervisionPhase"] == "GOAL" and c["mandate"]["final"]:
            o["verdict"] = "DRIFT"

    m, f = start(tmp_path, modify, criteria="主产品")
    s = drive(m, f)
    assert s["review"]["AC01"]["verdict"] == "PASS" and s["ticket"]["kind"] == "drift"
    with pytest.raises(ValueError):
        m.control(s["id"], "accept", s["ticket"]["id"])
    original = s["seal"]
    m.control(s["id"], "feedback", s["ticket"]["id"], "核对目标，不可扩权")
    f.modify = None
    s = drive(m, f, 2)
    assert s["seal"] == original and f.phases[-2:] == ["GOAL", "SURVEY"]
    assert not s["review"] and not s["assignment"] and not s.get("ackId")


def test_recovery_cannot_replace_root_or_assignment(tmp_path):
    m, f = start(tmp_path, criteria="保留根目标")
    s = drive(m, f, 5)
    assert s["phase"] == "WORK"
    m = Manager(tmp_path)
    m.control(s["id"], "resume")
    m.projects[s["id"]]["ackId"] = "other"
    s = drive(m, f)
    assert s["status"] == "RECONCILE" and "WORK" not in f.phases


def test_late_goal_and_bad_final_are_not_deliveries(tmp_path):
    def modify(c, o):
        if c["supervisionPhase"] == "GOAL" and c["mandate"]["final"]:
            o["card"]["goal"] = "回声测试"

    m, f = start(tmp_path, modify, criteria="交付产品")
    s = drive(m, f)
    assert s["status"] == "RECONCILE" and not s["ticket"]


def test_strict_accept_bound_to_latest_goal_and_review(tmp_path):
    m, f = start(tmp_path, criteria="验收交付")
    s = drive(m, f)
    m.projects[s["id"]]["orders"][0]["order"]["method"] = "other"
    with pytest.raises(ValueError):
        m.control(s["id"], "accept", s["ticket"]["id"])
    assert m.view()["project"]["status"] == "OWNER"


def test_priority_and_untrusted_references(tmp_path):
    rec = record("good", "verified", 42, "已验证")
    for h in [
        dict(records=[rec, dict(rec, id="conflict")]),
        dict(issues={"AC01": "later"}, deferred=["later"]),
        dict(references=["outside.py"]),
        dict(records=[dict(rec, rank=True)]),
        dict(records=[dict(rec, text=" ")]),
        dict(closed={"x": ["good"]}),
    ]:
        with pytest.raises(ValueError):
            start(tmp_path, criteria="交付", historyPack=json.dumps(h))
    assert not list(tmp_path.glob("job-*"))


def test_concrete_beta_and_wo_final_scopes(tmp_path):
    for i, (criteria, issues, deferred) in enumerate(
        [
            ("合格数达标", {"AC01": "core"}, ["roi"]),
            ("合格数达标\n完成标注", {"AC01": "core", "AC02": "roi"}, []),
        ]
    ):
        root = tmp_path / str(i)
        root.mkdir()
        m, f = start(root, criteria=criteria, historyPack=json.dumps(dict(issues=issues, deferred=deferred)))
        s = drive(m, f)
        assert s["ticket"]["kind"] == "final"
        assert [a["order"]["issue"] for a in s["orders"]] == list(issues.values())
        assert m.control(s["id"], "accept", s["ticket"]["id"])["project"]["status"] == "DONE"


def test_browser_strict_default(tmp_path):
    import threading
    import launch
    from playwright.sync_api import sync_playwright, expect

    m = project5.Manager(tmp_path)
    server = launch.serve(m)
    f = Fake()
    threading.Thread(target=server.serve_forever, daemon=True).start()
    try:
        with (
            patch("engines5.installed", return_value=ALL),
            patch("engines5.turn", f),
            sync_playwright() as pw,
        ):
            m.run()
            browser = pw.chromium.launch()
            page = browser.new_page(viewport=dict(width=1250, height=960))
            page.set_default_timeout(11000)
            page.goto("http://" + server.host + "/#" + server.key)
            expect(page.locator("#health")).to_have_text("本机已连接")
            expect(page.locator("[name=strict]")).to_be_checked()
            page.click("#sample")
            page.select_option("[name=authority]", "auto")
            page.check("[name=consent]")
            page.click("#start")
            expect(page.locator("#accept")).to_be_visible()
            expect(page.locator("#coverage")).to_contain_text("3 / 3")
            expect(page.locator("#baseline")).to_contain_text("来源")
            page.locator("#oversight summary").click()
            expect(page.locator("#trace81")).to_contain_text("Main")
            page.set_viewport_size(dict(width=375, height=812))
            assert page.evaluate("document.documentElement.scrollWidth") == 375
            browser.close()
    finally:
        m.close()
        server.shutdown()
        server.server_close()


def test_failure_while_building_survey_is_visible_before_send(tmp_path):
    m, f = start(tmp_path)
    s = drive(m, f, 1)
    assert s["phase"] == "SURVEY"
    with patch("project5.prompt", side_effect=KeyError("SURVEY")):
        state = drive(m, f, 1)
    assert state["status"] == "RECONCILE" and not state["pending"]
    assert state["calls"] == 1 and f.phases == ["GOAL"] and "尚未发送" in state["notice"]


def test_unselected_experiment_and_evidence_omission(tmp_path):
    records = [record("dep", "verified", 42, "实际验收"), record("exp", "experiment", 43, "实验结果")]
    pack = json.dumps(dict(records=records))
    for i, basis in enumerate([["exp"], ["OWNER"], ["dep", "exp"]]):
        folder = tmp_path / str(i)
        folder.mkdir()

        def mutate(c, o):
            if c["supervisionPhase"] == "PLAN":
                o["order"]["basis"] = basis

        m, f = start(folder, mutate, criteria="交付", historyPack=pack)
        assert drive(m, f)["status"] == "RECONCILE" and "ACK" not in f.phases


def test_approval_does_not_skip_ack_or_change_oversight(tmp_path):
    m, f = start(tmp_path, authority="confirm", criteria="交付")
    s = drive(m, f)
    assert s["ticket"]["kind"] == "dispatch" and "WORK" not in f.phases
    m.control(s["id"], "approve", s["ticket"]["id"])
    state = drive(m, f)
    assert state["ticket"]["kind"] == "final"
    assert state["routeSeal"] == s["routeSeal"] and f.phases[-4:] == ["ACK", "WORK", "REVIEW", "GOAL"]


def test_reporting_and_delivery_hygiene_reaches_roles(tmp_path):
    seen = {}

    def capture(c, obj):
        if c["supervisionPhase"] == "GOAL":
            seen["roleBoundary"] = c["roleBoundary"]
        return obj

    m, f = start(tmp_path, capture)
    drive(m, f, 1)
    for word in ("统计对象", "分母", "样本", "最小单元", "默认交付清单"):
        assert word in seen["roleBoundary"]

    state = {
        "config": {
            "goal": "交付",
            "acs": {"AC01": "验证"},
            "limits": {},
            "maxCalls": 2,
        },
        "phase": "RUN",
        "calls": 0,
        "events": [],
        "run85": {"handoffs": []},
        "inbox": [{"text": "这个数字的口径是什么？"}],
    }
    prompt = inbox812.prompt(state, "tag")
    for word in ("统计对象", "分母", "样本", "最小单元", "默认交付清单"):
        assert word in prompt
