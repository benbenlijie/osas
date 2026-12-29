"""Cold-start from the browser; static probes and deterministic role adapters, no provider calls."""

import json
from pathlib import Path
import threading
import uuid
from unittest.mock import patch

import pytest
from playwright.sync_api import sync_playwright, expect

import agent8
import engines5
import launch
import project5
import repository86
import targets6
import workspace8
from test_project5 import FORM, ALL
from test_supervision81 import drive, reply81
from test_recovery84 import local_tools


@pytest.fixture
def fresh(tmp_path, monkeypatch):
    import os

    monkeypatch.setenv(
        "PLAYWRIGHT_BROWSERS_PATH",
        os.environ.get("PLAYWRIGHT_BROWSERS_PATH", str(Path.home() / ".cache/ms-playwright")),
    )
    monkeypatch.setenv("HOME", str(tmp_path))
    monkeypatch.setattr(engines5, "installed", lambda: ALL)
    monkeypatch.setattr(engines5, "turn", lambda *a, **kw: pytest.fail("no real models"))
    monkeypatch.setattr(agent8, "run_tools", local_tools)
    root = tmp_path / "state"
    root.mkdir(mode=0o700)
    repo = tmp_path / "repo"
    repo.mkdir(mode=0o700)
    for n, v in {
        "demo/value.py": "value = 1\n",
        "demo/__init__.py": "",
        "tests/test_value.py": "import unittest\nfrom demo.value import value\nclass T(unittest.TestCase):\n    def test_value(self): self.assertEqual(value, 2)\n",
        "README.md": "example\n",
        "other.py": "value = 0\n",
        ".gitignore": "*.log\n",
    }.items():
        f = repo / n
        f.parent.mkdir(exist_ok=True)
        f.write_text(v)
        f.chmod(0o600)
    git = targets6.git
    git(repo, "init", "-q", "--template=", "-b", "codex/fixture")
    git(repo, "add", "--", ".")
    git(repo, "-c", "user.name=T", "-c", "user.email=test@localhost", "commit", "-qm", "initial")
    m = project5.Manager(root)
    yield m, repo
    m.close()


def options(m, repo):
    info = m.select_repo(str(repo))
    assert (
        info["tests"] == ["tests/test_value.py"]
        and not info["blocked"]
        and info["report"]["stacks"] == ["Python"]
    )
    return FORM | dict(
        name="",
        criteria="",
        strict=True,
        main="codex",
        mainModel="demo",
        supervisorModel="demo",
        goal="return 2",
        treeWrite=True,
        share=True,
        continuous=True,
        autoRecover=True,
        maxCalls=26,
        repository=dict(token=info["token"], limit=1),
    )


class Driver:
    def __init__(self, mode=""):
        self.sessions = {}
        self.calls = []
        self.mode = mode

    def __call__(self, folder, engine, model, sid, text, timeout, cancel, **kw):
        c = json.loads(text.splitlines()[1])
        phase = c["supervisionPhase"]
        self.calls.append(c)
        role = "main" if phase in ("READY", "WORK", "ACK") else "supervisor"
        assert self.sessions.get(role) == sid
        tag = text.rsplit('"tag":"', 1)[1].split('"')[0]
        if phase == "DISCOVER":
            if not c["seen"]:
                obj = dict(inspect=["demo/value.py", "tests/test_value.py"])
            else:
                obj = dict(
                    scope=dict(
                        edits=["demo/value.py"],
                        tests=["tests/test_value.py"],
                        quotes={"demo/value.py": "value = 1", "tests/test_value.py": "self.assertEqual"},
                        reason="Target constant and related test",
                    )
                )
                if "maxItems" in c:
                    obj["criteria"] = ["return 2"]
                if self.mode == "bad":
                    obj["scope"]["edits"].append("other.py")
                if self.mode == "ask":
                    obj = {"ask": "Which behavior?"}
        elif phase == "WORK":
            rows = c.get("toolResults", [])
            if c.get("candidateMode"):
                assert c["fixedTests"]["tests/test_value.py"]
                obj = dict(candidate=[dict(path="other.py" if self.mode == "outside" else "demo/value.py",
                                           old="1", new="2")], disclosure=dict(facts=[], unknowns=[]))
            elif not rows:
                obj = dict(tools=[dict(tool="read_source", path="demo/value.py")])
            elif rows[0]["tool"] == "read_source":
                obj = dict(
                    tools=[
                        dict(
                            tool="replace_source",
                            path="other.py" if self.mode == "outside" else "demo/value.py",
                            before=rows[0]["result"]["sha"],
                            old="1",
                            new="2",
                        ),
                        dict(tool="run_tests"),
                    ]
                )
            else:
                obj = {"worked": True}
        elif phase == "REVIEW":
            assert c["isolatedTests"]["status"] == "PASS"
            obj = dict(
                checks={"AC01": dict(verdict="PASS", reason="observed", quote="value = 2")},
                evidence={"demo/value.py": "value = 2"},
            )
        else:
            obj = reply81(c)
        if obj.get("worked") is True:
            obj["disclosure"] = dict(facts=[], unknowns=[])
        if phase == "REVIEW":
            obj["dispositions"] = {}
        return self.sessions.setdefault(
            role, "ses_123456789" + role if engine == "opencode" else str(uuid.uuid4())
        ), json.dumps(dict(tag=tag, **obj))


@pytest.mark.parametrize("mode", ["missing", "unbound", "ignore", "false-pass", "stale-fix", "open", "resolved", "patch"])
def test_ledger_worktree_gate(fresh, mode, monkeypatch):
    from copy import deepcopy
    import supervision81
    from supervise4 import digest

    class LedgerDriver(Driver):
        def __call__(self, *args, **kwargs):
            sid, raw = super().__call__(*args, **kwargs)
            ctx, obj = self.calls[-1], json.loads(raw)
            phase = ctx["supervisionPhase"]
            previous = ctx.get("evidenceLedger")
            if phase == "PLAN" and previous:
                obj["order"]["method"] = "fix"
            if phase == "WORK" and previous and "tools" in obj:
                for tool in obj["tools"]:
                    if tool["tool"] == "replace_source":
                        tool.update(old="value = 2", new="value = 1 + 1")
            if previous and "candidate" in obj:
                obj["candidate"][0].update(old="value = 2", new="value = 1 + 1")
            if (obj.get("worked") or "candidate" in obj) and not previous:
                if mode == "missing":
                    obj.pop("disclosure")
                else:
                    obj["disclosure"] = dict(unknowns=["alternate inputs"], facts=[
                        dict(ac="AC01", path="demo/value.py", kind="critical",
                             quote="missing" if mode == "unbound" else "value = 2",
                             interpretation="Direct assignment fails the review criterion."),
                    ])
            if phase == "REVIEW":
                state = ctx["evidenceLedger"]
                ledger = state["items"]["AC01"]["ledger"]
                key, = ledger["critical"]
                assert ledger["observations"][key]["observation"] == "value = 2"
                if not previous.get("unknowns"):
                    obj["checks"]["AC01"]["quote"] = "value = 1 + 1"
                    obj["evidence"]["demo/value.py"] = "value = 1 + 1"
                    obj["dispositions"] = {
                        key: dict(status="resolved", reason="Uses an expression.", quote="value = 1 + 1")
                    }
                else:
                    assert state["unknowns"] == ["alternate inputs"]
                    if mode == "stale-fix":
                        obj["dispositions"] = {
                            key: dict(status="resolved", reason="Tests pass.", quote="value = 2")
                        }
                    elif mode != "ignore":
                        obj["dispositions"] = {key: dict(status="open", reason="Candidate must change.")}
                        if mode != "false-pass":
                            obj["checks"]["AC01"]["verdict"] = "REVISE"
                            obj.pop("evidence")
            return sid, json.dumps(obj)

    m, repo = fresh
    if mode == "patch":
        import catalog812
        import delegate814

        monkeypatch.setattr(catalog812, "discover", lambda _: dict(models=["gpt-demo"]))
        desk = delegate814.Desk(m)
        desk.owner(dict(action="enable"))
        m.select_repo(str(repo))
        desk.execute("osas_prepare_task", dict(request_id="rework-01", goal="return 2",
                                              criteria="return 2 from an expression"))
        card = desk.panel()["patch"]
        desk.owner(dict(action="startPatch", id=card["id"], pin=card["pin"]))
    else:
        m.start(options(m, repo) | dict(criteria="return 2 from an expression"), None)
    driver = LedgerDriver()
    if mode == "open":
        with patch("engines5.turn", driver):
            for _ in range(25):
                assert m.step()
                s = m.view()["project"]
                if s["review"] or s["status"] != "RUNNING":
                    break
    else:
        s = drive(m, driver)
    if mode in ("missing", "unbound", "ignore", "false-pass", "stale-fix"):
        assert s["status"] == "RECONCILE" and not s.get("ticket")
    elif mode == "open":
        assert s["phase"] == "PLAN" and s["review"]["AC01"]["verdict"] == "REVISE"
        assert not s.get("ticket")
    elif mode == "patch":
        assert s["status"] == "PATCH_READY" and s["result"]["receipt"]["applied"] is False
        assert len(s["testHistory"]) == 2 and len({r["draftSha"] for r in s["testHistory"]}) == 2
        assert not any(e["kind"] == "owner" for e in s["events"])
        assert "value = 1 + 1" in s["preview"]
    else:
        assert s["status"] == "OWNER" and s["ticket"]["kind"] == "execute", s["notice"]
        changed = deepcopy(s)
        changed["evidenceLedger"]["review"]["receipt"] = "stale"
        with pytest.raises(ValueError):
            supervision81.final_seal(changed)
        changed = deepcopy(s)
        changed["testReceipt"]["draftSha"] = digest({"demo/value.py": "value = 2"})
        with pytest.raises(ValueError):
            supervision81.final_seal(changed)
        assert s["finalSeal"] == supervision81.final_seal(s)


def test_auto(fresh):
    m, repo = fresh
    form = options(m, repo)
    d = Driver()
    s = m.start(form, None)["project"]
    assert not list(m.folder(s).glob("prepared")) and not d.calls
    s = drive(m, d)
    assert s["status"] == "OWNER" and s["ticket"]["kind"] == "execute", (
        s["phase"],
        s["notice"],
        s["events"][-3:],
    )
    assert s["config"]["acs"] == {"AC01": "return 2"} and s["calls"] == 13 and len(s["sessions"]) == 2
    assert s["config"]["target"]["suite"] == "tests/test_value.py" and list(s["config"]["original"]) == [
        "demo/value.py"
    ]
    assert (
        not targets6.git(repo, "status", "--porcelain")
        and (repo / "demo/value.py").read_text() == "value = 1\n"
    )
    assert (Path(s["treeLocation"]) / "demo/value.py").read_text() == "value = 2\n"
    assert project5.Manager(m.root).view()["project"]["ticket"] == s["ticket"]
    assert not s.get("result") and not (m.folder(s) / "review.patch").exists()
    s = m.control(m.active, "execute", s["ticket"]["id"], s["ticket"]["proposal"])["project"]
    assert s["result"]["receipt"]["exported"] and not s["result"]["receipt"]["applied"]
    assert not targets6.git(repo, "status", "--porcelain")


@pytest.mark.parametrize(
    "case", ["authorization", "changed", "selection", "limit", "token", "budget", "provider", "target"]
)
def test_preflight_no_side_effects(fresh, case):
    m, repo = fresh
    form = options(m, repo)
    if case == "authorization":
        form["share"] = False
    if case == "selection":
        m.select_repo(str(repo))
    if case == "token":
        form["repository"]["token"] = "expired"
    if case == "limit":
        form["repository"]["limit"] = True
    if case == "changed":
        (repo / "other.py").write_text("change")
    if case == "provider":
        form["main"] = "claude"
    if case == "budget":
        form["maxCalls"] = 12
    if case == "target":
        form["target"] = "forged"
    with pytest.raises(ValueError):
        m.start(form, None)
    assert not m.active and not list(m.root.iterdir()) and not (repo / ".git/worktrees").exists()


@pytest.mark.parametrize(
    "bad", ["alias", "relative", "dirty", "ignored", "symlink", "secret", "outside", "link", "mode"]
)
def test_unsafe_repo(fresh, bad):
    m, repo = fresh
    path = repo
    if bad == "alias":
        path = repo.parent / "alias"
        path.symlink_to(repo)
    if bad == "relative":
        path = Path("repo")
    if bad == "dirty":
        (repo / "other.py").write_text("changed")
    if bad == "ignored":
        (repo / "tmp.log").write_text("ignore")
    if bad == "outside":
        path = repo / "demo"
    if bad == "mode":
        (repo / "demo").chmod(0o777)
    if bad == "symlink":
        (repo / "escape.py").symlink_to(repo / "other.py")
    if bad == "link":
        (repo.parent / "link").hardlink_to(repo / "other.py")
    if bad == "secret":
        (repo / "credentials.json").write_text("{}")
        targets6.git(repo, "add", "--", "credentials.json")
        targets6.git(repo, "-c", "user.name=T", "-c", "user.email=test@localhost", "commit", "-qm", "fixture")
    with pytest.raises(ValueError):
        m.select_repo(str(path))
    assert not m.active


@pytest.mark.parametrize("case", ["bad", "outside", "ask", "wrong-base", "interrupted", "stale"])
def test_refuse_or_stop(fresh, case):
    m, repo = fresh
    form = options(m, repo)
    d = Driver(case)
    m.start(form, None)
    s = drive(m, d, steps=3 if case in ("wrong-base", "interrupted", "stale") else 24)
    if case in ("wrong-base", "interrupted", "stale"):
        assert s["phase"] == "PREPARE" and s["calls"] == 3
        if case == "wrong-base":
            (repo / "other.py").write_text("changed")
        if case == "stale":
            (m.folder(s) / "prepared").mkdir()
        if case == "interrupted":
            with patch("intake86.prepare", side_effect=KeyboardInterrupt), pytest.raises(KeyboardInterrupt):
                m.step()
            other = project5.Manager(m.root)
            s = other.view()["project"]
            assert not other.step() and s["pending"]["phase"] == "PREPARE"
        else:
            m.step()
            s = m.view()["project"]
    if case == "ask":
        assert s["ticket"]["kind"] == "question" and not m.step()
        m.control(m.active, "feedback", s["ticket"]["id"], "return 2")
        assert m.view()["project"]["phase"] == "DISCOVER"
    else:
        assert s["status"] == "RECONCILE" and not s.get("result")
    if case != "outside":
        assert not (repo / ".git/worktrees").exists() and not s["sessions"].get("main")
    else:
        assert (Path(s["treeLocation"]) / "other.py").read_text() == "value = 0\n"


def test_opencode_and_explicit_ac(fresh):
    m, repo = fresh
    opts = options(m, repo)
    d = Driver()
    m.start(
        opts
        | dict(
            main="opencode",
            supervisor="opencode",
            criteria="keep explicit AC",
            authority="confirm",
            continuous=False,
            autoRecover=False,
        ),
        None,
    )
    s = drive(m, d)
    assert s["ticket"]["kind"] == "dispatch" and s["config"]["acs"] == {"AC01": "keep explicit AC"}
    assert all(x.startswith("ses_") for x in s["sessions"].values())
    m.control(m.active, "approve", s["ticket"]["id"])
    s = drive(m, d)
    assert s["ticket"]["kind"] == "execute" and s["testReceipt"]["status"] == "PASS"
    m.control(m.active, "stop")
    s = m.start(options(m, repo), m.active)["project"]
    assert s["calls"] == 0 and not s.get("scope86") and not s.get("treeLocation")


def test_real_nested_sandbox(fresh):
    m, repo = fresh
    files = repository86.read_sources(repo)
    assert workspace8.run_snapshot(files, ["tests/test_value.py"], diagnose=True) == (
        "FAIL",
        [dict(path="tests/test_value.py", kind="AssertionError", line=4)],
    )
    files["tests/test_value.py"] = """import os,unittest,socket
class T(unittest.TestCase):
    def test_profile(self):
        self.assertFalse(os.path.exists('/home'))
        self.assertTrue(os.statvfs('/work').f_flag & os.ST_RDONLY)
        self.assertFalse(os.getenv('OSAS_ISOLATION_CANARY'))
        self.assertTrue({i[1] for i in socket.if_nameindex()} <= {'lo'})
"""
    with patch.dict("os.environ", {"OSAS_ISOLATION_CANARY": "sentinel"}):
        assert workspace8.run_snapshot(files, ["tests/test_value.py"]) == "PASS"
    with pytest.raises(ValueError):
        workspace8.run_snapshot({"../bad.py": "value=3"}, ["test_value.py"])


@pytest.mark.parametrize("merge", [False, True])
def test_browser_pick(fresh, monkeypatch, merge):
    m, repo = fresh
    d = Driver()
    monkeypatch.setattr(engines5, "turn", d)
    monkeypatch.setattr(repository86, "choose", lambda: str(repo))
    srv = launch.serve(m)
    threading.Thread(target=srv.serve_forever, daemon=True).start()
    m.run()
    try:
        with sync_playwright() as pw:
            b = pw.chromium.launch()
            p = b.new_page(viewport={"width": 390, "height": 900})
            errors = []
            p.on("pageerror", lambda e: errors.append(str(e)))
            p.goto("http://" + srv.host + "/#" + srv.key)
            expect(p.locator("#health")).to_have_text("本机已连接")
            p.click("#browseRepo")
            expect(p.locator("#repoNote")).to_contain_text("1 个候选测试")
            assert not d.calls and not m.active and not list(m.root.iterdir())
            expect(p.locator("[name=authority]")).to_have_value("auto")
            expect(p.locator("[name=continuous]")).to_be_checked()
            p.fill("#goal", "return 2")
            for k in ("mainModel", "supervisorModel"):
                p.fill("[name=" + k + "]", "example")
            if merge:
                p.check("[name=allowMerge]")
            for k in ("treeWrite", "share", "consent"):
                p.check("[name=" + k + "]")
            assert not p.input_value("[name=criteria]") and not p.input_value("[name=name]")
            p.click("#start")
            expect(p.locator("#execute")).to_be_visible(timeout=30000)
            expect(p.locator("#repoPlan")).to_contain_text("demo/value.py")
            job = m.view()["project"]
            assert job["deadline"] == job["created"] + 86400
            assert job["config"]["maxCalls"] == 1440 and job["config"]["interval"] == 15
            assert not errors and p.evaluate("document.documentElement.scrollWidth<=innerWidth")
            if merge:

                def decide(dialog):
                    if dialog.type == "prompt":
                        dialog.accept("codex/fixture")
                    else:
                        dialog.accept()

                p.on("dialog", decide)
                p.click("#execute")
                expect(p.locator("#merge86")).to_be_visible()
                assert (repo / "demo/value.py").read_text() == "value = 1\n"
                p.click("#merge86")
                expect(p.locator("#repoState")).to_have_text("本地已合并")
                assert (repo / "demo/value.py").read_text() == "value = 2\n"
            assert not errors
            b.close()
    finally:
        m.close()
        srv.shutdown()
        srv.server_close()


@pytest.mark.parametrize("scenario", ["merge", "decline", "expired", "moved", "default", "altered", "rerun"])
def test_local_approval(fresh, scenario):
    m, repo = fresh
    d = Driver()
    git = targets6.git
    head = git(repo, "rev-parse", "HEAD").decode().strip()
    m.start(options(m, repo) | dict(allowMerge=scenario != "default"), None)
    s = drive(m, d)
    ticket = s["ticket"]
    job = m.active
    assert ticket["kind"] == "execute" and not ticket.get("mergeApproval")
    with pytest.raises(ValueError):
        m.control(job, "merge", ticket["id"], ticket["proposal"])
    s = m.control(job, "execute", ticket["id"], ticket["proposal"])["project"]
    t = s["ticket"]
    assert t["kind"] == "final" and git(repo, "rev-parse", "HEAD").decode().strip() == head
    assert (repo / "demo/value.py").read_text() == "value = 1\n"
    for tid, code in [(ticket["id"], ticket["proposal"]), (t["id"], "invalid")]:
        with pytest.raises(ValueError):
            m.control(job, "merge", tid, code)
    if scenario == "default":
        assert "mergeApproval" not in t
        return
    if scenario == "decline":
        s = m.control(job, "accept", t["id"])["project"]
        assert s["status"] == "DONE" and not s.get("merged")
        assert git(repo, "rev-parse", "HEAD").decode().strip() == head
        return
    if scenario == "expired":
        with patch("project5.time.time", return_value=t["expiresAt"]), pytest.raises(ValueError):
            m.control(job, "merge", t["id"], t["mergeApproval"])
        assert git(repo, "rev-parse", "HEAD").decode().strip() == head
        return
    if scenario == "altered":
        (Path(s["treeLocation"]) / "demo/value.py").write_text("value = 17\n")
    if scenario == "moved":
        (repo / "other.py").write_text("user edit")
    if scenario == "rerun":
        with patch.object(workspace8, "test_candidate", return_value="FAIL"):
            s = m.control(job, "merge", t["id"], t["mergeApproval"])["project"]
    else:
        s = m.control(job, "merge", t["id"], t["mergeApproval"])["project"]
    with pytest.raises(ValueError):
        m.control(job, "merge", t["id"], t["mergeApproval"])
    if scenario != "merge":
        assert s["status"] == "RECONCILE" and not s.get("merged")
        assert git(repo, "rev-parse", "HEAD").decode().strip() == head
        if scenario == "moved":
            assert (repo / "other.py").read_text() == "user edit"
        return
    assert s["status"] == "DONE" and s["merged"]["base"] == head
    assert git(repo, "rev-parse", "HEAD").decode().strip() == s["merged"]["head"] != head
    assert (repo / "demo/value.py").read_text() == "value = 2\n" and not git(repo, "status", "--porcelain")
    assert git(repo, "rev-parse", "HEAD^").decode().strip() == head
    assert project5.Manager(m.root).view()["project"]["merged"] == s["merged"]
