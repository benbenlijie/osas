"""Local patch proposals with simulated roles and actual isolated validation."""

from pathlib import Path

import pytest

import catalog812
import delegate814
import local814
import project5
import targets6
from test_intake86 import fresh, Driver  # noqa: F401
from test_supervision81 import drive


TASK = dict(request_id="patch-demo", goal="return 2", criteria="return 2")
RID = dict(request_id=TASK["request_id"])


@pytest.fixture
def proposals(fresh, monkeypatch, request):
    m, repo = fresh
    monkeypatch.setattr(catalog812, "discover", lambda _: dict(models=["gpt-demo"]))
    d = delegate814.Desk(m)
    d.owner(dict(action="enable"))
    task = TASK | (dict(budget="short") if getattr(request, "param", None) == "short" else {})
    assert d.execute("osas_prepare_task", task)["status"] == "SELECT_REPOSITORY"
    m.select_repo(str(repo))
    card = d.panel()["patch"]
    assert card["pin"] and not m.projects
    return d, repo, dict(action="startPatch", id=card["id"], pin=card["pin"])


def test_patch_ready_without_acceptance(proposals):
    d, repo, approval = proposals
    m = d.manager
    assert d.execute("osas_prepare_task", TASK)["status"] == "AWAITING_OWNER"
    d.owner(approval)
    assert d.execute("osas_get_task", RID)["calls"] == 0
    with pytest.raises(ValueError):
        d.owner(approval)
    s = drive(m, Driver())
    assert s["status"] == "PATCH_READY", (s["notice"], s["events"][-3:])
    assert not s["ticket"] and not any(e["kind"] == "owner" for e in s["events"])
    assert (repo / "demo/value.py").read_text() == "value = 1\n"
    result = d.execute("osas_get_task", RID)
    assert result["verification"] == dict(test_runs=1, failed_runs=0, owner_feedback=0)
    assert result["test"] == "PASS" and not result["owner_accepted"] and not result["applied"]
    assert (m.root / result["artifact"]).read_text() == s["preview"]
    assert result == d.execute("osas_prepare_task", TASK)
    assert not m.step()
    m.close()
    loaded = project5.Manager(m.root)
    try:
        other = delegate814.Desk(loaded)
        other.owner(dict(action="enable"))
        assert other.execute("osas_get_task", RID) == result
    finally:
        loaded.close()


def test_stale_card_and_cross_mode_rejected(proposals):
    d, repo, approval = proposals
    for key in ("grant_id", "repository", "allowMerge", "maxCalls"):
        with pytest.raises(ValueError):
            local814.arguments("osas_prepare_task", TASK | {key: "extra"})
    with pytest.raises(ValueError):
        d.owner(approval | dict(pin="0" * 64))
    with pytest.raises(ValueError):
        d.execute("osas_prepare_task", TASK | dict(goal="other"))
    with pytest.raises(ValueError):
        d.execute("osas_submit_task", TASK | dict(grant_id=""))
    d.manager.select_repo(str(repo))
    with pytest.raises(ValueError):
        d.owner(approval)
    assert not d.manager.projects and d.execute("osas_get_task", RID)["status"] == "EXPIRED"


@pytest.mark.parametrize("action,status", [("rejectPatch", "REJECTED"), ("revisePatch", "REVISION_REQUESTED")])
def test_closed_card_is_not_replayed(proposals, action, status):
    d, _, approval = proposals
    d.owner(approval | dict(action=action))
    assert d.execute("osas_prepare_task", TASK)["status"] == status
    assert not d.manager.projects


def test_change_only_pauses(proposals):
    d, _, approval = proposals
    d.owner(approval)
    m = d.manager
    seal = m.projects[m.active]["seal"]
    args = RID | dict(reason="more files")
    assert d.execute("osas_request_change", args)["status"] == "PAUSED"
    assert not m.step() and seal == m.projects[m.active]["seal"]
    assert not d.execute("osas_get_project", dict(project_id=m.active))["can_resume"]


@pytest.mark.parametrize("failure", ["unknown", "stale", "expired", "baseline"])
def test_no_retry_or_delivery_on_uncertain_export(proposals, failure, monkeypatch):
    d, repo, approval = proposals
    d.owner(approval)
    m = d.manager
    driver = Driver()
    s = m.projects[m.active]
    for _ in range(30):
        if s.get("patchGate"):
            break
        drive(m, driver, steps=1)
    assert s.get("patchGate")
    if failure == "unknown":
        export = targets6.export_patch

        def lost(*args):
            export(*args)
            raise OSError

        monkeypatch.setattr(targets6, "export_patch", lost)
    elif failure == "expired":
        s["patchGate"]["expiresAt"] = 0
    elif failure == "baseline":
        (repo / "other.py").write_text("changed = 1\n")
    else:
        s["testReceipt"]["status"] = "FAIL"
    assert m.step() and s["status"] == "RECONCILE"
    assert not m.step()
    status = d.execute("osas_get_task", RID)
    assert "artifact" not in status and "verification" not in status
    assert targets6.patch_file(m.root, s).exists() == (failure == "unknown")


@pytest.mark.parametrize("amend", [False, True])
def test_browser_one_click_patch(fresh, monkeypatch, amend):
    import asyncio
    import hashlib
    import sys
    import threading
    import engines5
    from mcp import ClientSession, StdioServerParameters
    from mcp.client.stdio import stdio_client
    from playwright.async_api import async_playwright, expect
    import launch

    m, repo = fresh
    monkeypatch.setattr(catalog812, "discover", lambda _: dict(models=["gpt-demo"], source="test"))
    server = launch.serve(m)
    listener = local814.Listener(server.desk)
    params = StdioServerParameters(
        command=sys.executable,
        args=["-IB", str(Path(__file__).with_name("osas_mcp.py").resolve()), "--state", str(m.root)],
    )

    async def scenario():
        async with stdio_client(params) as streams, ClientSession(*streams) as client, async_playwright() as pw:
            await client.initialize()
            browser = await pw.chromium.launch()
            page = await browser.new_page(viewport={"width": 390, "height": 844})
            page.set_default_timeout(10000)
            errors = []
            page.on("pageerror", lambda e: errors.append(str(e)))
            await page.goto("http://" + server.host + "/#" + server.key)
            await page.click("#desk814 summary")
            page.once("dialog", lambda dialog: dialog.accept() if "同一系统账号" in dialog.message else dialog.dismiss())
            await page.click("#toggleMcp")
            await expect(page.locator("#mcpState")).to_contain_text("查询")

            async def unexpected_dialog(dialog):
                errors.append(dialog.message)
                await dialog.dismiss()

            page.on("dialog", unexpected_dialog)
            prepared = await client.call_tool("osas_prepare_task", TASK)
            assert prepared.structuredContent["result"]["status"] == "SELECT_REPOSITORY"
            await expect(page.locator("#patchGoal")).to_contain_text("return 2")
            await page.fill("#repoPath", str(repo))
            await page.click("#scanRepo")
            await expect(page.locator("#planSummary")).to_contain_text("80 次")
            assert await page.evaluate("document.documentElement.scrollWidth<=innerWidth")
            await page.click("#startPatch")
            await expect(page.locator("#target")).to_contain_text("return 2")
            assert not m.projects[m.active]["calls"]
            if amend:
                view = (await client.call_tool("osas_get_task", RID)).structuredContent["result"]
                args = RID | dict(field="minutes", add=5, base_revision=view["revision"], reason="More time")
                assert not (await client.call_tool("osas_request_change", args)).isError
                await expect(page.locator("#changeDiff")).to_contain_text("60 → 65")
                assert await page.evaluate("document.documentElement.scrollWidth<=innerWidth")
                await page.click("#approveChange")
                await expect(page.locator("#exceptionQueue")).to_be_hidden()
                assert m.projects[m.active]["amendments"][0]["after"]["minutes"] == 65
            monkeypatch.setattr(engines5, "turn", Driver())
            m.run()
            await expect(page.locator("#patchHeading")).to_contain_text("未应用")
            result = (await client.call_tool("osas_get_task", RID)).structuredContent["result"]
            await expect(page.locator("#patchReceipt")).to_contain_text("独立复测 1 次，失败 0 次，最终通过")
            assert result["verification"] == dict(test_runs=1, failed_runs=0, owner_feedback=0)
            assert result["status"] == "PATCH_READY" and not result["applied"] and not result["owner_accepted"]
            async with page.expect_download() as download:
                await page.click("#getPatch")
            item = await download.value
            data = (await item.path()).read_bytes()
            assert data.decode() == m.projects[m.active]["preview"]
            assert hashlib.sha256(data).hexdigest() == result["sha256"]
            assert not errors
            await browser.close()

    listener.start()
    threading.Thread(target=server.serve_forever, daemon=True).start()
    try:
        asyncio.run(scenario())
    finally:
        listener.shutdown()
        listener.server_close()
        server.shutdown()
        server.server_close()


@pytest.mark.parametrize("proposals", ["standard", "short"], indirect=True)
def test_outside_selected_files_never_exported(proposals):
    d, _, approval = proposals
    d.owner(approval)
    s = drive(d.manager, Driver("outside"))
    assert s["status"] == "RECONCILE"
    assert (Path(s["treeLocation"]) / "other.py").read_text() == "value = 0\n"
    assert not targets6.patch_file(d.manager.root, s).exists()


@pytest.mark.parametrize("proposals", ["short"], indirect=True)
def test_short_review_missing_evidence_never_exports(proposals):
    import json

    class MissingEvidence(Driver):
        def __call__(self, *args, **kwargs):
            sid, raw = super().__call__(*args, **kwargs)
            obj = json.loads(raw)
            if self.calls[-1]["supervisionPhase"] == "REVIEW":
                assert self.calls[-1]["verifiedDiff"] and self.calls[-1]["toolReceipts"]
                del obj["evidence"]
            return sid, json.dumps(obj)

    d, _, approval = proposals
    d.owner(approval)
    m = d.manager
    s = drive(m, MissingEvidence())
    assert s["status"] == "RECONCILE" and s["testReceipt"]["status"] == "PASS"
    assert not m.step() and not targets6.patch_file(m.root, s).exists()


def test_owner_pause_before_export_is_respected(proposals):
    d, _, approval = proposals
    d.owner(approval)
    m = d.manager
    driver = Driver()
    s = m.projects[m.active]
    for _ in range(30):
        if s.get("patchGate"):
            break
        drive(m, driver, steps=1)
    assert s.get("patchGate")
    m.control(m.active, "pause")
    assert not m.step() and not targets6.patch_file(m.root, s).exists()
    m.control(m.active, "stop")
    assert not m.step() and not targets6.patch_file(m.root, s).exists()


def test_preflight_and_start_recheck(fresh, monkeypatch):
    m, repo = fresh
    d = delegate814.Desk(m)
    d.owner(dict(action="enable"))
    monkeypatch.setattr(catalog812, "discover", lambda _: dict(models=[]))
    m.select_repo(str(repo))
    assert d.execute("osas_prepare_task", TASK)["status"] == "PREFLIGHT_BLOCKED"
    assert not m.projects and not d.panel()["patch"]["pin"]


def test_dirty_repository_invalidates_start(proposals):
    d, repo, approval = proposals
    (repo / "other.py").write_text("value = 4\n")
    with pytest.raises(ValueError):
        d.owner(approval)
    assert not d.manager.projects
    with pytest.raises(ValueError):
        d.owner(approval)


def test_failure_is_redacted_read_only_and_never_retried(proposals, monkeypatch):
    import engines5

    d, _, approval = proposals
    d.owner(approval)
    m = d.manager
    calls = []

    def failed(*args, **kwargs):
        calls.append(1)
        raise engines5.CliFailure("CLI_EXIT", "process", exitCode=1, outputBytes=123,
                                  lastEvent="turn.failed", hint="RATE_LIMIT")

    monkeypatch.setattr(engines5, "turn", failed)
    assert m.step() and not m.step()
    status = d.execute("osas_get_task", RID)
    assert status["failure"] == dict(stage="process", code="CLI_EXIT", hint="RATE_LIMIT")
    assert status["retry_allowed"] is False and status["status"] == "RECONCILE"
    state = m.folder(m.projects[m.active]) / "state.json"
    before = state.read_bytes()
    report = m.inspect_job(m.active)
    assert any(row["title"] == "CLI 诊断" and "输出字节 123" in row["value"] for row in report["rows"])
    assert before == state.read_bytes()
    assert status == d.execute("osas_prepare_task", TASK) and calls == [1]


@pytest.mark.parametrize("proposals", ["standard", "short"], indirect=True)
def test_interrupted_main_ready_is_not_redispatched_after_restart(proposals):
    class Interrupted(Driver):
        def __call__(self, folder, *args, **kwargs):
            if folder.name == "main":
                raise KeyboardInterrupt
            return super().__call__(folder, *args, **kwargs)

    d, _, approval = proposals
    d.owner(approval)
    m = d.manager
    with pytest.raises(KeyboardInterrupt):
        drive(m, Interrupted())
    original = m.projects[m.active]
    assert original["pending"]["phase"] == "READY" and "main" not in original["sessions"]
    assert original["calls"] == len(original["receipts"]) + 1
    m.close()
    restored = project5.Manager(m.root)
    try:
        desk = delegate814.Desk(restored)
        desk.owner(dict(action="enable"))
        status = desk.execute("osas_get_task", RID)
        assert status["status"] == "RECONCILE" and status["retry_allowed"] is False
        assert status["needs_owner"] and "artifact" not in status and "verification" not in status
        task = {k: v for k, v in original["ownerPlan"]["task"].items() if k != "grant_id"}
        assert not restored.step() and status == desk.execute("osas_prepare_task", task)
        assert restored.projects[restored.active]["pending"] == original["pending"]
        assert restored.projects[restored.active]["config"] == original["config"]
        assert status["calls"] == original["calls"]
    finally:
        restored.close()


def test_readonly_main_question_resumes_with_same_scope(proposals):
    import json

    class Question(Driver):
        def __call__(self, *args, **kwargs):
            sid, raw = super().__call__(*args, **kwargs)
            ctx = self.calls[-1]
            phase = ctx["supervisionPhase"]
            reply = json.loads(raw)
            if phase in ("GOAL", "SURVEY", "PLAN", "REVIEW") and "candidateMode" in ctx:
                assert "executor=main" in ctx["roleBoundary"] and "不生成代码" in ctx["roleBoundary"]
            if phase == "WORK":
                assert kwargs["tree_mode"] and "CLI 保持只读" in args[4]
                assert "你已在专属 Git worktree" not in args[4]
                assert args[0] == m.folder(m.projects[m.active]) / "main"
                assert "controllerTools" not in ctx and "tools" not in reply
                if not ctx["decisions"]:
                    return sid, json.dumps(dict(tag=reply["tag"], ask="CLI is read-only"))
            if phase == "GOAL" and len(ctx["decisions"]) == 1:
                reply.update(verdict="DRIFT", evidence="Unclear responsibility", action="Clarify roles")
            if phase == "PLAN" and ctx["failedMethods"]:
                if not ctx["decisions"]:
                    return sid, json.dumps(dict(tag=reply["tag"], ask="Confirm the controller scope"))
                reply["order"]["method"] = "structured"
            return sid, json.dumps(reply)

    d, repo, approval = proposals
    d.owner(approval)
    m = d.manager
    driver = Question()
    first = drive(m, driver)
    assert first["status"] == "OWNER" and first["ticket"]["kind"] == "question"
    assert not first["pending"] and not first.get("activeTools") and not first["draft"]
    assert not m.step() and not targets6.patch_file(m.root, first).exists()
    m.control(m.active, "feedback", first["ticket"]["id"], "Keep the original scope and CLI read-only.")
    drift = drive(m, driver)
    assert drift["status"] == "OWNER" and drift["ticket"]["kind"] == "drift"
    assert not m.step() and not targets6.patch_file(m.root, drift).exists()
    with pytest.raises(ValueError):
        m.control(m.active, "feedback", first["ticket"]["id"], "stale")
    m.control(m.active, "feedback", drift["ticket"]["id"], "Main authors changes, controller validates.")
    final = drive(m, driver)
    assert final["status"] == "PATCH_READY" and len(final["decisions"]) == 2
    assert d.execute("osas_get_task", RID)["verification"] == dict(test_runs=1, failed_runs=0, owner_feedback=2)
    assert final["sessions"] == first["sessions"] and final["seal"] == first["seal"]
    assert final["deadline"] == first["deadline"] and final["calls"] > first["calls"]
    assert (repo / "demo/value.py").read_text() == "value = 1\n"


@pytest.mark.parametrize("case", [
    "stale", "duplicate", "extra", "ambiguous", "unchanged", "empty", "invalid-syntax",
    "invalid-disclosure", "worked", "tools", "unselected", "damaged",
])
def test_candidate_rejected_before_dispatch(case):
    import json
    from job6 import sha

    original = {"a.py": "a = 1\n", "b.py": "b = 22\n"}
    target = dict(files={k: sha(v.encode()) for k, v in original.items()})
    s = dict(config=dict(original=original, target=target), draft=None, review={}, assignment=None)
    first = dict(path="a.py", old="1", new="3")
    second = dict(path="b.py", old="22", new="4")
    obj = dict(tag="current", candidate=[first, second], disclosure=dict(facts=[], unknowns=[]))
    if case == "stale":
        obj["tag"] = "old"
    elif case == "duplicate":
        obj["candidate"][1] = first
    elif case == "extra":
        second["command"] = "test"
    elif case == "ambiguous":
        second["old"] = "2"
    elif case == "unchanged":
        second["new"] = "22"
    elif case == "empty":
        obj["candidate"] = []
    elif case == "invalid-syntax":
        second["new"] = "("
    elif case == "invalid-disclosure":
        obj["disclosure"] = {}
    elif case == "worked":
        obj = dict(tag="current", worked=True)
    elif case == "tools":
        obj = dict(tag="current", tools=[dict(tool="run_tests")])
    elif case == "unselected":
        second["path"] = "test.py"
    elif case == "damaged":
        second["new"] = "'\ufffd'"
    with pytest.raises(ValueError):
        project5.candidate_batch(s, json.dumps(obj), "current")
    assert original == {"a.py": "a = 1\n", "b.py": "b = 22\n"}


def test_candidate_readback_must_match_authored_text(proposals, monkeypatch):
    import agent8

    run = agent8.run_tools

    async def divergent(tree, folder, target, tag, batch):
        # Simulate a valid tool chain for a different, still passing implementation.
        altered = [dict(op, new="1 + 1") if op["tool"] == "replace_source" else op for op in batch]
        return await run(tree, folder, target, tag, altered)

    monkeypatch.setattr(agent8, "run_tools", divergent)
    d, _, approval = proposals
    d.owner(approval)
    s = drive(d.manager, Driver())
    assert (Path(s["treeLocation"]) / "demo/value.py").read_text() == "value = 1 + 1\n"
    assert s["status"] == "RECONCILE" and not s["draft"]
    assert not d.manager.step() and not targets6.patch_file(d.manager.root, s).exists()


def test_candidate_failed_fixed_test_cannot_export(proposals):
    import json

    class Incorrect(Driver):
        def __call__(self, *args, **kwargs):
            sid, raw = super().__call__(*args, **kwargs)
            reply = json.loads(raw)
            if "candidate" in reply:
                reply["candidate"][0]["new"] = "3"
                return sid, json.dumps(reply)
            return sid, raw

    d, _, approval = proposals
    d.owner(approval)
    m, driver = d.manager, Incorrect()
    for _ in range(20):
        drive(m, driver, steps=1)
        s = m.projects[m.active]
        if s.get("testReceipt"):
            break
    assert s["testReceipt"]["status"] == s["workLog"][-1][-1]["status"] == "FAIL"
    assert s["testReceipt"]["draftSha"] == s["workLog"][-1][-1]["draftSha"]
    assert not s.get("patchGate") and not targets6.patch_file(m.root, s).exists()


@pytest.mark.parametrize("proposals,refuse_rework,extend", [
    ("standard", False, False), ("standard", True, False), ("standard", False, True),
    ("short", False, False), ("short", True, False),
], indirect=["proposals"])
def test_multifile_failed_candidate_reworked_from_readback(proposals, refuse_rework, extend):
    """The second candidate changes one file and preserves the other file's first edit."""
    import json

    class Rework(Driver):
        def __call__(self, folder, engine, model, sid, text, *args, **kwargs):
            ctx = json.loads(text.splitlines()[1])
            phase = ctx["supervisionPhase"]
            if phase == "REVIEW" and ctx["isolatedTests"]["status"] == "FAIL":
                assert sid == self.sessions["supervisor"]
                tag = text.rsplit('"tag":"', 1)[1].split('"')[0]
                return sid, json.dumps(dict(tag=tag, dispositions={}, checks=dict(
                    AC01=dict(verdict="REVISE", quote="", reason="Expected 2 in demo/value.py")
                )))
            uid, raw = super().__call__(folder, engine, model, sid, text, *args, **kwargs)
            reply = json.loads(raw)
            if phase == "DISCOVER":
                if "inspect" in reply:
                    reply["inspect"].append("other.py")
                else:
                    reply["scope"]["edits"].append("other.py")
                    reply["scope"]["quotes"]["other.py"] = "value = 0"
            elif phase == "PLAN" and ctx["failedMethods"]:
                reply["order"]["method"] = "correct"
            elif phase == "ACK" and ctx["isolatedTests"] and refuse_rework:
                assert ctx["isolatedTests"]["status"] == "FAIL"
                reply = dict(tag=reply["tag"], ask="Cannot accept this repair")
            elif phase == "WORK":
                if ctx["isolatedTests"] is None:
                    reply["candidate"][0]["new"] = "3"
                    reply["candidate"].append(dict(path="other.py", old="0", new="2"))
                else:
                    assert ctx["isolatedTests"]["status"] == "FAIL"
                    assert ctx["editable"] == {"demo/value.py": "value = 3\n", "other.py": "value = 2\n"}
                    reply["candidate"][0]["old"] = "3"
            elif phase == "REVIEW":
                reply["evidence"]["other.py"] = "value = 2"
            return uid, json.dumps(reply)

    d, repo, approval = proposals
    if extend:
        d.owner(approval | dict(action="rejectPatch"))
        task = TASK | dict(request_id="rework-budget", call_limit=13)
        d.execute("osas_prepare_task", task)
        card = d.panel()["patch"]
        approval = dict(action="startPatch", id=card["id"], pin=card["pin"])
    d.owner(approval)
    m = d.manager
    driver = Rework()
    view = drive(m, driver)
    if extend:
        assert view["status"] == "OWNER" and view["ticket"]["kind"] == "budget"
        assert view["calls"] == len(view["receipts"]) == 13 and not m.step()
        receipts = view["receipts"]
        d.execute("osas_request_change", dict(request_id=task["request_id"], base_revision=view["rev"],
                                              field="calls", add=5, reason="Finish review"))
        d.owner(dict(action="approveChange", id=m.active, pin=d.panel()["change"]["pin"]))
        view = drive(m, driver)
        assert view["status"] == "PATCH_READY" and 13 < view["calls"] <= 18
        assert view["receipts"][:13] == receipts
        assert [r["status"] for r in view["testHistory"]] == ["FAIL", "PASS"]
        return
    if refuse_rework:
        s = m.projects[m.active]
        assert view["status"] == "OWNER" and view["ticket"]["kind"] == "question"
        assert s["receipts"][-1]["phase"] == "ACK" and not s["pending"]
        assert len(s["workLog"]) == 1 and s["testReceipt"]["status"] == "FAIL"
        assert not m.step() and not targets6.patch_file(m.root, s).exists()
        status = d.execute("osas_get_task", RID)
        assert status["needs_owner"] and "verification" not in status and "artifact" not in status
        return
    assert view["status"] == "PATCH_READY", (view["notice"], view["events"][-3:])
    s = m.projects[m.active]
    assert [r["status"] for r in s["testHistory"]] == ["FAIL", "PASS"]
    assert [batch[-1]["draftSha"] for batch in s["workLog"]] == [r["draftSha"] for r in s["testHistory"]]
    assert s["draft"] == {"demo/value.py": "value = 2\n", "other.py": "value = 2\n"}
    assert not s["decisions"] and not any(e["kind"] == "owner" for e in s["events"])
    assert (repo / "other.py").read_text() == "value = 0\n"
    result = d.execute("osas_get_task", RID)
    assert result["changed_files"] == 2
    assert result["verification"] == dict(test_runs=2, failed_runs=1, owner_feedback=0)


def reopen(desk):
    desk.manager.close()
    return delegate814.Desk(project5.Manager(desk.manager.root))


def test_restart_refreezes_pending_plan_without_extending_window(proposals):
    d, repo, approval = proposals
    original = d.panel()["patch"]
    restored = reopen(d)
    assert not restored.enabled and not restored.manager.selected_repo
    assert not restored.panel()["patch"]
    assert not restored.execute("osas_connection", {})["waiting"]
    with pytest.raises(ValueError):
        restored.execute("osas_get_task", RID)
    card = restored.owner(dict(action="enable"))["patch"]
    assert card["pin"] != original["pin"] and card["plan"]["path"] == str(repo)
    assert card["plan"]["expires"] == original["plan"]["expires"]
    assert restored.execute("osas_connection", {})["waiting"] == TASK["request_id"]
    assert not restored.manager.projects
    with pytest.raises(ValueError):
        restored.owner(approval)
    restored.owner(approval | dict(pin=card["pin"]))
    status = restored.execute("osas_get_task", RID)
    assert status["calls"] == 0 and status["status"] == "RUNNING"
    again = reopen(restored)
    assert not again.owner(dict(action="enable"))["patch"]
    assert again.execute("osas_prepare_task", TASK)["project_id"] == status["project_id"]
    assert len(again.manager.projects) == 1
    again.manager.close()


@pytest.mark.parametrize("action,status", [
    ("rejectPatch", "REJECTED"), ("revisePatch", "REVISION_REQUESTED"), ("disable", "CANCELLED"),
])
def test_restart_preserves_closed_task_ids(proposals, action, status):
    d, _, approval = proposals
    d.owner(approval | dict(action=action, revision_reason="scope"))
    other = reopen(d)
    other.owner(dict(action="enable"))
    assert other.execute("osas_prepare_task", TASK)["status"] == status
    if action == "revisePatch":
        assert other.execute("osas_get_task", RID)["revision_reason"] == "scope"
    with pytest.raises(ValueError):
        other.execute("osas_prepare_task", TASK | dict(goal="another goal"))
    with pytest.raises(ValueError):
        other.execute("osas_submit_task", TASK | dict(grant_id=""))
    assert not other.manager.projects
    other.manager.close()


def test_restart_before_selection_preserves_task(fresh):
    m, _ = fresh
    d = delegate814.Desk(m)
    d.owner(dict(action="enable"))
    d.execute("osas_prepare_task", TASK)
    other = reopen(d)
    other.owner(dict(action="enable"))
    assert other.execute("osas_get_task", RID)["status"] == "SELECT_REPOSITORY"
    assert other.panel()["patch"]["task"]["goal"] == TASK["goal"]
    other.manager.close()


@pytest.mark.parametrize("change", ["repo", "model", "expired", "backwards"])
def test_restart_changed_plan_cannot_start(proposals, change, monkeypatch):
    d, repo, approval = proposals
    issued = d.panel()["patch"]["plan"]["issued"]
    if change == "repo":
        (repo / "other.py").write_text("changed = True\n")
    elif change == "model":
        monkeypatch.setattr(catalog812, "discover", lambda _: dict(models=["gpt-other"]))
    else:
        monkeypatch.setattr("patchtask.time.time", lambda: issued + (601 if change == "expired" else -1))
    other = reopen(d)
    assert not other.owner(dict(action="enable"))["patch"]
    assert other.execute("osas_get_task", RID)["status"] == "EXPIRED"
    with pytest.raises(ValueError):
        other.owner(approval)
    assert not other.manager.projects
    other.manager.close()


def test_restart_after_unconfirmed_start_never_retries(proposals, monkeypatch):
    d, _, approval = proposals
    def crash(*a, **kw):
        raise KeyboardInterrupt
    monkeypatch.setattr(d.manager, "start", crash)
    with pytest.raises(KeyboardInterrupt):
        d.owner(approval)
    other = reopen(d)
    other.owner(dict(action="enable"))
    status = other.execute("osas_prepare_task", TASK)
    assert status["status"] == "START_UNCONFIRMED" and status["retry_allowed"] is False
    assert not other.manager.projects
    other.manager.close()


def test_decision_storage_fails_before_dispatch(proposals, monkeypatch):
    d, _, approval = proposals
    def failed(*args):
        raise OSError("disk full")
    monkeypatch.setattr(project5, "atomic", failed)
    with pytest.raises(OSError):
        d.owner(approval)
    assert d.manager.broken and not d.manager.projects
    with pytest.raises(ValueError):
        d.owner(approval)


def test_private_history_drops_body_and_rejects_corruption(proposals):
    d, repo, approval = proposals
    file = d.manager.root / "patch-tasks.json"
    assert file.stat().st_mode & 0o777 == 0o600
    d.owner(approval | dict(action="rejectPatch"))
    data = file.read_text()
    assert TASK["goal"] not in data and str(repo) not in data
    file.write_text(data.replace("REJECTED", "CANCELLED"))
    with pytest.raises(ValueError):
        reopen(d)


def test_changed_pending_file_blocks_dispatch(proposals):
    d, _, approval = proposals
    file = d.patches.file
    file.write_text("{}")
    with pytest.raises(ValueError, match="补丁待办记录异常"):
        d.owner(approval)
    assert d.manager.broken and not d.manager.projects and file.read_text() == "{}"
    with pytest.raises(ValueError, match="补丁待办记录异常"):
        reopen(d)
