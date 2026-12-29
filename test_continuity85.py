"""Local state-machine integration; synthetic roles, real tool and test receipts."""

import json
import threading
import time
import uuid
from unittest.mock import Mock, patch

import pytest
from playwright.sync_api import sync_playwright, expect

import agent8
import continuity85
import engines5
import launch
import project5
from test_continuity82 import create, request, selection
from test_journey83 import timeline, reply
from test_project5 import FORM
from test_recovery84 import Scenario, local_tools
from test_supervision81 import drive, reply81
from test_workspace8 import tree  # noqa: F401


class Driver:
    def __init__(self, mode=""):
        self.mode = mode
        self.calls = []
        self.sessions = {}
        self.reviews = 0

    def __call__(self, folder, engine, model, sid, text, timeout, cancel, **opts):
        ctx = json.loads(text.splitlines()[1])
        phase = ctx["supervisionPhase"]
        role = "supervisor" if folder.name == "supervisor" else "main"
        assert role == ("main" if phase in ("READY", "ACK", "WORK") else "supervisor")
        assert sid == self.sessions.get(role)
        self.calls.append(ctx)
        obj = reply81(ctx)
        if phase == "SURVEY" and "briefRequired" in ctx:
            reply(ctx, obj)
        if phase == "PLAN" and ctx["failedMethods"]:
            obj["order"]["method"] = "alt" + str(len(ctx["failedMethods"]))
        if phase == "WORK":
            results = ctx.get("toolResults", [])
            if self.mode == "idle":
                obj = dict(tools=[dict(tool="list_sources")])
            elif not results:
                obj = dict(tools=[dict(tool="read_source", path="value.py")])
            elif results[-1]["tool"] == "read_source" or self.mode == "cycle":
                old, new = ("1", "2") if ctx["nextAC"] == "AC01" else ("2", "2  # documented")
                if self.mode == "cycle" and len(ctx["inProgress"]) > 1:
                    old, new = "2", "1"
                if self.mode == "revise" and self.reviews:
                    old, new = "2", "2 # retry " + str(self.reviews)
                op = dict(
                    tool="replace_source",
                    path="value.py",
                    old=old,
                    new=new,
                    before=results[0]["result"]["sha"],
                )
                obj = dict(tools=[op] if self.mode == "cycle" else [op, dict(tool="run_tests")])
            else:
                obj = dict(worked=True)
        if phase == "REVIEW":
            self.reviews += 1
            assert ctx["isolatedTests"]["status"] == "PASS"
            verdict = "REVISE" if self.mode == "revise" else "PASS"
            obj = dict(
                checks={
                    k: dict(verdict=verdict, reason="verified against files", quote="value = 2")
                    for k in ctx["reviewKeys"]
                }
            )
            if verdict == "PASS":
                obj["evidence"] = {"value.py": "value = 2"}
        if obj.get("worked") is True:
            obj["disclosure"] = dict(facts=[], unknowns=[])
        if phase == "REVIEW":
            obj["dispositions"] = {}
        tag = text.rsplit('"tag":"', 1)[1].split('"')[0]
        return self.sessions.setdefault(role, str(uuid.uuid4())), json.dumps(dict(tag=tag, **obj))


def start(fixture, monkeypatch, **flags):
    _, _, m, form = fixture
    monkeypatch.setattr(agent8, "run_tools", local_tools)
    m.start(form | dict(maxCalls=36, continuous=True, criteria="return 2\nadd comment") | flags, None)
    return m


def test_authorization(tree):  # noqa: F811
    _, _, m, opts = tree
    for form in [
        FORM | dict(continuous=True),
        opts | dict(continuous=1),
        opts | dict(continuous=True, authority="confirm"),
    ]:
        with pytest.raises(ValueError):
            m.start(form, None)
    assert m.active is None
    s = m.start(opts, None)["project"]
    assert "run85" not in s and "continuity" not in s


def test_full_handoff(tree, monkeypatch):  # noqa: F811
    d = Driver()
    m = start(tree, monkeypatch)
    s = drive(m, d)
    assert s["status"] == "OWNER" and s["ticket"]["kind"] == "execute"
    assert s["calls"] == len(s["receipts"]) == 16 and not m.step()
    assert not s["decisions"] and not s.get("result")
    assert [h["nextAC"] for h in s["run85"]["handoffs"]] == ["AC02", None]
    assert [r["draftSha"] for r in s["testHistory"]] == [h["sha"] for h in s["run85"]["handoffs"]]
    assert len(set(h["sha"] for h in s["run85"]["handoffs"])) == 2
    reviews = [c for c in d.calls if c["supervisionPhase"] == "REVIEW"]
    assert reviews[1]["reviewKeys"] == ["AC01", "AC02"] and not reviews[1]["review"]
    assert reviews[1]["continuity"]["roadmap"]["rows"][1]["state"] == "BLOCKED"
    assert [c["nextAC"] for c in d.calls if c["supervisionPhase"] == "PLAN"] == ["AC01", "AC02"]
    assert not continuity85.can_resume(s, time.time())
    assert project5.Manager(m.root, m.target_path).view()["project"]["status"] == "OWNER"


def test_two_hour_clock_and_restart(tree, monkeypatch):  # noqa: F811
    d = Driver()
    now = time.time()
    with patch("project5.time.time", return_value=now) as clock:
        m = start(tree, monkeypatch, minutes=180, interval=60, paced=True)
        before = drive(m, d)
        assert before["continuity"]["state"] == "PACED" and before["calls"] == 9
        clock.return_value += 3599
        other = project5.Manager(m.root, m.target_path)
        assert not other.step() and other.view()["project"]["continuity"]["state"] == "PACED"
        clock.return_value += 1
        s = drive(other, d, steps=1)
        assert s["run85"]["resumedAt"] == now + 3599 and d.calls[-1]["supervisionPhase"] == "GOAL"
        clock.return_value += 3600
        s = drive(other, d)
        assert s["ticket"]["kind"] == "execute" and s["sessions"] == before["sessions"]
        assert [r["order"]["ac"] for r in s["orders"]] == ["AC01", "AC02"]
        assert len(s["checkpoints"]) == 4 and s["deadline"] == now + 10800


@pytest.mark.parametrize("case", ["twice", "user", "partial", "inflight", "changed", "budget"])
def test_restart_limits(tree, monkeypatch, case):  # noqa: F811
    m = start(tree, monkeypatch, maxCalls=16 if case == "budget" else 36)
    d = Driver()
    s = drive(m, d, steps=7 if case == "partial" else 10)
    if case == "user":
        m.control(m.active, "pause")
    if case == "inflight":
        with (
            patch.object(engines5, "turn", side_effect=KeyboardInterrupt()),
            pytest.raises(KeyboardInterrupt),
        ):
            m.step()
    other = project5.Manager(m.root, m.target_path)
    if case == "twice":
        assert other.view()["project"]["run85"]["resumedAt"]
        other = project5.Manager(m.root, m.target_path)
    if case == "changed":
        (tree[1] / "value.py").write_text("outside change")
        with patch.object(engines5, "turn", side_effect=AssertionError):
            assert other.step()
    after = other.view()["project"]
    assert after["status"] == ("RECONCILE" if case in ("inflight", "changed") else "PAUSED")
    assert after["calls"] == s["calls"] + int(case == "inflight") and not other.step()


@pytest.mark.parametrize("mode,reason", [("cycle", "旧快照"), ("idle", "仍然空转"), ("revise", "三次退回")])
def test_bounded_failure(tree, monkeypatch, mode, reason):  # noqa: F811
    m = start(tree, monkeypatch)
    s = drive(m, Driver(mode))
    assert s["ticket"]["kind"] == "diagnosis" and reason in s["ticket"]["question"]
    assert not m.step() and not s["run85"]["handoffs"]
    if mode == "idle":
        assert s["run85"]["lastProgress"] is None and s["run85"]["stalls"] == {"AC01": 1}
        assert len(s["orders"]) == 2 and s["orders"][1]["order"]["method"] == "alt1"
    if mode == "cycle":
        assert s["workingDraft"] == s["config"]["original"]
    if mode == "revise":
        assert s["run85"]["revisions"] == {"AC01": 3}


def test_periodic_checks_cannot_exhaust_final_review(tree, monkeypatch):  # noqa: F811
    m = start(tree, monkeypatch, maxCalls=16)
    d = Driver()
    s = drive(m, d, steps=10)
    with patch("project5.time.time", return_value=s["nextCheck"]):
        after = drive(m, d)
    assert after["calls"] == 9 and after["ticket"]["kind"] == "budget" and len(after["orders"]) == 1


def test_diagnostic_compatibility(tree, monkeypatch):  # noqa: F811
    m = start(tree, monkeypatch, autoRecover=True, criteria="return 2")
    s = drive(m, Scenario())
    assert s["repair84"]["stage"] == "VERIFIED" and s["ticket"]["kind"] == "execute"
    assert s["run85"]["handoffs"][0]["sha"] == s["testReceipt"]["draftSha"]


def test_stuck_call_late_answer_never_continues(tree, monkeypatch):  # noqa: F811
    m = start(tree, monkeypatch, desktop=True, requestMinutes=4)
    d = Driver()
    m.worker = Mock()
    m.worker.is_alive.return_value = True
    m.heartbeat = time.time() - 20
    m.wake.clear()
    m.watch_once()
    assert m.wake.is_set()
    m.wake.clear()
    m.watch_once()
    assert not m.wake.is_set()

    def delayed(*a, **kw):
        now = m.projects[m.active]["pending"]["at"]
        with patch("project5.time.time", return_value=now + 240):
            m.watch_once()
        return d(*a, **kw)

    with patch("project5.notify", return_value="test") as notice:
        s = drive(m, delayed)
        notice.assert_called_once()
    assert (
        s["status"] == "RECONCILE"
        and s["pending"]["phase"] == "GOAL"
        and not s["receipts"]
        and s["calls"] == 1
    )
    assert not m.step() and not s["sessions"]


def test_interrupted_dispatcher(tree, monkeypatch):  # noqa: F811
    m = start(tree, monkeypatch)
    d = Driver()
    drive(m, d, steps=10)
    m.worker = Mock()
    m.worker.is_alive.return_value = False
    with patch.object(m, "start_worker") as wake:
        m.watch_once()
        wake.assert_called_once()
        assert m.projects[m.active]["nextCheck"] == 0
        m.watch_once()
        assert m.projects[m.active]["status"] == "RECONCILE"
    assert not m.step()


def test_history_is_context_only(tree, monkeypatch):  # noqa: F811
    m = tree[2]
    target = tree[3]["target"]
    pid = create(m, target)
    m = start(
        tree,
        monkeypatch,
        journey=dict(stamp=timeline(m, pid, target)["stamp"], share=True, parent=""),
        memory=selection(request(m, pid, target=target)),
    )
    s = drive(m, Driver(), steps=10)
    assert s["progress83"]["route85"]["nextAC"] == "AC02"
    row = timeline(m, pid, target)["runs"][0]
    assert not row["resumable"] and set(row["route85"]) == {"nextAC", "states", "lastProgress", "handoffs"}
    assert row["route85"]["states"] == {"AC01": "PASS", "AC02": "READY"} and not row.get("sessions")


def test_console(tree, monkeypatch):  # noqa: F811
    _, _, m, form = tree
    monkeypatch.setattr(agent8, "run_tools", local_tools)
    monkeypatch.setattr(engines5, "turn", Driver())
    srv = launch.serve(m)
    threading.Thread(target=srv.serve_forever, daemon=True).start()
    m.run()
    try:
        with sync_playwright() as pw:
            b = pw.chromium.launch()
            p = b.new_page(viewport={"width": 390, "height": 860})
            errors = []
            p.on("pageerror", lambda e: errors.append(str(e)))
            p.goto("http://" + srv.host + "/#" + srv.key)
            expect(p.locator("#health")).to_have_text("本机已连接")
            opt = p.locator("[name=continuous]")
            expect(opt).to_be_hidden()
            p.select_option("[name=target]", form["target"])
            expect(opt).to_be_disabled()
            p.select_option("[name=authority]", "auto")
            opt.check()
            p.select_option("[name=authority]", "confirm")
            expect(opt).not_to_be_checked()
            p.select_option("[name=authority]", "auto")
            opt.check()
            for k in ["name", "goal", "mainModel", "supervisorModel"]:
                p.fill("[name=" + k + "]", form[k])
            p.fill("[name=criteria]", "return 2\nadd comment")
            for k in ["treeWrite", "share", "consent"]:
                p.check("[name=" + k + "]")
            p.click("#start")
            expect(p.locator("#execute")).to_be_visible(timeout=26000)
            expect(p.locator("#runHealth")).to_have_text("等你决定")
            expect(p.locator("#runRoute")).to_contain_text("AC02 · 已复核")
            expect(p.locator("#runLog")).to_contain_text("AC01 → AC02")
            expect(p.locator("#path81")).to_contain_text("隔离套件 PASS")
            assert not errors and p.evaluate("document.documentElement.scrollWidth<=innerWidth")
            b.close()
    finally:
        m.close()
        srv.shutdown()
        srv.server_close()


def test_dispatch_exception_recovered_once_at_proven_boundary(tree, monkeypatch):  # noqa: F811
    m = start(tree, monkeypatch)
    driver = Driver()
    step = m.step
    lost = []

    def interrupt_once():
        s = m.projects[m.active]
        if not lost and s["phase"] == "PLAN" and s["run85"]["handoffs"]:
            lost.append(s["calls"])
            raise RuntimeError("offline test disruption")
        return step()

    monkeypatch.setattr(engines5, "turn", driver)
    monkeypatch.setattr(m, "step", interrupt_once)
    m.run()
    with pytest.raises(ValueError):
        m.run()
    until = time.monotonic() + 25
    while time.monotonic() < until and m.view()["project"]["status"] == "RUNNING":
        time.sleep(0.1)
    s = m.view()["project"]
    assert lost == [9] and s["ticket"]["kind"] == "execute" and s["run85"]["resumedAt"]
    assert s["calls"] == 17 and not s["decisions"] and len(s["orders"]) == 2
    assert len({r["tag"] for r in s["receipts"]}) == 17 and len(s["checkpoints"]) == 3
    assert s["receipts"][9]["phase"] == "GOAL" and not s.get("result")
    s["run85"]["handoffs"][0]["ac"] = "altered"
    with pytest.raises(ValueError):
        project5.targets6.proposal(s)


def test_downstream_pass_is_invalid_after_regression(tree, monkeypatch):  # noqa: F811
    m = start(tree, monkeypatch)
    driver = Driver()

    def regress(*args, **kwargs):
        sid, raw = driver(*args, **kwargs)
        obj = json.loads(raw)
        if "AC02" in obj.get("checks", {}):
            obj["checks"]["AC01"]["verdict"] = "REVISE"
            obj.pop("evidence")
        return sid, json.dumps(obj)

    s = drive(m, regress, steps=17)
    assert s["review"]["AC02"]["verdict"] == "PASS"
    assert project5.sup.remaining(s) == ["AC01", "AC02"] and project5.outstanding(s) == "AC01"
    assert s["continuity"]["roadmap"]["rows"][1]["state"] == "BLOCKED"
    assert not s["ticket"] and not continuity85.can_resume(s, time.time())


def test_unresponsive_scheduler_no_parallel_retry(tree, monkeypatch):  # noqa: F811
    m = start(tree, monkeypatch)
    m.worker = Mock()
    m.worker.is_alive.return_value = True
    m.heartbeat = time.time() - 61
    with patch.object(m, "start_worker") as spawn:
        m.watch_once()
        m.watch_once()
        spawn.assert_not_called()
    s = m.view()["project"]
    assert not s["calls"] and s["status"] == "RECONCILE" and not m.step()


def test_paced_budget_projection(tree, monkeypatch):  # noqa: F811
    m = start(tree, monkeypatch, paced=True, maxCalls=17)
    s = drive(m, Driver())
    assert s["continuity"]["runway"] == {"items": 1, "required": 8, "affordable": 1}
    assert s["waitingForCheck"] and not m.step()
    assert s["run85"]["lastProgress"] == s["receipts"][-1]["end"]
    m.worker = Mock()
    m.worker.is_alive.return_value = False
    with patch.object(m, "start_worker") as spawn:
        m.watch_once()
        spawn.assert_not_called()
    assert m.view()["project"]["rev"] == s["rev"]
