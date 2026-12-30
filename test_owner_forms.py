"""Trusted host forms, real stdio, offline roles and disposable targets."""
import asyncio
from pathlib import Path
import sys
import threading
from unittest.mock import patch

import pytest
from mcp import ClientSession, StdioServerParameters, types
from mcp.client.stdio import stdio_client

import catalog812
import delegate814
import launch
import local814
import owner_forms as forms
import project5
import test_patch7
from test_intake86 import Driver, fresh  # noqa: F401
from test_patchtask import TASK, RID, proposals  # noqa: F401
from test_project5 import Agents, ALL, FORM
from test_supervision81 import drive
from test_targets6 import Agent, job, write


def test_trusted_stdio_only_asks_host(fresh, monkeypatch):
    m, repo = fresh
    monkeypatch.setattr(catalog812, "discover", lambda _: dict(models=["gpt-demo"]))
    server = launch.serve(m)
    listener = local814.Listener(server.desk)
    entry = m.root / "open.html"
    entry.write_text(f'url=http://{server.host}/#{server.key}"')
    entry.chmod(0o600)
    params = StdioServerParameters(command=sys.executable, args=[
        "-IB", str(Path(__file__).with_name("osas_mcp.py").resolve()), "--state", str(m.root), "--owner-forms"
    ])
    prompts = []
    replies = iter([None, dict(decision=forms.ENABLE), dict(path=str(repo)), dict(decision=forms.START),
                    dict(decision=forms.INCREASE)])

    async def respond(ctx, request):
        prompts.append(request)
        choice = next(replies)
        if choice is None:
            return types.ElicitResult(action="cancel")
        return types.ElicitResult(action="accept", content=choice)

    async def session(callback):
        async with stdio_client(params) as streams, ClientSession(*streams, elicitation_callback=callback) as client:
            await client.initialize()
            name = "osas_request_approval"
            listed = {tool.name: tool for tool in (await client.list_tools()).tools}
            assert set(listed) == set(local814.TOOLS) | {name}
            assert listed[name].annotations.destructiveHint
            connect = dict(kind="connect")
            if not callback:
                assert (await client.call_tool(name, connect)).isError
                assert not server.desk.enabled
                return
            assert (await client.call_tool(name, connect | dict(decision=forms.ENABLE))).isError
            assert not prompts
            assert (await client.call_tool(name, connect)).structuredContent["result"]["status"] == "UNCHANGED"
            assert not server.desk.enabled
            assert (await client.call_tool(name, connect)).structuredContent["result"]["status"] == "ENABLED"
            assert not (await client.call_tool("osas_prepare_task", TASK)).isError
            result = await client.call_tool(name, dict(kind="task", ref=RID["request_id"]))
            assert not result.isError, result.structuredContent
            assert result.structuredContent["result"]["status"] == "RUNNING"
            assert server.key not in str(prompts) + str(result)
            assert len(prompts) == 4 and str(repo) in prompts[-1].message
            assert "80" in prompts[-1].message and "费用未知" in prompts[-1].message
            assert not m.projects[m.active]["calls"]
            assert (await client.call_tool(name, dict(kind="task", ref=RID["request_id"]))).isError
            assert len(prompts) == 4
            change = RID | dict(reason="longer verification", base_revision=result.structuredContent["result"]["revision"],
                                field="minutes", add=5)
            assert not (await client.call_tool("osas_request_change", change)).isError
            queue = (await client.call_tool("osas_connection", {})).structuredContent["result"]["exceptions"]
            assert queue[0]["decision"] == "amendment"
            approved = await client.call_tool(name, dict(kind="project", ref=queue[0]["project_id"]))
            assert "longer verification" in prompts[-1].message
            assert approved.structuredContent["result"]["limits"]["minutes"] == 65
            assert approved.structuredContent["result"]["status"] == "RUNNING" and not m.projects[m.active]["calls"]

    async def reconnect():
        async with stdio_client(params) as streams, ClientSession(*streams) as client:
            await client.initialize()
            assert (await client.call_tool("osas_get_task", RID | dict(wait_seconds=21))).isError
            result = (await client.call_tool("osas_get_task", RID)).structuredContent["result"]
            for _ in range(20):
                if result["status"] != "RUNNING":
                    break
                args = RID | dict(after_revision=result["revision"], wait_seconds=2)
                result = (await client.call_tool("osas_get_task", args)).structuredContent["result"]
            assert result["event_cursor"] > 0 and not result["remaining_criteria"]
            assert result["status"] == "PATCH_READY"
            assert result["verification"] == dict(test_runs=1, failed_runs=0, owner_feedback=0)
            assert result["project_id"] == m.active and len(m.projects) == 1
            assert (m.root / result["artifact"]).is_file()

    listener.start()
    threading.Thread(target=server.serve_forever, daemon=True).start()
    try:
        asyncio.run(session(None))
        asyncio.run(session(respond))
        # The approving stdio process is gone. A different client can observe the same job.
        with patch("engines5.turn", Driver()):
            m.run()
            asyncio.run(reconnect())
    finally:
        server.shutdown()
        server.server_close()
        listener.shutdown()
        listener.server_close()


def answer(handler, form, decision, **fields):
    return handler.resolve(dict(nonce=form["nonce"], content=dict(decision=decision, **fields)))


@pytest.mark.parametrize("case", ["reject", "revise", "revoke", "reselect", "expire", "spoof"])
def test_patch_form_bound_to_owner_epoch_and_plan(proposals, case):
    d, repo, _ = proposals
    handler = forms.OwnerForms(d)
    request = dict(kind="task", ref=TASK["request_id"])
    form = handler.issue(request)
    if case in ("reject", "revise"):
        response = answer(handler, form, forms.REJECT if case == "reject" else forms.REVISE,
                          reason="未指定" if case == "reject" else "验收条件不完整")
        if case == "revise":
            assert response["revision_reason"] == "criteria"
        assert response["status"] == ("REJECTED" if case == "reject" else "REVISION_REQUESTED")
    elif case == "revoke":
        d.owner(dict(action="disable"))
        d.owner(dict(action="enable"))
    elif case == "reselect":
        d.manager.select_repo(str(repo))
    elif case == "expire":
        with patch("owner_forms.time.monotonic", return_value=float("inf")), pytest.raises(ValueError):
            answer(handler, form, forms.START)
    else:
        with pytest.raises(ValueError):
            answer(handler, form, forms.START, maxCalls=100)
    with pytest.raises(ValueError):
        answer(handler, form, forms.START)
    assert not d.manager.projects


def test_wrong_project_and_noninteractive_states_are_not_approvable(fresh):
    m, _ = fresh
    m.start(FORM, None)
    handler = handler_for(m)
    for job in ("other", m.active):
        with pytest.raises(ValueError):
            handler.issue(dict(kind="project", ref=job))
    with pytest.raises(ValueError):
        local814.arguments("osas_request_approval", dict(kind="project", ref=m.active))


def handler_for(m):
    d = delegate814.Desk(m)
    d.owner(dict(action="enable"))
    return forms.OwnerForms(d)


def test_dispatch_and_feedback(fresh):
    m, _ = fresh
    m.start(FORM | dict(authority="confirm", criteria="给出负责人"), None)
    agent = Agents()
    handler = handler_for(m)
    req = dict(kind="project", ref=m.active)
    assert drive(m, agent)["ticket"]["kind"] == "dispatch"
    first = handler.issue(req)
    stale = handler.issue(req)
    assert answer(handler, first, forms.FEEDBACK, answer="请重新核对")["status"] == "RUNNING"
    assert drive(m, agent)["ticket"]["kind"] == "dispatch"
    with pytest.raises(ValueError):
        answer(handler, stale, forms.DISPATCH)
    assert answer(handler, handler.issue(req), forms.DISPATCH)["status"] == "RUNNING"
    assert drive(m, agent)["ticket"]["kind"] == "final"
    assert answer(handler, handler.issue(req), forms.ACCEPT)["status"] == "DONE"


def test_export_and_acceptance_are_separate():
    case = test_patch7.TestPatchProject()
    try:
        case.setUp()
        s = case.start()
        handler = handler_for(case.manager)
        req = dict(kind="project", ref=s["id"])
        form = handler.issue(req)
        assert "src/key.py" in form["message"]
        assert answer(handler, form, forms.EXPORT)["status"] == "OWNER"
        with pytest.raises(ValueError):
            answer(handler, form, forms.EXPORT)
        assert (case.manager.folder(s) / "review.patch").read_text() == s["preview"]
        assert answer(handler, handler.issue(req), forms.ACCEPT)["status"] == "DONE"
        case.check_files()
    finally:
        case.doCleanups()


def test_local_execution_requires_valid_ticket(tmp_path, monkeypatch):
    cfg = job(tmp_path)
    target = tmp_path / "target.json"
    write(target, cfg)
    root = tmp_path / "state"
    root.mkdir(mode=0o700)
    m = project5.Manager(root, target)
    monkeypatch.setattr("engines5.installed", lambda: ALL)
    m.start(FORM | dict(share=True, target=m.target["fingerprint"], criteria="核对结果"), None)
    s = drive(m, Agent())
    handler = handler_for(m)
    req = dict(kind="project", ref=s["id"])
    assert s["ticket"]["kind"] == "execute"
    form = handler.issue(req)
    assert cfg["recipeSha"] in form["message"]
    with pytest.raises(ValueError):
        answer(handler, form, forms.EXPORT)
    assert not m.projects[m.active].get("result")
    assert answer(handler, handler.issue(req), forms.EXECUTE)["status"] == "OWNER"
    assert answer(handler, handler.issue(req), forms.ACCEPT)["status"] == "DONE"
    m.close()


@pytest.mark.parametrize("mode", ["reuse", "forget", "changed", "missing-model", "once"])
def test_owner_preferences_only_preflight_future_tasks(proposals, monkeypatch, mode):
    from test_patchtask import reopen

    d, repo, _ = proposals
    handler = forms.OwnerForms(d)
    form = handler.issue(dict(kind="task", ref=TASK["request_id"]))
    answer(handler, form, forms.START if mode == "once" else forms.REMEMBER)
    assert drive(d.manager, Driver())["status"] == "PATCH_READY"
    other = reopen(d)
    other.owner(dict(action="enable"))
    handler = forms.OwnerForms(other)
    if mode == "forget":
        forget = handler.issue(dict(kind="preferences", ref=""))
        assert str(repo) in forget["message"]
        assert answer(handler, forget, forms.FORGET)["status"] == "FORGOTTEN"
        other = reopen(other)
        other.owner(dict(action="enable"))
    if mode == "changed":
        (repo / "other.py").write_text("changed = True\n")
    models = ["gpt-new"] if mode == "missing-model" else ["gpt-new", "gpt-demo"]
    monkeypatch.setattr(catalog812, "discover", lambda _: dict(models=models))
    task = TASK | dict(request_id="next-010")
    status = other.execute("osas_prepare_task", task)
    assert str(repo) not in str(status) and len(other.manager.projects) == 1
    if mode == "reuse":
        assert status["status"] == "AWAITING_OWNER"
        assert other.panel()["patch"]["plan"]["form"]["mainModel"] == "gpt-demo"
        card = other.panel()["patch"]
        other.owner(dict(action="rejectPatch", id=card["id"], pin=card["pin"]))
        assert not other.manager.selected_repo
    elif mode == "missing-model":
        assert status["status"] == "PREFLIGHT_BLOCKED"
    else:
        assert status["status"] == "SELECT_REPOSITORY"
    other.manager.close()


@pytest.mark.parametrize("disable", [False, True])
def test_task_wait_rechecks_epoch_and_returns_on_change(proposals, monkeypatch, disable):
    import osas_mcp

    d, _, approval = proposals
    d.owner(approval)
    revision = d.execute("osas_get_task", RID)["revision"]
    listener = local814.Listener(d)
    thread = threading.Thread(target=listener.serve_forever, daemon=True)
    thread.start()
    calls = []
    call = local814.call

    def read(*args, **kwargs):
        result = call(*args, **kwargs)
        calls.append(kwargs["epoch"])
        if len(calls) == 1:
            if disable:
                d.owner(dict(action="disable"))
                d.owner(dict(action="enable"))
            else:
                d.execute("osas_request_change", RID | dict(reason="check scope"))
        return result

    monkeypatch.setattr(local814, "call", read)
    try:
        watch = osas_mcp.Watches(d.manager.root)
        epoch = d.epoch
        response = asyncio.run(watch.wait_task(RID | dict(after_revision=revision, wait_seconds=5)))
        assert calls == [None, epoch] and "epoch" not in response
        if disable:
            assert not response["ok"] and "失效" in response["error"]
        else:
            assert response["result"]["status"] == "PAUSED"
            assert response["result"]["revision"] > revision
    finally:
        listener.shutdown()
        listener.server_close()
        thread.join()
