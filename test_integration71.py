"""Independent Alpha 7.1 integration tests: synthetic model, disposable Git, no network API."""

from copy import deepcopy
from hashlib import sha256
import json
import threading
import time
from unittest.mock import patch

import pytest
from playwright.sync_api import expect, sync_playwright

import engines5
import isolate71
import launch
import prepare7
from project5 import Manager
from supervise4 import digest
from targets6 import git, proposal
from test_project5 import FORM, ALL
from test_targets6 import Agent, write


ORIGINAL = {"calc.py": "def answer():\n    return 0\n", "test_calc.py": "# add test\n"}
TEST = """import unittest
from calc import answer

class Check(unittest.TestCase):
    def test_answer(self):
        self.assertEqual(answer(), 42)
"""
DRAFT = {"calc.py": "def answer():\n    return 42\n", "test_calc.py": TEST}


class Model(Agent):
    fault = None
    draft = DRAFT
    revise = False

    def __call__(self, folder, engine, model, sid, prompt, timeout, cancel):
        ctx = json.loads(prompt.splitlines()[1])
        phase = ctx["phase"]
        if "当前的根本目标是什么？" in prompt or phase not in ("WORK", "REVIEW"):
            return super().__call__(folder, engine, model, sid, prompt, timeout, cancel)
        assert sid == self.ids[folder.name]
        self.prompts.append(prompt)
        reply = dict(tag=prompt.rsplit('"tag":"', 1)[1].split('"')[0])
        if phase == "WORK":
            reply["draft"] = self.draft
        else:
            reply["checks"] = {
                k: dict(verdict="REVISE" if self.revise else "PASS", reason="检查计算", quote="def answer")
                for k in ctx["reviewKeys"]
            }
            if not self.revise:
                reply["evidence"] = {"calc.py": "def answer", "test_calc.py": "import unittest"}
        if self.fault:
            if self.fault == "timeout":
                raise TimeoutError
            if self.fault == "stale":
                reply["tag"] = "not-the-request"
            if self.fault == "ask":
                reply = dict(tag=reply["tag"], ask="需要帮助")
            text = json.dumps(reply)
            rows = [
                dict(type="thread.started", thread_id=sid),
                dict(type="turn.started"),
                dict(type="error", message="private-error"),
                dict(type="item.completed", item=dict(type="agent_message", text=text)),
                dict(type="turn.completed"),
            ]
            if self.fault == "ambiguous":
                rows.insert(3, rows[3])
            return engines5.parse("codex", b"\n".join(json.dumps(x).encode() for x in rows), sid)
        return sid, json.dumps(reply)


@pytest.fixture
def case(tmp_path, monkeypatch):
    repo = tmp_path / "repo"
    repo.mkdir(mode=0o700)
    git(repo, "init", "-q", "--template=", "-b", "codex/integration71")
    for name, data in ORIGINAL.items():
        write(repo / name, data.encode())
    git(repo, "add", "--", ".")
    git(repo, "-c", "user.name=Test", "-c", "user.email=test@example.invalid", "commit", "-qm", "initial")
    out = tmp_path / "preset"
    target = prepare7.prepare(repo, out, list(ORIGINAL), allow_isolated_tests=True)
    root = out / "state"
    root.mkdir(mode=0o700)
    agent = Model()
    monkeypatch.setattr(engines5, "turn", agent)
    monkeypatch.setattr(engines5, "installed", lambda: ALL)
    m = Manager(root, out / "target.json")
    form = FORM | dict(
        main="codex",
        criteria="返回 42，提供 unittest",
        goal="修正计算并添加测试",
        share=True,
        target=target["fingerprint"],
    )
    yield m, form, agent, repo
    m.close()


def advance(m, count):
    for _ in range(count):
        assert m.step()
    return m.view()["project"]


def test_opt_in(case):
    m, form, _, _ = case
    for extra in [
        dict(autoRework=True, authority="confirm"),
        dict(isolatedTests=1),
        dict(target="", isolatedTests=True),
        dict(autoRework="true"),
    ]:
        with pytest.raises(ValueError):
            m.start(form | extra, None)
    m.start(form, None)
    with patch("isolate71.run_tests") as runner:
        assert advance(m, 6)["ticket"]["kind"] == "execute"
        runner.assert_not_called()


def test_preflight_and_legacy_scope(case):
    m, form, agent, repo = case
    legacy = repo.parent / "legacy"
    preset = prepare7.prepare(repo, legacy, list(ORIGINAL))
    (legacy / "state").mkdir(mode=0o700)
    old = Manager(legacy / "state", legacy / "target.json")
    with patch("isolate71.probe", return_value=False) as probe:
        with pytest.raises(ValueError, match="预设未开放"):
            old.start(form | dict(isolatedTests=True, target=preset["fingerprint"]), None)
        probe.assert_not_called()
        with pytest.raises(ValueError, match="隔离自检"):
            m.start(form | dict(isolatedTests=True), None)
        probe.assert_called_once_with()
    assert not m.active and not agent.prompts and not list(m.root.glob("job-*"))


@pytest.mark.parametrize("phase", ["WORK", "REVIEW"])
def test_mixed_event_recovery_persists_and_forces_check(case, phase):
    m, form, a, repo = case
    m.start(form, None)
    advance(m, 4 if phase == "WORK" else 5)
    a.fault = "mixed"
    s = advance(m, 1)
    assert s["status"] == "RECONCILE" and not m.step() and "private-error" not in repr(s)
    assert s["pending"]["phase"] == phase
    m = Manager(m.root, m.target_path)
    count = len(a.prompts)
    record = json.loads((m.folder(s) / f"quarantine-{count:02}.json").read_bytes())
    message_sha = sha256(record["reply"].encode()).hexdigest()
    args = (s["id"], "recover", s["pending"]["tag"])
    with pytest.raises(ValueError):
        m.control(*args, "0" * 64)
    assert m.view()["project"] == s
    f = m.control(*args, message_sha)["project"]
    assert f["pending"] is f["ticket"] is None and f["status"] == "PAUSED" and not m.step()
    assert f["calls"] == len(f["receipts"]) == count == len(a.prompts)
    assert f["sessions"] == s["sessions"] and f["config"] == s["config"]
    assert f["nextCheck"] == 0 and f["deadline"] == s["deadline"]
    assert f["recoveries"][0]["diagnostic"] == s["diagnostic"]
    assert json.loads((m.folder(f) / f"turn-{count:02}.json").read_bytes()) == record
    assert not (m.folder(f) / "review.patch").exists()
    a.fault = None
    m = Manager(m.root, m.target_path)
    with pytest.raises(ValueError):
        m.control(*args, message_sha)
    m.control(s["id"], "resume")
    f = advance(m, 1)
    assert f["receipts"][-1]["phase"] == "GOAL"
    if phase == "WORK":
        assert not f["ticket"]
        f = advance(m, 1)
    assert f["ticket"]["kind"] == "execute" and not git(repo, "status", "--porcelain")


@pytest.mark.parametrize(
    "fault", ["stale", "ask", "timeout", "ambiguous", "changed", "file", "expired", "budget"]
)
def test_recovery_cannot_override_protocol_or_target(case, fault):
    m, form, a, repo = case
    m.start(form | dict(maxCalls=6 if fault == "budget" else 16), None)
    advance(m, 5)
    a.fault = fault
    s = advance(m, 1)
    assert s["status"] == "RECONCILE" and not m.step()
    if fault == "changed":
        write(repo / "calc.py", b"changed")
    if fault == "file":
        write(m.folder(s) / "quarantine-06.json", b"{}")
    if fault in ("timeout", "ambiguous"):
        assert not s.get("quarantineSha")
    with patch("project5.time.time", return_value=s["deadline"] if fault == "expired" else time.time()):
        with pytest.raises(ValueError):
            m.control(
                s["id"], "recover", s["pending"]["tag"], s.get("diagnostic", {}).get("completedMessageSha")
            )
    assert len(a.prompts) == 6 and s == m.view()["project"] and not (m.folder(s) / "turn-06.json").exists()


@pytest.mark.parametrize("again", [False, True])
def test_automatic_rework_once(case, again):
    m, form, a, _ = case
    m.start(form | dict(autoRework=True), None)
    s = advance(m, 5)
    a.fail = "drift"
    with patch("project5.time.time", return_value=s["nextCheck"] + 1):
        f = advance(m, 1)
        assert f["rework"]["action"] == "核对候选" and f["phase"] == "PLAN"
        assert not any(f[k] for k in ["assignment", "ticket", "preview", "evidence", "review"])
        a.draft = DRAFT | {"calc.py": DRAFT["calc.py"] + "# revised\n"}
        if again:
            m = Manager(m.root, m.target_path)
            assert not m.step() and m.view()["project"]["status"] == "PAUSED"
            m.control(f["id"], "resume")
        g = advance(m, 3)
        assert json.loads(a.prompts[-3].splitlines()[1])["correction"] == "核对候选"
        assert g["assignment"]["id"] != s["assignment"]["id"] and g["nextCheck"] == 0
        a.fail = "drift" if again else None
        h = advance(m, 1)
        assert h["receipts"][-1]["phase"] == "GOAL"
        if again:
            assert h["ticket"]["kind"] == "drift" and not m.step()
        else:
            assert advance(m, 1)["ticket"]["kind"] == "execute"
        assert (
            h["config"] == s["config"] and h["deadline"] == s["deadline"] and h["sessions"] == s["sessions"]
        )


@pytest.mark.parametrize("result", ["FAIL", "EMPTY", "UNAVAILABLE", "TIMEOUT"])
def test_no_failed_suite_can_be_exported(case, result):
    m, form, a, _ = case
    with patch("isolate71.probe", return_value=True):
        m.start(form | dict(isolatedTests=True), None)
    with patch("isolate71.run_tests", return_value={"status": result}) as run:
        s = advance(m, 6)
        run.assert_called_once_with(DRAFT)
        if s["status"] == "RUNNING":
            s = advance(m, 1)  # even an incorrect supervisory PASS cannot unlock
            assert json.loads(a.prompts[-1].splitlines()[1])["isolatedTests"]["status"] == result
        assert s["ticket"]["kind"] == "question" and not m.step()
        assert not (m.folder(s) / "review.patch").exists()


def test_revise_retests_new_snapshot(case):
    m, form, a, _ = case
    with patch("isolate71.probe", return_value=True):
        m.start(form | dict(isolatedTests=True), None)
    a.draft = DRAFT | {"calc.py": "def answer():\n    return 41\n"}
    a.revise = True
    with patch("isolate71.run_tests", side_effect=[{"status": "FAIL"}, {"status": "PASS"}]) as run:
        f = advance(m, 7)
        assert f["phase"] == "PLAN" and not f["ticket"]
        a.draft, a.revise = DRAFT, False
        s = advance(m, 5)
    assert run.call_count == 2 and s["calls"] == 10
    assert [t["status"] for t in s["testHistory"]] == ["FAIL", "PASS"]
    assert s["testReceipt"]["draftSha"] == digest(DRAFT)
    assert s["ticket"]["proposal"] == proposal(s)
    bad = deepcopy(s)
    bad["testReceipt"]["draftSha"] = digest(f["draft"])
    with pytest.raises(ValueError):
        proposal(bad)


def test_isolated_real_runtime():
    if isolate71.run_tests(DRAFT)["status"] == "UNAVAILABLE":
        pytest.skip("requires compatible Linux namespace support and system Python 3.10")
    assert isolate71.probe() is True
    policy = """import os, unittest, resource, socket
class Check(unittest.TestCase):
    def test_isolated(self):
        self.assertEqual(os.getcwd(), '/work')
        self.assertFalse(os.path.exists('/home'))
        self.assertNotIn('OSAS_TEST_MARK', os.environ)
        self.assertEqual(set(os.listdir('/work')), {'calc.py','test_calc.py'})
        self.assertLessEqual(resource.getrlimit(resource.RLIMIT_AS)[1], 268435456)
        self.assertLessEqual(resource.getrlimit(resource.RLIMIT_CPU)[1], 5)
        self.assertFalse(set(socket.if_nameindex()) - {(1,'lo')})
        with self.assertRaises(OSError):
            open('/work/new','x')
"""
    with patch.dict("os.environ", {"OSAS_TEST_MARK": "not-inherited"}):
        assert isolate71.run_tests(DRAFT | {"test_calc.py": policy}) == {"status": "PASS"}
    for src, expected in [
        (TEST, "PASS"),
        (TEST.replace("42", "3"), "FAIL"),
        ("# empty", "EMPTY"),
        (TEST.replace("self.assertEqual", 'self.skipTest("no") #'), "FAIL"),
    ]:
        assert isolate71.run_tests(DRAFT | {"test_calc.py": src}) == {"status": expected}


def test_browser_recover_and_recheck(case):
    m, form, a, repo = case
    a.fault = "mixed"
    srv = launch.serve(m)
    threading.Thread(target=srv.serve_forever, daemon=True).start()
    m.run()
    try:
        with sync_playwright() as pw, patch("isolate71.run_tests", return_value={"status": "PASS"}):
            b = pw.chromium.launch()
            p = b.new_page(viewport=dict(width=1300, height=950))
            p.set_default_timeout(12000)
            p.goto("http://" + srv.host + "/#" + srv.key)
            expect(p.locator("#health")).to_have_text("本机已连接")
            p.select_option("[name=target]", form["target"])
            p.fill("[name=name]", "隔离重验示例")
            p.fill("[name=goal]", form["goal"])
            p.fill("[name=criteria]", form["criteria"])
            expect(p.locator("[name=autoRework]")).to_be_disabled()
            p.select_option("[name=authority]", "auto")
            p.uncheck("[name=strict]")  # Legacy protocol remains selectable outside Worktree.
            for key in ["share", "autoRework", "isolatedTests", "consent"]:
                p.check(f"[name={key}]")
            p.click("#start")
            expect(p.locator("#recover")).to_be_visible()
            s = m.view()["project"]
            assert s["config"]["autoRework"] and s["config"]["isolatedTests"]
            record = json.loads((m.folder(s) / "quarantine-05.json").read_text())
            p.fill("#messageSha", sha256(record["reply"].encode()).hexdigest())
            p.once("dialog", lambda dialog: dialog.accept())
            p.click("#recover")
            expect(p.locator("#badge")).to_have_text("已暂停")
            a.fault = None
            p.click("#resume")
            expect(p.locator("#execute")).to_be_visible()
            expect(p.locator("#testBanner")).to_contain_text("PASS")
            p.set_viewport_size(dict(width=375, height=812))
            assert p.evaluate("document.documentElement.scrollWidth") == 375
            b.close()
        assert not git(repo, "status", "--porcelain")
    finally:
        srv.shutdown()
        srv.server_close()
