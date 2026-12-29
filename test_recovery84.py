"""Deterministic roles, real worktree protocol, real isolated failure reproduction and retest."""

import json
import uuid
from unittest.mock import patch

import pytest

import agent8
import project5
import targets6
import tools8
import workspace8
from job6 import sha
from supervise4 import digest
from test_supervision81 import reply81, drive
from test_workspace8 import tree, SRC  # noqa: F401


async def local_tools(cwd, job, target, tag, batch):
    tools = tools8.Workspace(job, target, tag)
    assert tools.tree == cwd
    results = [dict(tool=v["tool"], path=v.get("path"), result=json.loads(tools.call(**v))) for v in batch]
    return list(map(json.loads, tools.log.read_text().splitlines())), results


class Scenario:
    def __init__(self, problem=""):
        self.problem = problem
        self.calls = []
        self.ids = {}
        self.first = True
        self.bad = True
        self.encoding = True

    def __call__(self, folder, engine, model, sid, text, timeout, cancel, **opts):
        ctx = json.loads(text.splitlines()[1])
        phase = ctx["supervisionPhase"]
        role = "supervisor" if folder.name == "supervisor" else "main"
        assert self.ids.get(role) == sid
        assert role == ("main" if phase in ("READY", "ACK", "WORK") else "supervisor")
        uid = self.ids.setdefault(role, str(uuid.uuid4()))
        tag = text.rsplit('"tag":"', 1)[1].split('"')[0]
        self.calls.append((phase, uid, tag, ctx))
        issue = self.problem
        row = (ctx.get("failure") or {}).get("rows", [None])[0]
        if phase == "WORK":
            if self.first:
                self.first = False
                obj = {"tools": [dict(tool="read_source", path="value.py")]}
            elif self.bad:
                if issue == "encoding" and self.encoding:
                    self.encoding = False
                    op = dict(
                        tool="replace_source",
                        path="value.py",
                        old="1",
                        new="\ufffd",
                        before=sha(SRC["value.py"].encode()),
                    )
                    obj = {"tools": [op, dict(tool="run_tests")]}
                else:
                    self.bad = False
                    obj = {
                        "tools": [
                            dict(
                                tool="replace_source",
                                path="value.py",
                                old="1",
                                new="3",
                                before=sha(SRC["value.py"].encode()),
                            ),
                            dict(tool="run_tests"),
                        ]
                    }
                    if issue == "baseline":
                        obj = {"tools": [dict(tool="run_tests")]}
            elif ctx["inProgress"][-1]["status"] == "FAIL":
                assert row == dict(path="test_value.py", line=4, kind="AssertionError")
                assert ctx["assignment"]["diagnosis"]["fault"] == ctx["failure"]["id"]
                old = "1" if issue == "baseline" else "3"
                op = dict(
                    tool="replace_source",
                    path="value.py",
                    old=old,
                    new="4" if issue == "again" else "2",
                    before=sha(("value = " + old + "\n").encode()),
                )
                if issue == "edit-test":
                    op.update(path="test_value.py")
                obj = {"tools": [op, dict(tool="run_tests")]}
                if issue == "nochange":
                    obj = {"worked": True}
            else:
                obj = {"worked": True}
        elif phase == "REVIEW":
            obj = dict(
                checks={"AC01": dict(verdict="PASS", reason="当前稿已验证", quote="value = 2")},
                evidence={"value.py": "value = 2"},
            )
            if issue != "no-proof":
                obj["verification"] = dict(fault=ctx["failure"]["id"], why="原错误值已替换，反例通过")
        else:
            obj = reply81(ctx)
            if phase == "PLAN" and row:
                obj["order"]["method"] = "apply" if issue == "same" else "correct"
                obj["diagnosis"] = dict(
                    fault=ctx["failure"]["id"],
                    path=row["path"],
                    line=4,
                    cause="返回值错误",
                    change="修正为二",
                    verify="固定测试复验",
                )
                if issue == "misbound":
                    obj["diagnosis"]["line"] = 3
        if obj.get("worked") is True:
            obj["disclosure"] = dict(facts=[], unknowns=[])
        if phase == "REVIEW":
            obj["dispositions"] = {}
        raw = json.dumps(dict(tag=tag, **obj), ensure_ascii=False)
        if phase == "SURVEY" and issue in ("format", "double", "stale", "timeout", "missing", "duplicate"):
            if issue == "timeout":
                raise TimeoutError("private marker")
            if issue == "duplicate":
                raw = raw.replace('"survey":', '"tag":"bad","survey":')
            if issue == "missing":
                raw = raw.replace('"quotes":', '"invalid":')
            elif not ctx.get("formatCorrection") or issue == "double":
                raw = raw.replace(', "gaps":', '}, "gaps":')
                if issue == "stale":
                    raw = raw.replace(tag, "old")
        return uid, raw


def setup(fixture, monkeypatch, **changes):
    src, work, m, opts = fixture
    monkeypatch.setattr(agent8, "run_tools", local_tools)
    m.start(opts | dict(maxCalls=25, autoRecover=True) | changes, None)
    return m, work


@pytest.mark.parametrize("case", ["", "baseline", "format", "encoding"])
def test_repair_is_not_approval(tree, monkeypatch, case):  # noqa: F811
    m, work = setup(tree, monkeypatch)
    driver = Scenario(case)
    s = drive(m, driver)
    assert (
        s["status"] == "OWNER"
        and s["ticket"]["kind"] == "execute"
        and not s.get("result")
        and not s["decisions"]
    )
    assert s["repair84"]["stage"] == "VERIFIED" and s["repair84"]["receipt"]["status"] == "FAIL"
    assert s["repair84"]["retest"] == s["testReceipt"] and s["testReceipt"]["status"] == "PASS"
    assert s["repair84"]["afterSha"] == digest(s["draft"]) != s["repair84"]["fault"]["draftSha"]
    assert s["repair84"]["fault"]["rows"] == [dict(path="test_value.py", line=4, kind="AssertionError")]
    assert [x["order"]["method"] for x in s["orders"]] == ["apply", "correct"]
    assert s["ackId"] == s["orders"][1]["id"] != s["orders"][0]["id"]
    assert (work / "test_value.py").read_text() == SRC["test_value.py"] and (
        work / "value.py"
    ).read_text() == "value = 2\n"
    assert s["ticket"]["proposal"] == targets6.proposal(s)
    assert len(driver.ids) == 2 and s["calls"] == len(driver.calls) == len(s["receipts"])
    if case == "format":
        assert s["format84"]["kind"] == "early-close" and s["format84"]["correctedAt"] == 3
        assert driver.calls[1][1] == driver.calls[2][1] and driver.calls[1][2] != driver.calls[2][2]
    if case == "encoding":
        assert s["encoding84"]["submittedAt"] > s["encoding84"]["turn"]
        assert not (m.folder(s) / f"tools-{s['id']}-{s['encoding84']['turn']}.jsonl").exists()
    s["repair84"]["verification"]["why"] = "tamper"
    with pytest.raises(ValueError):
        targets6.proposal(s)


@pytest.mark.parametrize("case", ["stale", "double", "missing", "duplicate", "timeout"])
def test_not_arbitrary_retry(tree, monkeypatch, case):  # noqa: F811
    m, work = setup(tree, monkeypatch)
    d = Scenario(case)
    s = drive(m, d)
    assert s["status"] == "RECONCILE" and s["calls"] == (3 if case == "double" else 2)
    assert not s.get("ticket") and "main" not in s["sessions"] and not s.get("activeTools")
    assert (work / "value.py").read_text() == SRC["value.py"]


@pytest.mark.parametrize("case", ["again", "misbound", "same", "nochange", "no-proof", "edit-test"])
def test_bad_repair_never_advances(tree, monkeypatch, case):  # noqa: F811
    m, work = setup(tree, monkeypatch)
    s = drive(m, Scenario(case))
    if case == "again":
        assert s["status"] == "OWNER" and s["ticket"]["kind"] == "diagnosis"
    else:
        assert s["status"] == "RECONCILE"
    assert not s.get("result") and not s.get("finalSeal") and len(s["orders"]) <= 2
    assert (work / "test_value.py").read_text() == SRC["test_value.py"]


def test_known_budget_and_permissions(tree, monkeypatch):  # noqa: F811
    _, work, m, opts = tree
    for patching in (
        dict(authority="confirm"),
        dict(autoRecover=1),
        dict(target="", treeWrite=False, strict=True),
    ):
        with pytest.raises(ValueError):
            m.start(opts | {"autoRecover": True} | patching, None)
    m, work = setup(tree, monkeypatch, maxCalls=10)
    s = drive(m, Scenario())
    assert s["status"] == "OWNER" and s["ticket"]["kind"] == "diagnosis" and s["calls"] == 7
    assert not s.get("repair84") and not m.step()


def test_trace_does_not_forward_logs_or_exception_text():
    code = """import unittest
class Demo(unittest.TestCase):
    def test_secret(self):
        print('PRIVATE_CONTENT',flush=True)
        raise RuntimeError('PRIVATE_CONTENT')
"""
    result = workspace8.run_snapshot({"test_x.py": code}, ["test_x.py"], diagnose=True)
    assert result == ("FAIL", [dict(path="test_x.py", line=5, kind="Other")])
    assert "PRIVATE_CONTENT" not in str(result)


def test_reproduced_failure_required(tree, monkeypatch):  # noqa: F811
    m, _ = setup(tree, monkeypatch)
    with patch.object(workspace8, "test_candidate", return_value=("PASS", [])):
        s = drive(m, Scenario())
    assert s["status"] == "RECONCILE" and len(s["orders"]) == 1 and not s.get("repair84")


@pytest.mark.parametrize("external", [False, True])
def test_periodic_checkpoint_checks_live_draft(tree, monkeypatch, external):  # noqa: F811
    m, work = setup(tree, monkeypatch)
    d = Scenario()
    s = drive(m, d, steps=7)
    assert s.get("probe84") and s["workingDraft"]["value.py"] == "value = 3\n"
    m.projects[m.active]["nextCheck"] = 0
    m.save(m.projects[m.active])

    def turn(*a, **kw):
        result = d(*a, **kw)
        if external:
            (work / "value.py").write_text("value = 77\n")
        return result

    s = drive(m, turn, steps=1)
    if external:
        assert s["status"] == "RECONCILE" and s["pending"]["phase"] == "GOAL"
    else:
        assert s["status"] == "RUNNING" and len(s["checkpoints"]) == 2
        s = drive(m, d)
        assert s["repair84"]["stage"] == "VERIFIED"


def test_restart_does_not_reuse_old_ack_or_resend(tree, monkeypatch):  # noqa: F811
    m, _ = setup(tree, monkeypatch)
    d = Scenario()
    s = drive(m, d, steps=8)
    assert s["repair84"]["stage"] == "PLAN" and not s["ackId"]
    m2 = project5.Manager(m.root, m.target_path)
    assert not m2.step()
    assert m2.view()["project"]["status"] == "PAUSED"
    m2.control(m.active, "resume")
    end = drive(m2, d)
    assert end["repair84"]["stage"] == "VERIFIED" and len(end["orders"]) == 2


def test_disabled_does_not_change_bad_reply_behavior(tree, monkeypatch):  # noqa: F811
    m, _ = setup(tree, monkeypatch, autoRecover=False)
    s = drive(m, Scenario("format"))
    assert s["status"] == "RECONCILE" and s["calls"] == 2 and not s.get("format84")


def test_no_supervisor_correction_for_main_or_goal(tree, monkeypatch):  # noqa: F811
    m, _ = setup(tree, monkeypatch)
    d = Scenario()

    def bad_goal(*args, **kwargs):
        sid, raw = d(*args, **kwargs)
        return sid, "```json\n" + raw + "\n```"

    s = drive(m, bad_goal)
    assert s["status"] == "RECONCILE" and not s.get("format84") and s["calls"] == 1


def test_main_work_json_format_gets_one_correction(tree, monkeypatch):  # noqa: F811
    m, _ = setup(tree, monkeypatch)
    d = Scenario()
    state = {"bad": True}

    def malformed(*args, **kwargs):
        text = args[4]
        ctx = json.loads(text.splitlines()[1])
        if ctx["supervisionPhase"] == "WORK" and not ctx.get("formatCorrection") and state["bad"]:
            state["bad"] = False
            uid = d.ids.setdefault("main", str(uuid.uuid4()))
            tag = text.rsplit('"tag":"', 1)[1].split('"')[0]
            d.calls.append(("WORK", uid, tag, ctx))
            return uid, '{"tools":[{"tool":"read_source","path":"value.py"}]'
        return d(*args, **kwargs)

    s = drive(m, malformed)
    assert s["status"] == "OWNER" and s["ticket"]["kind"] == "execute"
    assert s["format84"]["phase"] == "WORK" and s["format84"]["kind"] == "json"
    assert s["format84"]["correctedAt"] > s["format84"]["turn"]
    assert s["calls"] == len(d.calls) == len(s["receipts"])


def test_bad_plan_resubmission_needs_new_tag_and_same_session(tree, monkeypatch):  # noqa: F811
    m, _ = setup(tree, monkeypatch)
    d = Scenario()

    def plan(*args, **kwargs):
        sid, raw = d(*args, **kwargs)
        phase, uid, _, ctx = d.calls[-1]
        if phase == "PLAN" and not ctx.get("formatCorrection"):
            return sid, raw[:-1] + ",}"
        return sid, raw

    s = drive(m, plan, steps=4)
    assert s["format84"]["kind"] == "comma" and not s["assignment"]
    assert len(s["receipts"]) == 4 and not s["pending"]
    m2 = project5.Manager(m.root, m.target_path)
    assert m2.view()["project"]["status"] == "PAUSED"
    m2.control(m.active, "resume")
    s = drive(m2, plan, steps=1)
    assert s["phase"] == "ACK" and len(s["orders"]) == 1 and s["format84"]["correctedAt"] == 5
    assert d.calls[-1][1] == d.calls[-2][1] and d.calls[-1][2] != d.calls[-2][2]


def test_no_execution_when_damaged_twice(tree, monkeypatch):  # noqa: F811
    m, w = setup(tree, monkeypatch)
    d = Scenario("encoding")

    def damaged(*a, **kw):
        d.encoding = True
        return d(*a, **kw)

    s = drive(m, damaged)
    assert s["status"] == "RECONCILE" and s["calls"] == 8
    assert (w / "value.py").read_text() == SRC["value.py"]
    assert [r["tool"] for r in s["activeTools"]] == ["read_source"]


def test_invalid_location_cannot_reach_planning(tree, monkeypatch):  # noqa: F811
    m, _ = setup(tree, monkeypatch)
    with patch.object(
        workspace8,
        "test_candidate",
        return_value=(
            "FAIL",
            [dict(kind="AssertionError", line=True, path="test_value.py", detail="PRIVATE")],
        ),
    ):
        s = drive(m, Scenario())
    assert s["status"] == "RECONCILE" and not s.get("repair84") and "PRIVATE" not in str(s)


@pytest.mark.parametrize(
    "body,outcome",
    [
        ("import unittest\n", "EMPTY"),
        (
            'import unittest\nclass T(unittest.TestCase):\n    @unittest.skip("not run")\n    def test_no(self): pass',
            "INCOMPLETE",
        ),
        ("import unittest\nclass T(unittest.TestCase):\n    def test_ok(self): pass", "PASS"),
    ],
)
def test_nonfailure_has_no_usable_diagnostic(body, outcome):
    assert workspace8.run_snapshot({"test_x.py": body}, ["test_x.py"], diagnose=True) == (outcome, [])


def test_bad_receipt_while_diagnosing_does_not_promote(tree, monkeypatch):  # noqa: F811
    m, _ = setup(tree, monkeypatch)
    driver = Scenario()
    s = drive(m, driver, steps=7)
    assert s["probe84"]
    with patch.object(workspace8, "test_candidate", side_effect=KeyboardInterrupt()):
        with pytest.raises(KeyboardInterrupt):
            m.step()
    m2 = project5.Manager(m.root, m.target_path)
    s = m2.view()["project"]
    assert (
        s["pending"]["phase"] == "DIAGNOSE"
        and s["status"] == "RECONCILE"
        and not m2.step()
        and s["calls"] == 7
    )


def test_recovery_browser(tree, monkeypatch):  # noqa: F811
    import threading
    from playwright.sync_api import sync_playwright, expect
    import launch

    _, _, m, form = tree
    monkeypatch.setattr(agent8, "run_tools", local_tools)
    monkeypatch.setattr(project5.engines5, "turn", Scenario("format"))
    srv = launch.serve(m)
    threading.Thread(target=srv.serve_forever, daemon=True).start()
    m.run()
    try:
        with sync_playwright() as pw:
            b = pw.chromium.launch()
            p = b.new_page(viewport={"width": 390, "height": 840})
            p.set_default_timeout(12000)
            errors = []
            p.on("pageerror", lambda e: errors.append(str(e)))
            p.goto("http://" + srv.host + "/#" + srv.key)
            expect(p.locator("#health")).to_have_text("本机已连接")
            expect(p.locator("[name=autoRecover]")).to_be_hidden()
            p.select_option("[name=target]", form["target"])
            auto = p.locator("[name=autoRecover]")
            expect(auto).to_be_disabled()
            p.select_option("[name=authority]", "auto")
            auto.check()
            p.select_option("[name=authority]", "confirm")
            expect(auto).not_to_be_checked()
            p.select_option("[name=authority]", "auto")
            auto.check()
            for key in ("name", "goal", "criteria", "supervisorModel", "mainModel"):
                p.fill("[name=" + key + "]", form[key])
            for key in ("treeWrite", "share", "consent"):
                p.check("[name=" + key + "]")
            p.click("#start")
            expect(p.locator("#execute")).to_be_visible(timeout=20000)
            expect(p.locator("#repairState")).to_have_text("修复已核验")
            expect(p.locator("#repairDetails")).to_contain_text("test_value.py:4")
            expect(p.locator("#repairDetails")).to_contain_text("early-close")
            assert p.evaluate("document.documentElement.scrollWidth<=innerWidth")
            assert not errors and not m.view()["project"].get("result")
            b.close()
    finally:
        m.close()
        srv.shutdown()
        srv.server_close()
