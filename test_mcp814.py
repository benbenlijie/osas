"""Unpaid operator tests: actual stdio, role simulations, browser and worktree controller."""

import asyncio
from concurrent.futures import ThreadPoolExecutor
import json
from pathlib import Path
import sys
import threading
from unittest.mock import patch

import pytest
from mcp import ClientSession, StdioServerParameters
from mcp.client.stdio import stdio_client
from playwright.sync_api import sync_playwright, expect

import delegate814
import engines5
import launch
import local814
import project5
from test_project5 import FORM, ALL
from test_intake86 import fresh, options, Driver  # noqa: F401
from test_supervision81 import drive


TASK = dict(request_id="demo-task01", goal="按目标开发", criteria="一次独立回读", grant_id="")
TEMPLATE = {k: v for k, v in FORM.items() if k not in ("goal", "name", "source", "criteria", "strict")}
TEMPLATE.update(main="codex", mainModel="demo", supervisorModel="demo", requestMinutes=30)


@pytest.fixture
def desk(tmp_path, monkeypatch):
    monkeypatch.setattr(engines5, "installed", lambda: ALL)
    monkeypatch.setattr(engines5, "turn", lambda *a, **kw: pytest.fail("no live dispatch"))
    m = project5.Manager(tmp_path)
    d = delegate814.Desk(m)
    d.owner(dict(action="enable"))
    yield d
    m.close()


def grant(d, form=None):
    return d.owner(dict(action="grant", form=form or TEMPLATE, previous=d.manager.active))["grant"][
        "grant_id"
    ]


def test_stdio_and_shared_controller(desk):
    m = desk.manager
    desk.owner(dict(action="disable"))
    params = StdioServerParameters(
        command=sys.executable,
        args=["-IB", str(Path(__file__).with_name("osas_mcp.py").resolve()), "--state", str(m.root)],
    )

    async def session():
        async with stdio_client(params) as streams, ClientSession(*streams) as client:
            await client.initialize()
            tools = (await client.list_tools()).tools
            assert {t.name for t in tools} == set(local814.TOOLS) and len(tools) == 15
            assert all(t.inputSchema["additionalProperties"] is False for t in tools)
            assert all(t.annotations.readOnlyHint == (t.name not in local814.WRITES) for t in tools)

            async def call(tool, ok=True, **args):
                result = await client.call_tool("osas_" + tool, args)
                assert result.isError is (not ok)
                assert json.loads(result.content[0].text) == result.structuredContent
                assert result.structuredContent["ok"] is ok
                return result.structuredContent.get("result")

            assert not (await call("connection"))["enabled"]
            await call("list_projects", False)
            desk.owner(dict(action="enable"))
            assert not (await call("list_projects"))["projects"]
            patch = dict(request_id="patch-stdio", goal="demo")
            assert (await call("prepare_task", **patch))["status"] == "SELECT_REPOSITORY"
            await call("prepare_task", False, **patch, grant_id="forbidden")
            desk.owner(dict(action="rejectPatch", id=patch["request_id"]))
            assert (await call("get_task", request_id=patch["request_id"]))["status"] == "REJECTED"
            for extra in [
                dict(consent=True),
                dict(maxCalls=123),
                dict(repository="/tmp"),
                dict(tool="approve"),
            ]:
                if "tool" in extra:
                    await call("approve", False)
                else:
                    await call("submit_task", False, **TASK, **extra)
            await call("list_projects", False, offset=True)
            assert not m.active and not desk.draft
            request = {k: TASK[k] for k in ("request_id", "goal")}
            draft = await call("submit_task", **request)
            assert draft["status"] == "AWAITING_OWNER" and not m.projects
            assert await call("submit_task", **request) == draft
            await call("submit_task", False, **(request | dict(goal="changed")))
            desk.owner(dict(action="approve", form=TEMPLATE, previous=None, draft=desk.panel()["draft"]))
            pid = m.active
            s = m.projects[pid]
            before = m.view()["project"]
            view = await call("get_project", project_id=pid)
            assert view == await call("submit_task", **request)
            assert s["calls"] == 0 and len(m.projects) == 1
            assert not view["sessions"]["supervisor"]["link"]
            assert all(
                k not in view for k in ("config", "draft", "ticket", "source", "limits", "submission814")
            )
            assert m.view()["project"] == before
            assert TASK["goal"] not in str(view)
            assert (await call("list_projects"))["projects"][0]["project_id"] == pid
            assert (await call("get_sessions", project_id=pid))["sessions"] == view["sessions"]
            await call("pause", False, project_id=pid, revision=True)
            await call("pause", False, project_id=pid, revision=view["revision"] + 1)
            paused = await call("pause", project_id=pid, revision=view["revision"])
            assert paused["status"] == "PAUSED" and paused["can_resume"]
            msg = dict(project_id=pid, request_id="question-0001")
            first = await call("message_supervisor", **msg, text="进度？")
            assert first["status"] == "QUEUED" and await call("get_reply", **msg) == first
            assert await call("message_supervisor", **msg, text="进度？") == first
            assert len(s["inbox"]) == 1 and not m.step()
            await call("message_supervisor", False, **msg, text="new question")
            await call("resume", False, project_id=pid, revision=paused["revision"])
            assert (await call("resume", project_id=pid, revision=s["rev"]))["status"] == "RUNNING"
            m.control(pid, "pause")
            await call("resume", False, project_id=pid, revision=s["rev"])
            desk.owner(dict(action="disable"))
            await call("get_sessions", False, project_id=pid)
            assert s["status"] == "PAUSED" and not s["calls"]

    with local814.Listener(desk) as server:
        server.start()
        try:
            asyncio.run(asyncio.wait_for(session(), 30))
        finally:
            server.shutdown()


def test_single_grant_content_binding_restart_and_race(desk):
    m = desk.manager
    task = TASK | dict(grant_id=grant(desk))
    with ThreadPoolExecutor(max_workers=4) as pool:
        rows = list(pool.map(lambda _: desk.execute("osas_submit_task", task), range(6)))
    assert all(row == rows[0] for row in rows) and len(m.projects) == 1 and not desk.grant
    for invalid in [task | dict(goal="x"), task | dict(request_id="another-id")]:
        with pytest.raises(ValueError):
            desk.execute("osas_submit_task", invalid)
    assert m.projects[m.active]["config"]["maxCalls"] == TEMPLATE["maxCalls"]
    m.control(m.active, "stop")
    restored = project5.Manager(m.root)
    try:
        other = delegate814.Desk(restored)
        assert not other.enabled and not other.manage and not other.grant
        other.owner(dict(action="enable"))
        assert other.execute("osas_submit_task", task)["status"] == "STOPPED"
        assert len(restored.projects) == 1
    finally:
        restored.close()


def test_expiry_revocation_and_no_privilege_escalation(desk):
    for opts in [
        dict(allowMerge=True),
        dict(share=True),
        dict(adopt={}),
        dict(consent=False),
        dict(target="ssh"),
    ]:
        with pytest.raises(ValueError):
            grant(desk, TEMPLATE | opts)
    old = grant(desk)
    with patch("delegate814.time.monotonic", return_value=desk.grant["until"]):
        with pytest.raises(ValueError):
            desk.execute("osas_submit_task", TASK | dict(grant_id=old))
    key = grant(desk)
    desk.owner(dict(action="revoke"))
    with pytest.raises(ValueError):
        desk.execute("osas_submit_task", TASK | dict(grant_id=key))
    assert not desk.manager.projects


def test_worktree_and_supervisor_roundtrip(fresh):  # noqa: F811
    m, repo = fresh
    d = delegate814.Desk(m)
    d.owner(dict(action="enable"))
    c = options(m, repo)
    form = {k: v for k, v in c.items() if k not in ("name", "criteria", "strict", "goal", "source")}
    form["requestMinutes"] = 30
    key = grant(d, form)
    form["maxCalls"] = 4800
    d.execute("osas_submit_task", TASK | dict(goal="return 2", criteria="", grant_id=key))
    s = m.projects[m.active]
    assert s["config"]["maxCalls"] == 26
    driver = Driver()
    drive(m, driver, steps=1)
    pid = m.active
    msg = dict(project_id=pid, request_id="message01")
    assert d.execute("osas_message_supervisor", msg | dict(text="进度？"))["status"] == "QUEUED"

    def agent(*args, **opts):
        ctx = json.loads(args[4].splitlines()[1])
        if ctx["supervisionPhase"] == "MESSAGE":
            assert args[3] == s["sessions"]["supervisor"] and ctx["question"] == "进度？"
            return args[3], json.dumps(dict(tag=ctx["tag"], answer="正在调查"))
        return driver(*args, **opts)

    drive(m, agent)
    result = d.execute("osas_get_project", dict(project_id=pid))
    assert result["decision"] == "execute" and result["needs_owner"] and result["test"] == "PASS"
    assert result["calls"] == result["receipts"] == 14 and not s.get("result")
    assert d.execute("osas_get_reply", msg)["answer"] == "正在调查"
    for role, uid in s["sessions"].items():
        assert result["sessions"][role]["link"] == "codex://threads/" + uid
    assert sum(row["turns"] for row in result["sessions"].values()) == 14
    with pytest.raises(ValueError):
        d.execute("execute", dict(project_id=pid, revision=s["rev"]))
    assert not s["decisions"] and not s.get("result")


def test_worktree_structure_permissions_are_frozen_in_grant(fresh):  # noqa: F811
    m, repo = fresh
    d = delegate814.Desk(m)
    d.owner(dict(action="enable"))
    opts = options(m, repo)
    form = {
        k: v
        for k, v in opts.items()
        if k not in ("name", "criteria", "strict", "goal", "source")
    }
    form.update(allowCreate=True, allowDocs=True, allowMove=True, allowDelete=True)
    grant(d, form)
    summary = d.panel()["grant"]
    assert all(summary[k] is True for k in ("allowCreate", "allowDocs", "allowMove", "allowDelete"))
    assert summary["mode"] == "worktree" and summary["fileLimit"] == 1


def test_browser_grant_and_draft_review(desk):
    m = desk.manager
    server = launch.serve(m)
    d = server.desk
    threading.Thread(target=server.serve_forever, daemon=True).start()
    try:
        with sync_playwright() as pw:
            b = pw.chromium.launch()
            page = b.new_page(viewport={"width": 390, "height": 840})
            page.set_default_timeout(8000)
            errors = []
            page.on("pageerror", lambda e: errors.append(str(e)))
            page.on("dialog", lambda dialog: dialog.accept())
            page.goto("http://" + server.host + "/#" + server.key)
            page.click("#desk814 summary")
            page.click("#toggleMcp")
            expect(page.locator("#mcpState")).to_contain_text("查询")
            page.fill("[name=mainModel]", "demo")
            page.fill("[name=supervisorModel]", "demo")
            page.check("[name=consent]")
            page.click("#grant814")
            expect(page.locator("#mcpState")).to_contain_text("等待下一条")
            page.click("#revokeMcp")
            expect(page.locator("#mcpState")).to_contain_text("查询")
            d.execute("osas_submit_task", TASK | dict(goal="<b>test</b>"))
            expect(page.locator("#draftText")).to_contain_text("<b>test</b>")
            assert not page.locator("#draftText b").count() and not m.active
            page.check("[name=consent]")
            page.click("#grant814")
            expect(page.locator("#target")).to_contain_text("<b>test</b>")
            assert not errors and len(m.projects) == 1 and not m.projects[m.active]["calls"]
            assert page.evaluate("document.documentElement.scrollWidth<=innerWidth")
            b.close()
    finally:
        server.shutdown()
        server.server_close()


def test_browser_structure_permissions_are_visible_and_frozen(fresh):  # noqa: F811
    m, repo = fresh
    server = launch.serve(m)
    d = server.desk
    threading.Thread(target=server.serve_forever, daemon=True).start()
    try:
        with sync_playwright() as pw:
            b = pw.chromium.launch()
            page = b.new_page(viewport={"width": 390, "height": 840})
            page.set_default_timeout(8000)
            errors, dialogs = [], []
            page.on("pageerror", lambda e: errors.append(str(e)))
            page.on("dialog", lambda dialog: (dialogs.append(dialog.message), dialog.accept()))
            page.goto("http://" + server.host + "/#" + server.key)
            expect(page.locator("#health")).to_have_text("本机已连接")
            page.click("#desk814 summary")
            page.click("#toggleMcp")
            expect(page.locator("#mcpState")).to_contain_text("查询")
            page.fill("#repoPath", str(repo))
            page.click("#scanRepo")
            expect(page.locator("#repoInfo")).to_be_visible()
            for selector in ("#createPermit", "#docsPermit", "#movePermit", "#deletePermit"):
                expect(page.locator(selector)).to_be_visible()
            page.fill("[name=mainModel]", "demo")
            page.fill("[name=supervisorModel]", "demo")
            page.check("[name=allowCreate]")
            page.check("[name=allowDocs]")
            page.check("[name=allowMove]")
            page.check("[name=allowDelete]")
            page.check("[name=share]")
            page.check("[name=treeWrite]")
            page.check("[name=consent]")
            expect(page.locator("#summary")).to_contain_text("允许文档")
            expect(page.locator("#summary")).to_contain_text("允许移动")
            expect(page.locator("#summary")).to_contain_text("允许删除")
            page.click("#grant814")
            expect(page.locator("#mcpState")).to_contain_text("等待下一条")
            grant = d.panel()["grant"]
            assert all(grant[k] is True for k in ("allowCreate", "allowDocs", "allowMove", "allowDelete"))
            assert grant["mode"] == "worktree" and "允许文档" in dialogs[-1]
            assert not errors and page.evaluate("document.documentElement.scrollWidth<=innerWidth")
            b.close()
    finally:
        server.shutdown()
        server.server_close()


def test_browser_reusable_delegation(desk):
    m = desk.manager
    server = launch.serve(m)
    d = server.desk
    threading.Thread(target=server.serve_forever, daemon=True).start()
    listener = local814.Listener(d)
    listener.start()
    try:
        with sync_playwright() as pw:
            b = pw.chromium.launch()
            page = b.new_page(viewport={"width": 390, "height": 840})
            page.set_default_timeout(8000)
            errors, dialogs = [], []
            page.on("pageerror", lambda e: errors.append(str(e)))

            def answer(dialog):
                dialogs.append(dialog.message)
                dialog.accept()

            page.on("dialog", answer)
            page.goto("http://" + server.host + "/#" + server.key)
            expect(page.locator("#health")).to_have_text("本机已连接")
            page.click("#desk814 summary")
            page.click("#toggleMcp")
            expect(page.locator("#mcpState")).to_contain_text("查询")

            # Default is one use, with no reusable policy sent to the controller.
            expect(page.locator("#reusePermit814")).to_be_visible()
            assert not page.locator("#reuse814").is_checked()
            expect(page.locator("#reuseFields814")).to_be_hidden()
            assert page.locator("#reuseUses814").get_attribute("min") == "2"
            assert page.locator("#reuseUses814").get_attribute("max") == "10"
            assert page.locator("#reuseHours814").get_attribute("min") == "1"
            assert page.locator("#reuseHours814").get_attribute("max") == "168"

            page.fill("[name=mainModel]", "demo")
            page.fill("[name=supervisorModel]", "demo")
            page.check("[name=consent]")
            page.click("#grant814")
            expect(page.locator("#mcpState")).to_contain_text("剩余 1/1")
            expect(page.locator("#mcpNote")).to_contain_text("一次性委托已冻结")
            expect(page.locator("#mcpNote")).to_contain_text("冻结范围：仅文本")
            grant = d.panel()["grant"]
            now = m.view()["serverTime"]
            assert (grant["uses"], grant["remaining"]) == (1, 1)
            assert grant["totalCalls"] == grant["maxCalls"]
            assert grant["latestStart"] == grant["expiresAt"]
            assert 590 <= grant["expiresAt"] - now <= 610
            assert "默认单次" in dialogs[-1] and "冻结范围：仅文本" in dialogs[-1]
            assert not m.projects and m.active is None

            page.click("#revokeMcp")
            expect(page.locator("#mcpState")).to_contain_text("查询")
            expect(page.locator("#revokeMcp")).to_be_hidden()
            assert d.panel()["grant"] is None
            assert "撤销" in dialogs[-1]
            assert not page.locator("#reuse814").is_checked()

            # Pending drafts remain one-use until the owner rejects or approves them.
            d.execute("osas_submit_task", TASK)
            expect(page.locator("#draftText")).to_contain_text(TASK["goal"])
            expect(page.locator("#reusePermit814")).to_be_hidden()
            page.click("#reject814")
            expect(page.locator("#draft814")).to_be_hidden()
            expect(page.locator("#reusePermit814")).to_be_visible()

            # Explicit opt-in reveals the frozen policy, and invalid bounds fail closed.
            page.check("#reuse814")
            expect(page.locator("#reuseFields814")).to_be_visible()
            page.fill("#reuseUses814", "11")
            page.fill("#reuseHours814", "24")
            page.check("[name=consent]")
            page.click("#grant814")
            expect(page.locator("#error")).to_contain_text("2–10")
            assert d.panel()["grant"] is None and not m.projects and m.active is None

            page.fill("#reuseUses814", "3")
            page.fill("#reuseHours814", "169")
            page.check("[name=consent]")
            page.click("#grant814")
            expect(page.locator("#error")).to_contain_text("1–168")
            assert d.panel()["grant"] is None and not m.projects and m.active is None

            page.fill("#reuseHours814", "24")
            page.check("[name=consent]")
            max_calls = int(page.input_value("[name=maxCalls]"))
            minutes = int(page.input_value("[name=minutes]"))
            expect(page.locator("#reuseNote814")).to_contain_text(f"总请求预算 {3 * max_calls} 次")
            expect(page.locator("#reuseNote814")).to_contain_text("初始剩余 3/3 次")
            page.click("#grant814")
            expect(page.locator("#mcpState")).to_contain_text("剩余 3/3")
            expect(page.locator("#mcpNote")).to_contain_text("复用委托已冻结")
            expect(page.locator("#mcpNote")).to_contain_text("冻结范围：仅文本")
            expect(page.locator("#mcpNote")).to_contain_text(f"总预算 {3 * max_calls} 次")
            expect(page.locator("#mcpNote")).to_contain_text("最晚")
            expect(page.locator("#revokeMcp")).to_contain_text("剩余 3 次")
            grant = d.panel()["grant"]
            now = m.view()["serverTime"]
            assert (grant["uses"], grant["remaining"], grant["totalCalls"]) == (3, 3, 3 * max_calls)
            assert grant["mode"] == "text" and grant["minutes"] == minutes
            assert 86300 <= grant["expiresAt"] - now <= 86410
            assert grant["latestStart"] == grant["expiresAt"] - minutes * 60
            assert "复用委托：冻结 3 次" in dialogs[-1]
            assert f"总请求预算 {3 * max_calls} 次" in dialogs[-1]
            assert "有效期 24 小时" in dialogs[-1] and "初始剩余 3 次" in dialogs[-1]
            assert not m.projects and m.active is None

            # Starting the first project consumes one use; the panel must show the
            # running delegation, not "waiting for the next task", and MCP must agree.
            first = d.execute("osas_submit_task", TASK | dict(grant_id=grant["grant_id"]))
            assert first["status"] == "RUNNING" and first["project_id"] == m.active
            expect(page.locator("#mcpState")).to_contain_text("已委托当前项目")
            expect(page.locator("#mcpState")).to_contain_text("剩余 2/3")
            expect(page.locator("#mcpState")).not_to_contain_text("等待下一条")
            expect(page.locator("#mcpNote")).to_contain_text("当前项目已委托 · 剩余 2/3")
            expect(page.locator("#revokeMcp")).to_contain_text("剩余 2 次")
            assert d.panel()["grant"]["remaining"] == 2 and d.manage == first["project_id"]
            connection = local814.call(m.root, "osas_connection", {})["result"]
            assert connection["active"] == first["project_id"]
            assert connection["grant"]["remaining"] == 2
            assert not m.projects[first["project_id"]]["calls"]

            page.click("#revokeMcp")
            expect(page.locator("#mcpState")).to_contain_text("查询")
            expect(page.locator("#reuse814")).not_to_be_checked()
            expect(page.locator("#reuseFields814")).to_be_hidden()
            assert d.panel()["grant"] is None and len(m.projects) == 1
            assert m.projects[m.active]["status"] == "RUNNING" and m.active == first["project_id"]
            assert not errors and page.evaluate("document.documentElement.scrollWidth<=innerWidth")
            b.close()
    finally:
        listener.shutdown()
        listener.server_close()
        server.shutdown()
        server.server_close()


def test_cross_project_or_changed_repository_never_launched(fresh):  # noqa: F811
    m, repo = fresh
    d = delegate814.Desk(m)
    d.owner(dict(action="enable"))
    opts = options(m, repo)
    form = {k: v for k, v in opts.items() if k not in ("name", "criteria", "strict", "goal", "source")}
    first = grant(d, form)
    m.select_repo(str(repo))
    with pytest.raises(ValueError):
        d.execute("osas_submit_task", TASK | dict(grant_id=first))
    second = grant(d, form | dict(repository=dict(token=m.selected_repo[0], limit=1)))
    (repo / "demo/value.py").write_text("value = 42\n")
    with pytest.raises(ValueError):
        d.execute("osas_submit_task", TASK | dict(grant_id=second))
    assert not d.grant and not m.projects and not list(m.root.glob("job-*"))


def test_no_owner_bypass_or_cross_account(desk, tmp_path):
    m = desk.manager
    with local814.Listener(desk) as listener:
        listener.start()
        try:
            for tool in [
                "control",
                "approve",
                "osas_execute",
                "osas_merge",
                "osas_stop",
                "osas_configure",
                "exit",
            ]:
                with pytest.raises(ValueError):
                    local814.call(m.root, tool, {})
            with patch("local814.owned", return_value=False), pytest.raises(PermissionError):
                local814.call(m.root, "osas_connection", {})
            symlink = tmp_path / "alias"
            symlink.symlink_to(m.root)
            with pytest.raises(ValueError):
                local814.address(symlink)
            assert not desk.draft and not m.projects
        finally:
            listener.shutdown()


def test_transport_handles_concurrent_calls(desk):
    m = desk.manager
    with local814.Listener(desk) as listener:
        listener.start()
        try:
            with ThreadPoolExecutor(max_workers=32) as pool:
                rows = list(pool.map(
                    lambda _: local814.call(m.root, "osas_connection", {})["result"]["enabled"],
                    range(64),
                ))
            assert rows == [True] * 64
        finally:
            listener.shutdown()


def test_guarded_start_over_real_transport(desk):
    key = grant(desk)
    m = desk.manager
    with local814.Listener(desk) as server:
        server.start()
        try:
            task = TASK | dict(grant_id=key)
            out = local814.call(m.root, "osas_submit_task", task)
            assert out["ok"] and out["result"]["project_id"] == m.active
            assert local814.call(m.root, "osas_submit_task", task) == out
            assert local814.call(m.root, "osas_submit_task", task | dict(goal="changed"))["ok"] is False
            assert not local814.call(m.root, "osas_connection", {})["result"]["grant"]
            assert len(m.projects) == 1 and not m.projects[m.active]["calls"]
        finally:
            server.shutdown()
