"""No real engines. Exercise persistence and policy with real local test receipts."""

import json
import time
from unittest.mock import patch

import pytest

import continuity85
import project5
import recovery84
import targets6
from supervise4 import digest
from test_continuity85 import Driver, start
from test_project5 import ALL, FORM
from test_supervision81 import drive
from test_workspace8 import tree  # noqa: F401


class Steps(Driver):
    def __init__(self, kind=""):
        super().__init__()
        self.kind = kind
        self.returned = False
        self.blocked = False

    def __call__(self, *args, **kwargs):
        uid, raw = super().__call__(*args, **kwargs)
        obj = json.loads(raw)
        ctx = self.calls[-1]
        phase = ctx["supervisionPhase"]
        if self.kind.startswith("lookup"):
            if phase == "WORK" and not self.blocked:
                self.blocked = True
                obj = {"tag": obj["tag"], "ask": "需要确认 readme.md 的项目约定"}
            elif phase == "PLAN" and self.blocked and not ctx.get("additionalSources"):
                assert "readme.md" in ctx["inspectable"]
                obj = {"tag": obj["tag"], "inspect": ["readme.md" if self.kind == "lookup" else "../private"]}
        if phase == "WORK" and obj.get("tools") and obj["tools"][0]["tool"] == "replace_source":
            op = obj["tools"][0]
            if ctx.get("deliveryGap"):
                op.update(old="documented", new="corrected")
            elif ctx["nextAC"] == "AC03":
                op.update(old="documented", new="documented + checked")
        if phase == "GOAL" and ctx["mandate"]["final"] and self.kind.startswith("gap") and not self.returned:
            obj.update(verdict="DRIFT", action="补正文档中的技术说明")
            if self.kind != "gap-missing":
                obj["gap"] = dict(
                    ac="AC02", path="value.py", quote="documented" if self.kind == "gap" else "wrong"
                )
            self.returned = True
        return uid, json.dumps(obj)


def test_two_durable_restarts(tree, monkeypatch):  # noqa: F811
    m = start(tree, monkeypatch, criteria="value\ncomment\ncheck", minutes=720, maxCalls=240)
    d = Steps()
    for i in range(2):
        s = drive(m, d, steps=10 if i == 0 else 7)
        assert s["phase"] == "PLAN" and len(s["run85"]["handoffs"]) == i + 1
        assert continuity85.can_resume(s, time.time())
        assert s["continuity"]["runway"]["affordable"] == 2 - i
        m = project5.Manager(m.root, m.target_path)
        resumed = m.view()["project"]
        assert resumed["continuity"]["resumeCount"] == i + 1
        assert resumed["deadline"] == s["deadline"] and resumed["calls"] == s["calls"]
        assert not continuity85.can_resume(resumed, time.time())
        drive(m, d, steps=1)
        assert d.calls[-1]["supervisionPhase"] == "GOAL"
    s = drive(m, d)
    assert s["status"] == "OWNER" and s["ticket"]["kind"] == "execute"
    assert [r["order"]["ac"] for r in s["orders"]] == ["AC01", "AC02", "AC03"]
    assert [v["order"] for v in s["run85"]["resumeHistory"]] == [a["id"] for a in s["orders"][:2]]
    assert len({r["tag"] for r in s["receipts"]}) == s["calls"] == 24
    assert len(s["checkpoints"]) == 4 and not s["decisions"] and not s.get("result")
    s["run85"]["resumeHistory"][0]["sha"] = "wrong"
    with pytest.raises(ValueError):
        targets6.proposal(s)


@pytest.mark.parametrize(
    "bad",
    [
        dict(continuous=False),
        dict(treeWrite=False),
        dict(authority="confirm"),
        dict(minutes=1441),
        dict(maxCalls=4801),
        dict(maxCalls=True),
    ],
)
def test_extended_limits_require_opt_in(bad):
    form = FORM | dict(continuous=True, treeWrite=True, authority="auto", minutes=1440, maxCalls=4800)
    with pytest.raises(ValueError):
        project5.validate(form | bad, ALL)


@pytest.mark.parametrize("kind", ["lookup", "lookup-unsafe"])
def test_technical_question_in_scope(tree, monkeypatch, kind):  # noqa: F811
    d = Steps(kind)
    s = drive(start(tree, monkeypatch, criteria="value"), d)
    if kind != "lookup":
        assert s["status"] == "RECONCILE" and not s["run85"].get("research")
        return
    assert s["ticket"]["kind"] == "execute" and not s["decisions"]
    assert s["run85"]["research"][0]["sources"] == {"readme.md": digest("example\n")}
    assert any(ctx.get("additionalSources") == {"readme.md": "example\n"} for ctx in d.calls)
    assert "readme.md" not in s["config"]["target"]["files"]
    assert len(s["orders"]) == 2 and len(s["workLog"]) == 1


@pytest.mark.parametrize(
    "kind,allow", [("gap", True), ("gap", False), ("gap-invalid", True), ("gap-missing", True)]
)
def test_final_check_reopens_only_the_proven_gap(tree, monkeypatch, kind, allow):  # noqa: F811
    d = Steps(kind)
    m = start(tree, monkeypatch, autoRework=allow, criteria="value\ncomment\ncheck", maxCalls=60)
    s = drive(m, d, steps=60)
    acs = [r["order"]["ac"] for r in s["orders"]]
    assert s["status"] == "OWNER" and not s.get("result")
    if allow and kind == "gap":
        assert acs == ["AC01", "AC02", "AC03", "AC02"] and s["ticket"]["kind"] == "execute"
        assert "corrected" in s["draft"]["value.py"]
        assert [c for c in d.calls if c["supervisionPhase"] == "REVIEW"][-1]["reviewKeys"] == [
            "AC01",
            "AC02",
            "AC03",
        ]
        assert s["run85"]["deliveryGap"] == s["rework"]["gap"]
        assert s["checkpoints"][-1]["verdict"] == "ALIGNED" and s["testReceipt"]["draftSha"] == digest(
            s["draft"]
        )
    else:
        assert acs == ["AC01", "AC02", "AC03"] and s["ticket"]["kind"] == "drift"
        assert "rework" not in s


def test_wait_excludes_pause_and_does_not_count_as_work(tree, monkeypatch):  # noqa: F811
    now = time.time()
    with patch("project5.time.time", return_value=now) as clock:
        d = Driver()
        m = start(tree, monkeypatch, minutes=720, maxCalls=120, interval=60, paced=True)
        s = drive(m, d)
        assert s["waitingForCheck"]
        clock.return_value += 100
        m.control(m.active, "pause")
        clock.return_value += 1000
        m.control(m.active, "resume")
        clock.return_value += 2500
        s = drive(m, d)
        assert s["ticket"]["kind"] == "execute"
        a = s["continuity"]["activity"]
        assert a["wallSeconds"] == 3600 and a["waitSeconds"] == 2600 and a["otherSeconds"] == 1000
        assert a["checkedOrders"] == 2 and a["independentPasses"] == 2
        assert a["requestSeconds"] == a["testSeconds"] == 0
        clock.return_value += 999
        assert m.view()["project"]["continuity"]["activity"] == a


def test_verified_repair_does_not_block_a_different_item(tree, monkeypatch):  # noqa: F811
    from test_recovery84 import Scenario

    s = drive(start(tree, monkeypatch, autoRecover=True, criteria="value"), Scenario())
    assert s["repair84"]["stage"] == "VERIFIED"
    assert len(s["run85"]["diagnostics"]) == 1
    # Test the next failing batch on a private state copy, not a running job.
    s.update(ticket=None, workingDraft=s["draft"].copy(), status="RUNNING")
    row = {"tool": "run_tests", "status": "FAIL", "draftSha": digest(s["workingDraft"])}
    s["activeTools"] = [row]
    assert recovery84.after_batch(s, [row]) and not s.get("probe84")
    s["assignment"] = {"order": {"ac": "AC02"}, "id": "fresh"}
    assert recovery84.after_batch(s, [row]) == "" and s["probe84"]["order"] == "fresh"
    assert s["run85"]["resolved"][0]["ac"] == "AC01" and "repair84" not in s


class TwoFaults(Steps):
    """Trigger real, isolated failing assertions in two successive work items."""

    def __call__(self, *args, **kwargs):
        from job6 import sha

        uid, raw = super().__call__(*args, **kwargs)
        ctx = self.calls[-1]
        obj = json.loads(raw)
        tag = obj["tag"]
        phase = ctx["supervisionPhase"]
        failure = ctx.get("failure")
        if phase == "PLAN" and failure:
            row = failure["rows"][0]
            obj["order"]["method"] = "fix"
            obj["diagnosis"] = dict(
                fault=failure["id"],
                path=row["path"],
                line=row["line"],
                cause="incorrect value",
                change="restore two",
                verify="assertion equality",
            )
        elif phase == "WORK":
            results = ctx.get("toolResults", [])
            if results and results[-1]["tool"] == "read_source":
                op = obj["tools"][0]
                op.update(old="value = 1" if ctx["nextAC"] == "AC01" else "value = 2", new="value = 3")
            if failure and ctx["inProgress"][-1].get("status") == "FAIL":
                text = "value = 2" if failure["ac"] == "AC01" else "value = 2  # verified"
                op = dict(
                    tool="replace_source",
                    path="value.py",
                    before=sha(b"value = 3\n"),
                    old="value = 3",
                    new=text,
                )
                obj = dict(tag=tag, tools=[op, dict(tool="run_tests")])
        elif phase == "REVIEW" and failure:
            obj["verification"] = dict(fault=failure["id"], why="bad value replaced and assertion passed")
        return uid, json.dumps(obj)


def test_two_faults_cannot_weaken_the_tests(tree, monkeypatch):  # noqa: F811
    m = start(tree, monkeypatch, autoRecover=True, maxCalls=55)
    s = drive(m, TwoFaults(), steps=55)
    assert s["status"] == "OWNER" and s["ticket"]["kind"] == "execute", s["notice"]
    assert len(s["run85"]["diagnostics"]) == 2
    assert [r["ac"] for r in s["run85"]["resolved"]] == ["AC01"]
    assert s["repair84"]["fault"]["ac"] == "AC02" and s["repair84"]["stage"] == "VERIFIED"
    assert s["draft"]["test_value.py"] == s["config"]["original"]["test_value.py"]
    assert [r["order"]["method"] for r in s["orders"]] == ["apply", "fix", "apply", "fix"]
    assert not s["decisions"] and not s.get("result")
    s["run85"]["resolved"][0]["verification"]["why"] = "tamper"
    with pytest.raises(ValueError):
        targets6.proposal(s)


@pytest.mark.parametrize("tamper", ["session", "test", "order"])
def test_resume_audits_earlier_evidence(tree, monkeypatch, tamper):  # noqa: F811
    m = start(tree, monkeypatch, criteria="value\ncomment\ncheck")
    drive(m, Steps(), steps=17)
    s = m.projects[m.active]
    assert len(s["run85"]["handoffs"]) == 2 and continuity85.can_resume(s, time.time())
    if tamper == "session":
        s["receipts"][0]["session"] = "other"
    if tamper == "test":
        s["testHistory"][0]["status"] = "FAIL"
    if tamper == "order":
        s["run85"]["handoffs"][0]["order"] = s["run85"]["handoffs"][1]["order"]
    m.save(s)
    other = project5.Manager(m.root, m.target_path)
    frozen = other.view()["project"]
    assert frozen["status"] == "RECONCILE" and frozen["continuity"]["resumeCount"] == 0
    assert not other.step() and frozen["calls"] == s["calls"]


def test_export_revalidates_handoff_and_all_receipts(tree, monkeypatch):  # noqa: F811
    from copy import deepcopy

    s = drive(start(tree, monkeypatch), Driver())
    assert s["ticket"]["kind"] == "execute"
    for key in ("receipts", "testHistory"):
        changed = deepcopy(s)
        changed[key].pop(0)
        with pytest.raises(ValueError):
            targets6.proposal(changed)
