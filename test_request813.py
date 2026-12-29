"""Long-turn regression: controlled wall clock, real controller and local processes, no provider."""

import json
import os
import sys
import threading
import time
from unittest.mock import patch

import pytest
from playwright.sync_api import expect, sync_playwright

import engines5
import launch
import project5
import tools8
from test_continuity85 import Driver, start
from test_project5 import Agents, ALL, FORM
from test_supervision81 import drive
from test_workspace8 import tree  # noqa: F401


def test_validate_frozen_request_budget():
    assert project5.validate(FORM, ALL)["requestMinutes"] == 30
    for minutes in [1, 1440]:
        assert project5.validate(FORM | dict(requestMinutes=minutes), ALL)["requestMinutes"] == minutes
    for invalid in [0, 1441, True, 1.5, "1", None]:
        with pytest.raises(ValueError):
            project5.validate(FORM | dict(requestMinutes=invalid), ALL)


@pytest.fixture
def controller(tmp_path, monkeypatch):
    monkeypatch.setattr(engines5, "installed", lambda: ALL)
    monkeypatch.setattr(engines5, "turn", lambda *a, **kw: pytest.fail("no paid requests"))
    m = project5.Manager(tmp_path)
    yield m
    m.close()


def test_busy_warning_once_and_pause(controller):
    m = controller
    m.start(FORM | dict(minutes=60), None)
    agent = Agents()

    def delayed(*args):
        timeout, guard = args[5:]
        req = m.projects[m.active]["pending"]
        assert 1790 < timeout <= 1800 and guard.cutoff == req["at"] + 1800
        for delay in (181, 241, 299, 300, 303):
            with patch("project5.time.time", return_value=req["at"] + delay):
                if delay == 241:
                    guard.last_output = req["at"] + 200
                m.watch_once()
                s = m.view()["project"]
                q = s["requestClock"]
                assert s["status"] == "RUNNING" and s["calls"] == 1 and not guard()
                assert q["long"] == (delay >= 300)
                assert (q["elapsed"], q["remaining"]) == (delay, 1800 - delay)
                assert q["lastOutput"] == (None if delay == 181 else req["at"] + 200)
                assert sum(e["kind"] == "long" for e in s["events"]) == int(delay >= 300)
        m.control(m.active, "pause")
        with pytest.raises(ValueError):
            m.control(m.active, "stop")
        assert not guard()
        return agent(*args)

    s = drive(m, delayed)
    assert s["status"] == "PAUSED" and len(s["receipts"]) == 1
    assert "requestClock" not in s and not m.step()


@pytest.mark.parametrize("reason", ["request", "project", "shutdown", "interrupted"])
def test_stops_without_late_receipt_or_replay(controller, reason):
    m = controller
    m.start(FORM | dict(requestMinutes=3, minutes=1 if reason == "project" else 60), None)
    agent = Agents()
    live = m.projects[m.active]
    with patch("project5.time.time", return_value=time.time()) as clock:
        def delayed(*args):
            guard = args[6]
            start_at = live["pending"]["at"]
            assert guard.cutoff == min(start_at + 180, live["deadline"])
            assert 0 < args[5] <= (60 if reason == "project" else 180)
            if reason == "interrupted":
                raise TimeoutError("PRIVATE_FAULT")
            if reason == "shutdown":
                m.shutdown.set()
            else:
                clock.return_value = guard.cutoff
                if reason == "project":
                    m.control(m.active, "pause")
                    m.watch_once()
            assert guard()
            return agent(*args)

        s = drive(m, delayed)
        assert s["status"] == "RECONCILE" and s["pending"] and not s["receipts"]
        assert s["calls"] == 1 and not s["sessions"] and "requestClock" not in s
        assert s["requestFailure"]["reason"] == reason and not m.step()
        assert s["requestFailure"]["tag"] == s["pending"]["tag"]
        assert not (m.folder(s) / "turn-01.json").exists()
        assert "PRIVATE_FAULT" not in str(s)
        prior = (m.folder(s) / "state.json").read_bytes()
        restored = project5.Manager(m.root)
        try:
            report = restored.inspect_job(m.active)
            assert "请求计时" in str(report) and not report["recoverable"] and not restored.step()
            assert (m.folder(s) / "state.json").read_bytes() == prior
            with pytest.raises(ValueError):
                restored.control(m.active, "resume")
        finally:
            restored.close()


def test_main_tool_access_after_four_minutes_and_exact_expiry(tree, monkeypatch):  # noqa: F811
    m = start(tree, monkeypatch, minutes=60, interval=15, requestMinutes=7)
    driver = Driver()
    checked = []
    with patch("project5.time.time", return_value=time.time()) as clock:
        def slow(*args, **kw):
            s = m.projects[m.active]
            req = s["pending"]
            if req["phase"] == "WORK" and not checked:
                clock.return_value = req["at"] + 301
                m.watch_once()
                assert m.health(s, clock.return_value) == "BUSY"
                checked.append(req)
            return driver(*args, **kw)

        first = drive(m, slow, steps=6)
        assert checked and first["receipts"][-1]["phase"] == "WORK"
        assert first["activeTools"][0]["tool"] == "read_source"
        assert first["receipts"][-1]["end"] - checked[0]["at"] == 301

        def expire(*args, **kw):
            s = m.projects[m.active]
            req = s["pending"]
            assert req["phase"] == "WORK"
            ws = tools8.Workspace(m.folder(s), m.target_for(s), req["tag"])
            clock.return_value = req["at"] + 420
            with pytest.raises(ValueError, match="inactive"):
                ws.refresh()
            return driver(*args, **kw)

        after = drive(m, expire)
        assert after["status"] == "RECONCILE" and after["requestFailure"]["reason"] == "request"
        assert len(after["receipts"]) == 6 and (tree[1] / "value.py").read_text() == "value = 1\n"


@pytest.mark.parametrize("action", ["cancel", "timeout"])
def test_cli_interrupt_reaps_process(tmp_path, action):
    now = time.monotonic()
    guard = engines5.RequestGuard("test", time.time() + 300, threading.Event())
    if action == "cancel":
        threading.Timer(0.25, guard.shutdown.set).start()
    with pytest.raises(TimeoutError):
        engines5.invoke(
            [sys.executable, "-IBc", "import time,os;open('pid','x').write(str(os.getpid()));print('hello',flush=True);time.sleep(12)"],
            tmp_path, {}, b"", now + (10 if action == "cancel" else 0.7), guard,
        )
    assert time.monotonic() - now < 4 and guard.last_output
    with pytest.raises(ProcessLookupError):
        os.kill(int((tmp_path / "pid").read_text()), 0)
    with patch("engines5.subprocess.Popen") as spawn, pytest.raises(TimeoutError):
        engines5.invoke([], tmp_path, {}, b"", now, guard)
    spawn.assert_not_called()


def test_request_form_and_dashboard(controller, monkeypatch):
    m = controller
    server = launch.serve(m)
    threading.Thread(target=server.serve_forever, daemon=True).start()
    release = threading.Event()

    def wait_for_owner(*args, **kw):
        assert release.wait(25)
        raise TimeoutError()

    monkeypatch.setattr(engines5, "turn", wait_for_owner)
    m.run()
    try:
        with sync_playwright() as pw:
            b = pw.chromium.launch()
            page = b.new_page(viewport={"width": 390, "height": 830})
            page.set_default_timeout(7500)
            page.goto("http://" + server.host + "/#" + server.key)
            expect(page.locator("#health")).to_have_text("本机已连接")
            page.click("#sample")
            field = page.locator("[name=requestMinutes]")
            expect(field).to_have_value("30")
            field.fill("1.5")
            expect(page.locator("#gaps810")).to_contain_text("单次请求时限")
            field.fill("9")
            expect(page.locator("#summary")).to_contain_text("单次请求 ≤ 9 分钟")
            page.check("[name=consent]")
            page.click("#start")
            expect(page.locator("#request813")).to_contain_text("Supervisor")
            assert m.view()["project"]["config"]["requestMinutes"] == 9
            expect(page.locator("#requestActivity")).to_contain_text("尚未观测到")
            old = page.locator("#requestTime").inner_text()
            expect(page.locator("#requestTime")).not_to_have_text(old)
            assert page.evaluate("document.documentElement.scrollWidth<=innerWidth")
            release.set()
            expect(page.locator("#requestState")).to_contain_text("待核查")
            page.click("#inspect812")
            expect(page.locator("#findings812")).to_contain_text("请求计时")
            assert json.loads((m.folder(m.view()["project"]) / "state.json").read_bytes())["state"]["calls"] == 1
            b.close()
    finally:
        release.set()
        server.shutdown()
        server.server_close()


def test_cli_reply_limit_and_full_duplex(tmp_path):
    def run(script, body=b""):
        return engines5.invoke([sys.executable, "-IBc", script], tmp_path, {}, body,
                               time.monotonic() + 10, lambda: False)

    body = b"z" * 200_000
    raw = run("import sys; sys.stdout.buffer.write(b'x'*3800000); "
              "sys.stdout.buffer.write(sys.stdin.buffer.read())", body)
    assert len(raw) == engines5.REPLY_LIMIT and raw.endswith(body)
    with pytest.raises(engines5.OutputLimitError, match="4000000"):
        run("import os,sys,time; open('pid','x').write(str(os.getpid())); "
            "sys.stdout.buffer.write(b'x'*4000001); sys.stdout.flush(); time.sleep(20)")
    with pytest.raises(ProcessLookupError):
        os.kill(int((tmp_path / "pid").read_text()), 0)
    with pytest.raises(ValueError, match="CLI_EXIT"):
        run("import sys; print('partial'); sys.exit(2)")


def test_cli_deadline_after_output_closed(tmp_path):
    with pytest.raises(TimeoutError, match="INTERRUPTED"):
        engines5.invoke([sys.executable, "-IBc", "import os,time; os.close(1); time.sleep(20)"],
                        tmp_path, {}, b"", time.monotonic() + 0.5, lambda: False)


def test_output_limit_requires_reconciliation(controller):
    controller.start(FORM, None)
    with patch("engines5.turn", side_effect=engines5.OutputLimitError(engines5.REPLY_LIMIT)) as turn:
        assert controller.step() and not controller.step()
    state = controller.view()["project"]
    assert state["status"] == "RECONCILE" and state["pending"] and not state["receipts"]
    assert "4000000" in state["notice"] and turn.call_count == 1
