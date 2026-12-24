"""External Codex lifecycle using synthetic local history and SQLite, no account access."""

import fcntl
import json
from pathlib import Path
import sqlite3
import uuid

import pytest

import engines5
import project5
import takeover89
from test_project5 import ALL, FORM
from test_supervision81 import drive, reply81
from test_intake86 import fresh, options, Driver  # noqa: F401

UID = "aaaaaaa1-1234-4123-8123-123456789abc"
MODEL = "example"
POLICY = dict(
    type="managed", network="restricted", file_system={"type": "restricted", "entries": [dict(access="read")]}
)


class Local:
    def __init__(self, directory, home):
        self.root = directory
        self.home = home
        self.log = home / "sessions" / ("rollout-" + UID + ".jsonl")
        self.writer = home / "thread-writer-locks" / (UID + ".lock")
        for folder in ("sessions", "thread-writer-locks", "sqlite"):
            (home / folder).mkdir(parents=True)
        self.sql(
            "state_5.sqlite",
            "create table threads(id,rollout_path,cwd,model,sandbox_policy,model_provider,creator_account_id,creator_user_id,archived)",
        )
        self.sql(
            "state_5.sqlite",
            "insert into threads values(?,?,?,?,?,?,?,?,0)",
            (UID, str(self.log), str(directory), MODEL, json.dumps(POLICY), "test", "a", "u"),
        )
        self.sql("queue_1.sqlite", "create table queued_items(thread_id)")
        self.sql("sqlite/codex.db", "create table automations(target_thread_id,status)")
        self.add("session_meta", id=UID, cwd=str(directory), creator_account_id="a", creator_user_id="u")
        self.turn("old input not for Main", "legacy reply")
        self.log.chmod(0o600)
        self.calls = []
        self.main = str(uuid.uuid4())

    def sql(self, name, query, args=()):
        with sqlite3.connect(self.home / name) as db:
            db.execute(query, args)

    def add(self, kind, **payload):
        with self.log.open("a") as f:
            print(json.dumps(dict(type=kind, payload=payload)), file=f)

    def turn(self, text, reply, *, wrong=False, tool=False):
        tid = str(uuid.uuid4())
        self.add(
            "event_msg",
            type="thread_settings_applied",
            thread_id=UID,
            thread_settings=dict(cwd=str(self.root), permission_profile=POLICY),
        )
        self.add("event_msg", type="task_started", turn_id=tid)
        self.add(
            "turn_context", cwd=str(self.root), turn_id=tid, sandbox_policy={"type": "read-only"}, model=MODEL
        )
        self.add("response_item", type="message", role="user", content=[{"text": "bad" if wrong else text}])
        if tool:
            self.add("response_item", type="function_call")
        self.add("response_item", type="message", role="assistant", content=[{"text": reply}])
        self.add("event_msg", type="task_complete", turn_id=tid, last_agent_message=reply)

    def form(self, manager):
        v = manager.select_supervisor("codex://threads/" + UID)
        assert v.keys() == {"uid", "model", "cwd", "count", "token"} and v["count"] >= 1
        return FORM | dict(
            main="codex",
            supervisorModel=MODEL,
            mainModel="demo",
            strict=True,
            criteria="提供责任人",
            adopt=dict(confirm=True, token=v["token"]),
        )

    def __call__(self, folder, engine, model, sid, prompt, timeout, cancel, **opts):
        ctx = json.loads(prompt.splitlines()[1])
        phase = ctx["supervisionPhase"]
        self.calls.append(phase)
        if phase == "ADOPT":
            obj = dict(
                role="supervisor",
                executor="main",
                goal=ctx["goal"],
                prior="legacy summary",
                risk="missing tests",
                adjustment="independent proof",
                next="inspect",
            )
            tag = ctx["tag"]
        else:
            obj = reply81(ctx)
            tag = prompt.rsplit('"tag":"', 1)[1].split('"')[0]
        raw = json.dumps(dict(tag=tag, **obj))
        if phase in ("READY", "ACK", "WORK"):
            assert folder.name == "main" and sid == (None if phase == "READY" else self.main)
            assert "legacy summary" not in prompt and "old input not for Main" not in prompt
            return self.main, raw
        assert folder == self.root and model == MODEL and sid == UID and opts["tree_mode"]
        self.turn(prompt, raw)
        return UID, raw


@pytest.fixture
def local(tmp_path, monkeypatch):
    home = tmp_path / "codex"
    monkeypatch.setenv("HOME", str(tmp_path))
    monkeypatch.setenv("CODEX_HOME", str(home))
    monkeypatch.setattr(engines5, "installed", lambda: ALL)
    monkeypatch.setattr(engines5, "turn", lambda *a, **kw: pytest.fail("Unexpected provider request"))
    project = tmp_path / "repo"
    project.mkdir(mode=0o700, exist_ok=True)
    return Local(project, home)


@pytest.fixture
def controller(tmp_path, local):
    state = tmp_path / "private"
    state.mkdir(mode=0o700)
    m = project5.Manager(state)
    yield m
    m.close()


@pytest.mark.parametrize(
    "case",
    [
        "queue",
        "automation",
        "active",
        "writer",
        "archive",
        "model",
        "unsafe",
        "aborted",
        "other",
        "partial",
        "missing",
        "symlink",
        "moved",
        "self",
    ],
)
def test_invalid_or_busy_thread(local, controller, case, monkeypatch):
    if case == "queue":
        local.sql("queue_1.sqlite", "insert into queued_items values(?)", (UID,))
    if case == "automation":
        local.sql("sqlite/codex.db", "insert into automations values(?,'ACTIVE')", (UID,))
    if case == "active":
        local.add("event_msg", type="task_started", turn_id="pending")
    if case == "writer":
        writer = local.writer.open("xb")
        fcntl.flock(writer, fcntl.LOCK_EX)
    if case == "archive":
        local.sql("state_5.sqlite", "update threads set archived=1")
    if case == "model":
        local.sql("state_5.sqlite", "update threads set model='new'")
    if case == "unsafe":
        local.sql("state_5.sqlite", "update threads set sandbox_policy='{}'")
    if case == "aborted":
        local.add("event_msg", type="task_started", turn_id="bad")
        local.add("event_msg", type="turn_aborted", turn_id="bad")
    if case == "other":
        local.sql("state_5.sqlite", "update threads set creator_account_id='other'")
    if case == "partial":
        with local.log.open("a") as f:
            f.write("{")
    if case == "missing":
        local.log.rename(local.home / "absent")
    if case == "symlink":
        local.log.rename(local.home / "target")
        local.log.symlink_to(local.home / "target")
    if case == "moved":
        local.sql("state_5.sqlite", "update threads set cwd=?", (str(local.root.parent),))
    if case == "self":
        monkeypatch.setenv("CODEX_THREAD_ID", UID)
    with pytest.raises(ValueError):
        controller.select_supervisor(UID)
    if case == "writer":
        writer.close()
    assert not controller.active and not controller.adoption


@pytest.mark.parametrize(
    "case", ["no-consent", "token", "model", "strict", "engine", "extra", "changed", "expired", "budget"]
)
def test_frozen_grant_required(local, controller, case):
    form = local.form(controller)
    if case == "no-consent":
        form["adopt"]["confirm"] = 1
    if case == "token":
        form["adopt"]["token"] = "other"
    if case == "model":
        form["supervisorModel"] = "different"
    if case == "strict":
        form["strict"] = False
    if case == "engine":
        form["supervisor"] = "opencode"
    if case == "extra":
        form["adopt"]["uid"] = UID
    if case == "changed":
        local.turn("manual turn", "response")
    if case == "expired":
        controller.adoption = (*controller.adoption[:2], controller.adoption[2] - 601)
    if case == "budget":
        form["maxCalls"] = 8
    with pytest.raises(ValueError):
        controller.start(form, None)
    assert not controller.active and controller.lease is None and not list(controller.root.glob("job-*"))


def test_handoff_and_manual_interruption(local, controller):
    controller.start(local.form(controller), None)
    s = drive(controller, local)
    assert local.calls == ["ADOPT", "GOAL", "SURVEY", "READY", "PLAN", "ACK", "WORK", "REVIEW", "GOAL"]
    assert s["status"] == "OWNER" and s["ticket"]["kind"] == "final"
    assert s["sessions"] == dict(main=local.main, supervisor=UID)
    assert s["cursor89"]["count"] == 7 and s["config"]["adopt"]["count"] == 1
    assert s["handoff89"]["prior"] == "legacy summary" and not s["decisions"]
    assert "old input not for Main" not in json.dumps(s)
    local.turn("manual change", "answer")
    controller.watch_once()
    assert controller.view()["project"]["status"] == "RECONCILE" and not controller.step()
    controller.control(s["id"], "stop")
    assert controller.lease is None
    assert local.log.is_file() and takeover89.preview(UID)["count"] == 8


def test_pause_restart_and_conflict(local, controller, tmp_path):
    controller.start(local.form(controller), None)
    drive(controller, local, steps=1)
    controller.control(controller.active, "pause")
    second = tmp_path / "second"
    second.mkdir(mode=0o700)
    other = project5.Manager(second)
    with pytest.raises(ValueError):
        other.start(local.form(other), None)
    assert not other.active
    controller.close()
    reopened = project5.Manager(controller.root)
    try:
        assert reopened.view()["project"]["status"] == "PAUSED"
        reopened.control(reopened.active, "resume")
        s = drive(reopened, local)
        assert s["ticket"]["kind"] == "final" and local.calls.count("ADOPT") == 1
        reopened.control(s["id"], "accept", s["ticket"]["id"])
        assert reopened.lease is None
    finally:
        reopened.close()
        other.close()


@pytest.mark.parametrize(
    "error", ["no-log", "wrong-tag", "tool", "more", "wrong-uid", "role", "input", "old"]
)
def test_bad_handoff_no_fallback(local, controller, error):
    controller.start(local.form(controller), None)

    def fail(folder, engine, model, sid, prompt, *args, **kwargs):
        ctx = json.loads(prompt.splitlines()[1])
        reply = json.dumps(
            dict(
                role="main" if error == "role" else "supervisor",
                executor="main",
                goal=ctx["goal"],
                tag="old" if error == "wrong-tag" else ctx["tag"],
                prior="p",
                risk="r",
                next="n",
                adjustment="a",
            )
        )
        if error == "old":
            local.log.write_bytes(local.log.read_bytes().replace(b"legacy reply", b"changed text"))
        if error == "more":
            local.turn("manual", "ok")
        if error != "no-log":
            local.turn(prompt, reply, wrong=error == "input", tool=error == "tool")
        return (local.main if error == "wrong-uid" else UID), reply

    s = drive(controller, fail)
    assert s["status"] == "RECONCILE" and s["calls"] == 1 and not s.get("handoff89")
    assert "main" not in s["sessions"] and not controller.step()


def test_bound_repo_and_external_change(fresh, monkeypatch, tmp_path):  # noqa: F811
    m, repo = fresh
    home = tmp_path / "codex"
    monkeypatch.setenv("CODEX_HOME", str(home))
    local = Local(repo, home)
    form = options(m, repo)
    form.update(supervisorModel=MODEL, adopt=local.form(m)["adopt"])
    m.start(form, None)
    d = Driver()
    d.sessions["supervisor"] = UID

    def engine(folder, eng, model, sid, text, *args, **kw):
        ctx = json.loads(text.splitlines()[1])
        if ctx.get("supervisionPhase") == "ADOPT":
            return local(folder, eng, model, sid, text, *args, **kw)
        if folder == repo:
            assert sid == UID
            uid, r = d(Path("supervisor"), eng, model, sid, text, *args, **kw)
            local.turn(text, r)
            return uid, r
        return d(folder, eng, model, sid, text, *args, **kw)

    s = drive(m, engine)
    assert s["ticket"]["kind"] == "execute" and s["testReceipt"]["status"] == "PASS"
    local.turn("unexpected", "answer")
    assert (
        m.control(s["id"], "execute", s["ticket"]["id"], s["ticket"]["proposal"])["project"]["status"]
        == "RECONCILE"
    )
    assert not (m.folder(s) / "review.patch").exists()


def test_inflight_restart_never_reissues_handoff(local, controller, monkeypatch):
    controller.start(local.form(controller), None)

    def interrupt(*args, **kwargs):
        raise KeyboardInterrupt()

    monkeypatch.setattr(engines5, "turn", interrupt)
    with pytest.raises(KeyboardInterrupt):
        controller.step()
    controller.close()
    other = project5.Manager(controller.root)
    try:
        s = other.view()["project"]
        assert s["status"] == "RECONCILE" and s["pending"]["phase"] == "ADOPT"
        assert not other.step() and s["sessions"] == dict(supervisor=UID) and s["calls"] == 1
    finally:
        other.close()


def test_reject_wrong_repo(fresh, monkeypatch, tmp_path):  # noqa: F811
    manager, repo = fresh
    folder = tmp_path / "unrelated"
    folder.mkdir(mode=0o700)
    home = tmp_path / "local"
    monkeypatch.setenv("CODEX_HOME", str(home))
    ext = Local(folder, home)
    form = options(manager, repo)
    form.update(supervisorModel=MODEL, adopt=ext.form(manager)["adopt"])
    with pytest.raises(ValueError, match="所选仓库"):
        manager.start(form, None)
    assert not manager.active and not (repo / ".git/worktrees").exists()


def test_preflight_without_raw_history_or_grants(local, controller):
    data = local.form(controller)
    local.add("response_item", type="message", role="user", content=[{"text": "incoming"}])
    with pytest.raises(ValueError):
        controller.select_supervisor(UID)
    with pytest.raises(ValueError):
        controller.start(data, None)
    assert controller.lease is None


def test_no_external_resume_after_pause(local, controller):
    controller.start(local.form(controller), None)
    drive(controller, local, steps=2)
    controller.control(controller.active, "pause")
    local.turn("unsupervised", "other current goal")
    s = controller.control(controller.active, "resume")["project"]
    assert s["status"] == "RECONCILE" and s["calls"] == 2 and not controller.step()


def test_nonempty_supervisor_handshake_before_main(local, controller):
    form = local.form(controller)
    controller.start(form, None)
    s = drive(controller, local, steps=1)
    assert s["pending"] is None and s["phase"] == "SURVEY" and not s["check"] and "main" not in s["sessions"]
    assert not (controller.folder(s) / "supervisor").exists()
    assert s["receipts"][0]["phase"] == "ADOPT" and s["handoff89"]["goal"] == form["goal"]
    s = drive(controller, local, steps=1)
    assert s["check"]["verdict"] == "ALIGNED"
    assert s["checkpoints"][0]["card"]["remaining"] == ["AC01"]


def test_browser_consent_and_status(local, controller, monkeypatch):
    import os
    import threading
    from playwright.sync_api import sync_playwright, expect
    import launch

    old = Path(
        os.environ.get(
            "PLAYWRIGHT_BROWSERS_PATH",
            Path(__import__("pwd").getpwuid(os.getuid()).pw_dir) / ".cache/ms-playwright",
        )
    )
    monkeypatch.setenv("PLAYWRIGHT_BROWSERS_PATH", str(old))
    monkeypatch.setattr(engines5, "turn", local)
    server = launch.serve(controller)
    threading.Thread(target=server.serve_forever, daemon=True).start()
    controller.run()
    try:
        with sync_playwright() as pw:
            b = pw.chromium.launch()
            page = b.new_page(viewport=dict(width=390, height=840))
            errors = []
            page.on("pageerror", lambda e: errors.append(str(e)))
            page.goto("http://" + server.host + "/#" + server.key)
            expect(page.locator("#health")).to_have_text("本机已连接")
            assert not page.is_checked("#adoptMode")
            page.check("#adoptMode")
            page.fill("#thread89", UID)
            page.click("#inspect89")
            expect(page.locator("#info89")).to_contain_text("1 个历史轮次")
            assert not local.calls and not controller.active and not page.is_checked("#confirm89")
            page.check("#confirm89")
            page.fill("#thread89", UID + "a")
            assert not page.is_checked("#confirm89")
            page.fill("#thread89", "codex://threads/" + UID)
            page.click("#inspect89")
            expect(page.locator("#info89")).to_contain_text("1 个历史轮次")
            page.select_option("[name=authority]", "auto")
            page.fill("[name=goal]", "写清单")
            page.fill("[name=criteria]", "验收")
            page.fill("[name=name]", "原会话")
            page.fill("[name=mainModel]", "demo")
            page.check("[name=consent]")
            expect(page.locator("#start")).to_be_disabled()
            page.check("#confirm89")
            page.check("[name=consent]")
            page.click("#start")
            expect(page.locator("#accept")).to_be_visible(timeout=15000)
            expect(page.locator("#report89")).to_contain_text("legacy summary")
            expect(page.locator("#monitor89")).to_contain_text("已复核 2 次")
            expect(page.locator("#origin89")).to_contain_text("已核验追加 6 轮")
            assert page.evaluate("document.documentElement.scrollWidth<=innerWidth") and not errors
            page.on("dialog", lambda d: d.accept())
            page.click("#stop")
            expect(page.locator("#state89")).to_contain_text("已结束")
            assert controller.lease is None
            b.close()
    finally:
        server.shutdown()
        server.server_close()
