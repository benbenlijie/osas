"""MCP 8.15: no live models or desktop messages. Real stdio and controller."""

import asyncio
from concurrent.futures import ThreadPoolExecutor
import json
from pathlib import Path
import sys
from unittest.mock import patch

import pytest
from mcp import ClientSession, StdioServerParameters
from mcp.client.stdio import stdio_client
from mcp.shared.exceptions import McpError
from pydantic import AnyUrl

import delegate814
import local814
import project5
from test_mcp814 import TASK, TEMPLATE, desk, grant  # noqa: F401
from test_intake86 import fresh, options  # noqa: F401


def reusable(d, form=TEMPLATE, **opts):
    return d.owner(dict(action="grant", previous=d.manager.active, form=form,
                        reuse=dict(uses=2, hours=48) | opts))["grant"]


def send(d, key, rid="start-0001"):
    return d.execute("osas_submit_task", TASK | dict(request_id=rid, grant_id=key))


def test_reuse_race_and_restart(desk):  # noqa: F811
    m = desk.manager
    summary = reusable(desk)
    key = summary["grant_id"]
    assert summary["remaining"] == 2 and summary["totalCalls"] == 2 * TEMPLATE["maxCalls"]
    with ThreadPoolExecutor(max_workers=6) as pool:
        rows = list(pool.map(lambda _: send(desk, key), range(6)))
    assert all(r == rows[0] for r in rows) and len(m.projects) == 1
    with pytest.raises(ValueError, match="尚未结束"):
        send(desk, key, "second-id")
    assert desk.panel()["grant"]["remaining"] == 1
    m.control(m.active, "stop")
    assert send(desk, key)["status"] == "STOPPED" and desk.grant
    other = project5.Manager(m.root)
    try:
        d = delegate814.Desk(other)
        d.owner({"action": "enable"})
        with pytest.raises(ValueError):
            send(d, key, "second-id")
    finally:
        other.close()
    second = send(desk, key, "second-id")
    assert second["project_id"] != rows[0]["project_id"] and not desk.grant
    m.control(m.active, "stop")
    with pytest.raises(ValueError):
        send(desk, key, "third-id")
    assert all(not s["calls"] for s in m.projects.values())


def test_same_repo_only(fresh):  # noqa: F811
    m, repo = fresh
    d = delegate814.Desk(m)
    d.owner({"action": "enable"})
    opts = options(m, repo)
    form = {k: v for k, v in opts.items() if k not in ("name", "criteria", "strict", "goal", "source")}
    summary = reusable(d, form, uses=3)
    key = summary["grant_id"]
    form["maxCalls"] = 4800
    form["repository"]["limit"] = 99
    for i in range(2):
        send(d, key, "project-" + str(i))
        s = m.projects[m.active]
        assert s["config"]["maxCalls"] == 26 and summary["fileLimit"] == 1
        assert s["config"]["repository"]["head"] == summary["head"]
        m.control(m.active, "stop")
    (repo / "demo/value.py").write_text("value = 3\n")
    with pytest.raises(ValueError):
        send(d, key, "project-3")
    assert not d.grant and len(m.projects) == 2


def test_fault_revoke_and_deadline(desk):  # noqa: F811
    m = desk.manager
    for opts in [dict(uses=1), dict(uses=11), dict(uses=2.0), dict(hours=True), dict(hours=169),
                 dict(uses=True), dict(budget=8), dict(hours=0)]:
        with pytest.raises(ValueError):
            reusable(desk, **opts)
    with pytest.raises(ValueError):
        reusable(desk, TEMPLATE | dict(minutes=60), hours=1)
    for action in ["revoke", "disable"]:
        key = reusable(desk)["grant_id"]
        desk.owner(dict(action=action))
        desk.owner(dict(action="enable"))
        with pytest.raises(ValueError):
            send(desk, key)
    summary = reusable(desk)
    with patch("delegate814.time.time", return_value=summary["latestStart"] + .1), pytest.raises(ValueError):
        send(desk, summary["grant_id"])
    assert not m.projects and not desk.grant
    key = reusable(desk)["grant_id"]
    with patch.object(m, "start", side_effect=OSError), pytest.raises(OSError):
        send(desk, key)
    assert not desk.grant
    key = reusable(desk)["grant_id"]
    send(desk, key)
    s = m.projects[m.active]
    project5.reconcile(s, "unknown")
    m.save(s)
    m.control(m.active, "stop")
    with pytest.raises(ValueError):
        send(desk, key, "second-id")
    assert not desk.grant


def test_revoke_keeps_running_project_and_disable_closes_access(desk):  # noqa: F811
    m = desk.manager
    summary = reusable(desk)
    first = send(desk, summary["grant_id"])
    job = first["project_id"]
    assert m.active == job and desk.manage == job and desk.grant["summary"]["remaining"] == 1
    desk.owner(dict(action="revoke"))
    assert desk.grant is None and desk.manage is None and m.active == job
    with pytest.raises(ValueError):
        desk.execute("osas_pause", dict(project_id=job, revision=first["revision"]))
    desk.owner(dict(action="disable"))
    assert not desk.enabled and desk.draft is None and desk.grant is None


def test_events_and_notifications(desk):  # noqa: F811
    m = desk.manager
    first = send(desk, grant(desk))
    job = first["project_id"]
    uri = AnyUrl(first["event_uri"])
    s = m.projects[job]
    params = StdioServerParameters(command=sys.executable,
        args=["-IB", str(Path(__file__).with_name("osas_mcp.py").resolve()), "--state", str(m.root)])

    def emit(kind, verdict="DRIFT"):
        with m.lock:
            if kind == "error":
                project5.reconcile(s, "sensitive")
            elif kind == "owner":
                project5.ask(s, "budget", "sensitive")
            else:
                project5.log(s, kind, "sensitive")
                if kind == "check":
                    s["events"][-1]["verdict"] = verdict
            m.save(s)

    async def scenario():
        alerts = asyncio.Queue()
        updates = asyncio.Queue()

        async def record(obj):
            await alerts.put((obj.level, obj.data))

        async def notification(obj):
            if obj.root.method == "notifications/resources/updated":
                await updates.put(obj.root.params.uri)

        async with stdio_client(params) as streams, ClientSession(
            *streams, logging_callback=record, message_handler=notification
        ) as client:
            init = await client.initialize()
            assert init.capabilities.resources.subscribe and init.capabilities.logging is not None
            assert len((await client.list_resource_templates()).resourceTemplates) == 1
            with pytest.raises(McpError):
                await client.subscribe_resource(AnyUrl("osas://projects/other/events"))

            async def tool(name="get_events", ok=True, **kwargs):
                resp = await client.call_tool("osas_" + name, dict(project_id=job, **kwargs))
                assert "sensitive" not in str(resp) and resp.isError is not ok
                return resp.structuredContent.get("result")

            for invalid in [dict(limit=False), dict(tail=1), dict(after=1, tail=True), dict(limit=51),
                            dict(wait_seconds=-1), dict(wait_seconds=21), dict(after=500)]:
                await tool(ok=False, **invalid)
            await client.subscribe_resource(uri)
            snap = await tool("subscribe")
            assert snap["cursor"] == first["event_cursor"] and snap["subscribed"]
            await client.subscribe_resource(uri)
            assert (await tool("subscribe"))["cursor"] == snap["cursor"]
            cursor = snap["cursor"]
            wait = asyncio.create_task(tool(after=cursor, wait_seconds=15))
            await asyncio.sleep(.15)
            assert not wait.done()
            paused = await asyncio.wait_for(tool("pause", revision=first["revision"]), 4)
            assert paused["status"] == "PAUSED" and (await wait)["items"][0]["kind"] == "pause"
            assert await updates.get() == uri and alerts.empty()
            for kind in ("long", "blocked", "check", "rework", "recovery", "owner", "error"):
                emit(kind)
            for code in ("long", "blocked", "DRIFT", "rework", "recovery", "owner", "error"):
                level, data = await alerts.get()
                assert level == ("critical" if code == "error" else "warning")
                assert data["code"] == code and data["action"] and "sensitive" not in str(data)
            emit("check", "UNKNOWN")
            level, data = await alerts.get()
            assert level == "warning" and data["code"] == "UNKNOWN" and "sensitive" not in str(data)
            page = json.loads((await client.read_resource(uri)).contents[0].text)
            assert page == await tool(tail=True) and page["needs_owner"] and len(page["alerts"]) == 8
            assert not (await tool(after=page["cursor"], wait_seconds=20))["items"]
            await client.set_logging_level("error")
            emit("long")
            emit("error")
            level, data = await alerts.get()
            assert level == "critical" and data["code"] == "error" and "sensitive" not in str(data)
            await asyncio.sleep(.2)
            assert alerts.empty()
            await client.unsubscribe_resource(uri)
            emit("long")
            await asyncio.sleep(1.25)
            assert alerts.empty()
            await tool("subscribe")
            desk.owner(dict(action="disable"))
            desk.owner(dict(action="enable"))
            emit("long")
            assert (await alerts.get())[1]["code"] == "WATCH_ENDED" and alerts.empty()
            await tool("subscribe")
            assert not (await tool("unsubscribe"))["subscribed"]
            await client.subscribe_resource(uri)
        async with stdio_client(params) as streams, ClientSession(*streams) as client:
            await client.initialize()
            seen = []
            while True:
                page = (await client.call_tool("osas_get_events", dict(project_id=job, after=cursor,
                                                                         limit=2))).structuredContent["result"]
                seen.extend(e["seq"] for e in page["items"])
                cursor = page["cursor"]
                if not page["more"]:
                    break
            assert seen == list(range(first["event_cursor"] + 1, len(s["events"]) + 1))
            assert not s["calls"] and not s["decisions"]

    with local814.Listener(desk) as listener:
        listener.start()
        try:
            asyncio.run(asyncio.wait_for(scenario(), 35))
        finally:
            listener.shutdown()


def test_event_burst_pages_from_real_stdio(desk):  # noqa: F811
    m = desk.manager
    first = send(desk, grant(desk))
    job = first["project_id"]
    s = m.projects[job]
    with m.lock:
        for i in range(60):
            project5.log(s, "long", f"sensitive-{i}")
        m.save(s)
    params = StdioServerParameters(
        command=sys.executable,
        args=["-IB", str(Path(__file__).with_name("osas_mcp.py").resolve()), "--state", str(m.root)],
    )

    async def scenario():
        async with stdio_client(params) as streams, ClientSession(*streams) as client:
            await client.initialize()
            cursor = first["event_cursor"]
            one = await client.call_tool(
                "osas_get_events", dict(project_id=job, after=cursor, limit=50)
            )
            assert "sensitive" not in str(one)
            page = one.structuredContent["result"]
            assert len(page["items"]) == 50 and page["more"]
            assert [row["seq"] for row in page["items"]] == list(range(cursor + 1, cursor + 51))
            two = (await client.call_tool(
                "osas_get_events", dict(project_id=job, after=page["cursor"], limit=50)
            )).structuredContent["result"]
            assert [row["seq"] for row in two["items"]] == list(range(cursor + 51, cursor + 61))
            assert not two["more"] and two["cursor"] == len(s["events"])
            empty = (await client.call_tool(
                "osas_get_events", dict(project_id=job, after=two["cursor"], limit=1)
            )).structuredContent["result"]
            assert not empty["items"] and not empty["more"] and empty["cursor"] == two["cursor"]

    with local814.Listener(desk) as listener:
        listener.start()
        try:
            asyncio.run(asyncio.wait_for(scenario(), 20))
        finally:
            listener.shutdown()
