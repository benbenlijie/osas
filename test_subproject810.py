"""Untracked subproject, synthetic desktop history, real private worktree; no user data."""

import fcntl
import json
from pathlib import Path
import threading

import pytest
from playwright.sync_api import sync_playwright, expect

import engines5
from engines5 import turn as cli_turn
import launch
import profile87
import takeover89
import targets6
from test_intake86 import fresh, options, Driver  # noqa: F401
from test_supervision81 import drive
from test_takeover89 import Local, MODEL, UID, POLICY


@pytest.fixture
def module(fresh, monkeypatch, tmp_path):  # noqa: F811
    m, parent = fresh
    template = options(m, parent)
    root = parent / "blur_filter_system"
    root.mkdir(mode=0o700)
    (root / "value.py").write_text("value = 1\n")
    (root / "test_value.py").write_text(
        (parent / "tests/test_value.py").read_text().replace("demo.value", "value")
    )
    (root / "runs").mkdir()
    (root / "runs" / "outside.py").write_text("never_import_this")
    (root / "my_key.py").write_text("never_import_this")
    (root / ".env").write_text("never_import_this")
    (root / "data.json").write_text("never_import_this")
    home = tmp_path / "codex"
    monkeypatch.setenv("CODEX_HOME", str(home))
    local = Local(root, home)
    return m, root, local, template


def test_static_import_hints_never_include_excluded_names(module):
    m, root, *_ = module
    (root / "value.py").write_text('import os, third_party, my_key\nfrom runs import example\n')
    info = m.select_repo(str(root), snapshot=True)
    assert info["importHints"] == {"omitted": 2, "external": 1}
    assert not m.active


def desktop(local):
    old = local.log
    local.log = old.with_name("rollout-2026-12-23T10-30-00-" + UID + "_" + UID + ".jsonl")
    old.rename(local.log)
    policy = {"type": "disabled"}
    local.sql(
        "state_5.sqlite",
        "update threads set rollout_path=?,sandbox_policy=?",
        (str(local.log), json.dumps(policy)),
    )
    entries = [json.loads(line) for line in local.log.read_text().splitlines()]
    for row in entries:
        d = row["payload"]
        if row["type"] == "turn_context":
            d["sandbox_policy"] = {"type": "danger-full-access"}
        if "thread_settings" in d:
            d["thread_settings"]["permission_profile"] = policy
    local.log.write_text("".join(json.dumps(r) + "\n" for r in entries))


def grants(module, adopt=False):
    m, root, local, template = module
    info = m.select_repo(str(root), snapshot=True)
    assert info["files"] == ["test_value.py", "value.py"] and info["tests"] == ["test_value.py"]
    assert info["snapshot"]["excluded"] == [".env", "data.json", "my_key.py", "runs"]
    form = template | dict(repository=dict(limit=100, token=info["token"]), confirmSnapshot=True)
    if adopt:
        preview = m.select_supervisor(UID, snapshot_token=info["token"])
        form.update(
            supervisorModel=MODEL, privateHandoff=True, adopt=dict(token=preview["token"], confirm=True)
        )
    return form


@pytest.mark.parametrize(
    "bad",
    [
        "unconfirmed",
        "changed",
        "symlink",
        "hardlink",
        "other_writable",
        "source_alias",
        "merge",
        "grant_type",
        "limit",
        "owner",
        "new_file",
        "conflict",
        "wrongcwd",
        "policy",
        "absent",
    ],
)
def test_fail_before_start(module, bad, monkeypatch):
    m, root, local, template = module
    path = root / "value.py"
    form = grants(module, True)
    if bad == "unconfirmed":
        form.pop("confirmSnapshot")
    if bad == "changed":
        path.write_text("value = 4\n")
    if bad == "symlink":
        (root / "link.py").symlink_to(root.parent / "other.py")
    if bad == "hardlink":
        (root / "link.py").hardlink_to(root.parent / "other.py")
    if bad == "other_writable":
        path.chmod(0o666)
    if bad == "merge":
        form["allowMerge"] = True
    if bad == "grant_type":
        form["confirmSnapshot"] = 1
    if bad == "limit":
        form["repository"]["limit"] = 101
    if bad == "owner":
        form.pop("privateHandoff")
    if bad == "new_file":
        (root / "extra.py").write_text("x=1\n")
    if bad == "conflict":
        local.turn("someone", "else")
    if bad == "wrongcwd":
        local.sql("state_5.sqlite", "update threads set cwd=?", (str(root.parent),))
    if bad == "policy":
        local.sql("state_5.sqlite", "update threads set sandbox_policy='{}'")
    if bad == "absent":
        (root / "value.py").rename(root / "old.py")
    if bad == "source_alias":
        alias = root.parent / "alias"
        alias.symlink_to(root)
        with pytest.raises(ValueError):
            m.select_repo(str(alias), snapshot=True)
    with pytest.raises(ValueError):
        m.start(form, None)
    assert not m.active and not local.calls and not (m.root.parent / "osas810-imports").exists()


def test_group_conflict(module, monkeypatch):
    import grp
    from types import SimpleNamespace

    m, root, _, _ = module
    root.chmod(0o775)
    monkeypatch.setattr(grp, "getgrgid", lambda gid: SimpleNamespace(gr_name="other", gr_mem=["unknown"]))
    with pytest.raises(ValueError):
        grants(module)


def test_excluded_collision():
    repo = dict(
        files=["old.py", "test_a.py"],
        editable=["old.py"],
        profiles={"test_a.py": "unittest"},
        tests=["test_a.py"],
        snapshot=dict(excluded=["value.PY"]),
        limit=2,
        allowCreate=True,
    )
    with pytest.raises(ValueError, match="冲突"):
        profile87.validate(
            dict(edits=[], create=["value.py"], tests=["test_a.py"], reason="r", quotes={"test_a.py": "x"}),
            repo,
            {"test_a.py": "x"},
        )


@pytest.mark.parametrize("violation", ["", "unsafe", "extra", "other", "legacy"])
def test_original_thread_handoff(module, violation):
    m, root, local, _ = module
    desktop(local)
    with pytest.raises(ValueError):
        m.select_supervisor(UID)
    form = grants(module, True)
    before = local.log.read_bytes()
    assert not m.active and not list(m.root.iterdir())
    original = targets6.git(root.parent, "status", "--porcelain")
    s = m.start(form, None)["project"]
    folder = m.folder(s)
    private = folder / "supervisor"
    replica = Path((folder / "root.txt").read_text())
    assert replica.name == root.name and not replica.is_relative_to(root.parent)
    assert {f.name for f in replica.iterdir()} == {".git", "test_value.py", "value.py"}
    assert not s["calls"] and s["config"]["repository"]["limit"] == 100 and not s["config"].get("allowMerge")
    assert local.log.read_bytes() == before
    d = Driver()
    d.sessions["supervisor"] = UID

    def engine(folder, eng, model, sid, text, *args, **kw):
        assert "never_import_this" not in text and "my_key.py" not in text and "runs/" not in text
        if folder == private:
            assert sid == UID and kw["private_handoff"] and kw["tree_mode"]
            local.root = private
            local.sql(
                "state_5.sqlite",
                "update threads set cwd=?,sandbox_policy=?",
                (str(private), json.dumps(POLICY)),
            )
            if json.loads(text.splitlines()[1])["supervisionPhase"] == "ADOPT":
                reply = local(folder, eng, model, sid, text, *args, **kw)
                if violation == "unsafe":
                    local.sql("state_5.sqlite", "update threads set sandbox_policy='{}'")
                if violation == "extra":
                    local.turn("unrelated", "change")
                if violation == "other":
                    local.sql("state_5.sqlite", "update threads set cwd=?", (str(root),))
                if violation == "legacy":
                    local.sql(
                        "state_5.sqlite",
                        "update threads set sandbox_policy=?",
                        (json.dumps(dict(type="disabled")),),
                    )
                return reply
        sid, r = d(folder, eng, model, sid, text, *args, **kw)
        r = r.replace("demo/value.py", "value.py").replace("tests/test_value.py", "test_value.py")
        if folder == private:
            local.turn(text, r)
        return sid, r

    s = drive(m, engine)
    assert targets6.git(root.parent, "status", "--porcelain") == original
    assert not (root.parent / ".git/worktrees").exists() and (root / "value.py").read_text() == "value = 1\n"
    if violation:
        assert s["status"] == "RECONCILE" and s["calls"] == 1 and "main" not in s["sessions"]
        return
    assert s["status"] == "OWNER" and s["ticket"]["kind"] == "execute", s["events"][-3:]
    assert s["testReceipt"]["status"] == "PASS" and s["cursor89"]["switched810"]
    assert (
        local.log.read_bytes().startswith(before)
        and (Path(s["treeLocation"]) / "value.py").read_text() == "value = 2\n"
    )
    t = s["ticket"]
    s = m.control(m.active, "execute", t["id"], t["proposal"])["project"]
    assert not s["ticket"].get("mergeApproval") and (folder / "review.patch").read_text() == s["preview"]
    assert targets6.git(root.parent, "status", "--porcelain") == original


def test_ui_wait_and_checklist(module, monkeypatch):
    m, root, local, _ = module
    desktop(local)
    server = launch.serve(m)
    threading.Thread(target=server.serve_forever, daemon=True).start()
    try:
        with sync_playwright() as pw, local.writer.open("xb") as writer:
            fcntl.flock(writer, fcntl.LOCK_EX)
            b = pw.chromium.launch()
            p = b.new_page(viewport={"width": 390, "height": 840})
            errors = []
            p.on("pageerror", lambda e: errors.append(str(e)))
            p.goto("http://" + server.host + "/#" + server.key)
            expect(p.locator("#health")).to_have_text("本机已连接")
            p.fill("#repoPath", str(root))
            p.click("#scanRepo")
            expect(p.locator("#gaps810")).to_contain_text("子项目源码快照")
            p.check("#snapshot810")
            p.click("#scanRepo")
            expect(p.locator("#scope810")).to_contain_text("纳入 2 份")
            assert p.is_hidden("#mergePermit")
            p.fill("#fileLimit", "101")
            expect(p.locator("#gaps810")).to_contain_text("1–100")
            p.fill("#fileLimit", "100")
            p.check("#adoptMode")
            p.fill("#thread89", UID)
            p.click("#inspect89")
            expect(p.locator("#gaps810")).to_contain_text("写入者")
            expect(p.locator("#confirm89")).to_be_disabled()
            p.clock.install()
            p.click("#wait810")
            expect(p.locator("#wait810")).to_have_text("停止等候")
            writer.close()
            p.clock.fast_forward(15500)
            expect(p.locator("#info89")).to_contain_text("1 个历史轮次")
            assert not m.active and not local.calls
            assert p.input_value("[name=mainModel]") == MODEL and not p.is_checked("#confirm89")
            p.fill("#goal", "return 2")
            expect(p.locator("[name=authority]")).to_have_value("auto")
            expect(p.locator("[name=continuous]")).to_be_checked()
            expect(p.locator("[name=minutes]")).to_have_value("1440")
            expect(p.locator("[name=maxCalls]")).to_have_value("1440")
            expect(p.locator("[name=interval]")).to_have_value("15")
            # The existing 12-hour setup is still accepted as a manual override.
            p.fill("[name=maxCalls]", "240")
            p.fill("[name=minutes]", "720")
            p.fill("[name=interval]", "15")
            for k in (
                "#confirmSnapshot",
                "#privateHandoff",
                "#confirm89",
                "[name=share]",
                "[name=treeWrite]",
                "[name=consent]",
            ):
                p.check(k)
            expect(p.locator("#start")).to_be_enabled()
            assert not errors and p.evaluate("document.documentElement.scrollWidth<=innerWidth")
            p.fill("#thread89", "invalid")
            expect(p.locator("#start")).to_be_disabled()
            assert not p.is_checked("#privateHandoff") and not p.is_checked("[name=consent]") and not m.active
            b.close()
    finally:
        server.shutdown()
        server.server_close()


def test_private_dir_injection_stops_before_first_turn(module):
    m, root, local, _ = module
    s = m.start(grants(module, True), None)["project"]
    (m.folder(s) / "supervisor/AGENTS.md").write_text("injected")
    assert m.step()
    s = m.view()["project"]
    assert s["status"] == "RECONCILE" and not s["calls"] and not local.calls


def test_private_handoff_must_use_readonly_cli(module, monkeypatch):
    m, root, local, _ = module
    s = m.start(grants(module, True), None)["project"]
    folder = m.folder(s) / "supervisor"
    seen = []

    def invoke(argv, cwd, env, body, *args):
        assert cwd == folder and argv[1:4] == ["exec", "--sandbox", "read-only"]
        assert argv[-5:] == ["--cd", str(folder), "resume", UID, "-"]
        assert "--dangerously-bypass-approvals-and-sandbox" not in argv
        assert set(["hooks", "shell_tool", "unified_exec", "multi_agent", "plugins"]) <= set(argv)
        seen.append(1)
        raise TimeoutError

    monkeypatch.setattr(engines5.shutil, "which", lambda v: "/mock/codex")
    monkeypatch.setattr(engines5, "invoke", invoke)
    with pytest.raises(TimeoutError):
        cli_turn(
            folder, "codex", MODEL, UID, "handoff", 1, lambda: False, tree_mode=True, private_handoff=True
        )
    assert seen == [1] and not local.calls


def test_cwd_change_rejects_additional_input():
    text = (
        "<environment_context><cwd>/private</cwd><shell>bash</shell>"
        "<current_date>2026-12-23</current_date><timezone>Asia/Shanghai</timezone>"
        "<filesystem><workspace_roots><root>/private</root></workspace_roots>"
        '<permission_profile type="managed"><file_system type="restricted">'
        '<entry access="read"><special>:root</special></entry></file_system>'
        "</permission_profile></filesystem></environment_context>"
    )
    assert takeover89._environment810(text, "/private")
    assert not takeover89._environment810(text, "/other")
    assert not takeover89._environment810(text + "unrelated", "/private")
    assert not takeover89._environment810(text.replace("read", "write"), "/private")


def test_hundred_files_investigation_and_snapshot(module):
    import intake86
    import workspace8
    import patch7
    import hashlib

    m, root, local, _ = module
    for i in range(99):
        (root / f"a{i}.py").write_text("x = 0\n")
    info = m.select_repo(str(root), snapshot=True)
    form = module[3] | dict(repository=dict(limit=100, token=info["token"]), confirmSnapshot=True)
    s = m.start(form, None)["project"]
    _, files = intake86.inventory(s, m.folder(s))
    req = {"tag": "scan", "role": "supervisor"}
    for start in range(0, len(files), 8):
        raw = json.dumps(dict(tag="scan", inspect=list(files)[start : start + 8]))
        assert not intake86.accept(s, req, raw, files)
    names = sorted(set(files) - {"test_value.py"})
    assert len(names) == 100 and s["reads86"] == 13
    plan = dict(
        edits=names,
        tests=["test_value.py"],
        quotes={k: v.splitlines()[0] for k, v in files.items()},
        reason="scope",
    )
    assert not intake86.accept(s, req, json.dumps(dict(tag="scan", scope=plan, criteria=["test"])), files)
    entries = {n: hashlib.sha256(files[n].encode()).hexdigest() for n in names}
    assert len(patch7.validate_manifest(entries, worktree=True)) == 100
    assert workspace8.tool_limit(entries) >= 201
