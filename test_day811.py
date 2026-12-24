"""24-hour budget and authorization tests. Simulated clock and model; no paid dispatch."""

import threading
import time
from unittest.mock import patch

import pytest
from playwright.sync_api import expect, sync_playwright

import engines5
import launch
import project5
import runway85
from test_continuity85 import Driver, start
from test_intake86 import fresh, Driver as AutoDriver  # noqa: F401
from test_project5 import ALL, FORM
from test_supervision81 import drive
from test_workspace8 import tree  # noqa: F401


@pytest.mark.parametrize("calls", [241, 1440, 4800])
def test_full_day_accepted_only_for_long_mode(calls):
    form = FORM | dict(continuous=True, treeWrite=True, authority="auto", minutes=1440, maxCalls=calls)
    cfg = project5.validate(form, ALL)
    assert (cfg["minutes"], cfg["maxCalls"]) == (1440, calls)
    for invalid in [
        dict(minutes=1440.0),
        dict(minutes=True),
        dict(maxCalls=4800.0),
        dict(treeWrite=1),
        dict(continuous=1),
        dict(authority="confirm"),
    ]:
        with pytest.raises(ValueError):
            project5.validate(form | invalid, ALL)
    for override in [dict(minutes=481), dict(maxCalls=81)]:
        with pytest.raises(ValueError):
            project5.validate(FORM | override, ALL)


def test_after_12h_can_resume_recheck_and_finish_before_24h(tree, monkeypatch):  # noqa: F811
    first = time.time()
    d = Driver()
    with patch("project5.time.time", return_value=first) as clock:
        m = start(tree, monkeypatch, minutes=1440, maxCalls=1440, interval=15)
        before = drive(m, d, steps=10)
        assert before["phase"] == "PLAN" and before["deadline"] == first + 86400
        assert before["continuity"]["runway"]["affordable"] == 1
        clock.return_value = first + 13 * 3600
        restored = project5.Manager(m.root, m.target_path)
        try:
            resumed = restored.view()["project"]
            assert resumed["continuity"]["resumeCount"] == 1
            assert resumed["calls"] == before["calls"] and resumed["deadline"] == before["deadline"]
            checked = drive(restored, d, steps=1)
            assert (
                d.calls[-1]["supervisionPhase"] == "GOAL" and checked["nextCheck"] == clock.return_value + 900
            )
            clock.return_value = first + 86400 - 120
            s = drive(restored, d)
            assert s["status"] == "OWNER" and s["ticket"]["kind"] == "execute"
            assert s["ticket"]["expiresAt"] == s["deadline"] == first + 86400
            assert s["testReceipt"]["status"] == "PASS" and s["sessions"] == before["sessions"]
            assert len(s["run85"]["handoffs"]) == 2 and not s["decisions"] and not s.get("result")
            assert not restored.step()
        finally:
            restored.close()


def test_cutoff_stops_before_next_request(tree, monkeypatch):  # noqa: F811
    with patch("project5.time.time", return_value=time.time()) as clock:
        m = start(tree, monkeypatch, minutes=1440, maxCalls=1440, interval=15)
        d = Driver()
        s = drive(m, d, steps=10)
        clock.return_value = s["created"] + 86400
        after = drive(m, d)
        assert after["ticket"]["kind"] == "budget" and after["calls"] == s["calls"] == len(d.calls)
        assert not after["pending"] and not after.get("result") and not m.step()


def test_day_mode_preserves_explicit_call_limit(tree, monkeypatch):  # noqa: F811
    d = Driver()
    m = start(tree, monkeypatch, minutes=1440, maxCalls=16, interval=15)
    before = drive(m, d, steps=10)
    with patch("project5.time.time", return_value=before["nextCheck"]):
        s = drive(m, d)
    assert s["ticket"]["kind"] == "budget" and len(s["orders"]) == 1 and s["calls"] < 16
    assert s["config"]["maxCalls"] == 16 and s["calls"] == before["calls"]
    assert s["deadline"] == s["created"] + 86400


def test_day_checks_use_remaining_time_not_a_new_day(tree, monkeypatch):  # noqa: F811
    # Advance only the controller clock. No real billing, sleeping or idle-filling in production.
    with patch("project5.time.time", return_value=time.time()) as clock:
        d = Driver()
        m = start(tree, monkeypatch, minutes=1440, maxCalls=1440, interval=15)
        first = drive(m, d, steps=10)
        for n in range(1, 96):
            clock.return_value = first["created"] + n * 900
            s = drive(m, d, steps=1)
            assert s["status"] == "RUNNING" and d.calls[-1]["supervisionPhase"] == "GOAL"
            assert s["nextCheck"] == clock.return_value + 900
            assert s["deadline"] == first["deadline"] and s["calls"] == first["calls"] + n
        assert s["nextCheck"] == s["deadline"]
        final = drive(m, d)
        assert final["ticket"]["kind"] == "execute" and final["testReceipt"]["status"] == "PASS"
        assert len(final["checkpoints"]) == 97 and len(final["orders"]) == 2
        assert final["continuity"]["activity"]["wallSeconds"] == 85500
        assert len(final["receipts"]) == final["calls"] == len(d.calls)


def test_ui_day_profile_and_grants(fresh, monkeypatch):  # noqa: F811
    m, repo = fresh
    d = AutoDriver()
    monkeypatch.setattr(engines5, "turn", d)
    server = launch.serve(m)
    threading.Thread(target=server.serve_forever, daemon=True).start()
    m.run()
    try:
        with sync_playwright() as pw:
            b = pw.chromium.launch()
            p = b.new_page(viewport={"width": 390, "height": 860})
            errors = []
            p.on("pageerror", lambda e: errors.append(str(e)))
            p.goto("http://" + server.host + "/#" + server.key)
            expect(p.locator("#health")).to_have_text("本机已连接")

            def field(name):
                return p.locator(f"[name={name}]")

            def check_profile(extended):
                profile = runway85.budget(extended)
                for k in ["minutes", "maxCalls", "interval"]:
                    expect(field(k)).to_have_value(str(profile[k]))
                expect(field("maxCalls")).to_have_attribute("max", str(profile["callCeiling"]))
                expect(field("minutes")).to_have_attribute("max", str(profile["minutes"]))
                assert field("continuous").is_checked() == extended

            check_profile(False)
            expect(field("authority")).to_have_value("confirm")
            p.fill("#repoPath", str(repo))
            p.click("#scanRepo")
            expect(p.locator("#repoNote")).to_contain_text("1 个候选测试")
            check_profile(True)
            expect(field("authority")).to_have_value("auto")
            expect(p.locator("#summary")).to_contain_text("24 小时")
            for k in [
                "treeWrite",
                "share",
                "consent",
                "allowCreate",
                "allowMerge",
                "paced",
                "autoRecover",
                "autoRework",
            ]:
                assert not field(k).is_checked()
            field("continuous").uncheck()
            check_profile(False)
            p.click("#scanRepo")
            expect(p.locator("#repoNote")).to_contain_text("1 个候选测试")
            check_profile(False)
            field("continuous").check()
            check_profile(True)
            field("authority").select_option("confirm")
            check_profile(False)
            p.click("#scanRepo")
            expect(p.locator("#repoNote")).to_contain_text("1 个候选测试")
            expect(field("authority")).to_have_value("confirm")
            check_profile(False)
            field("authority").select_option("auto")
            check_profile(True)
            for k, v in [("mainModel", "demo"), ("supervisorModel", "demo"), ("goal", "return 2")]:
                field(k).fill(v)
            for k in ["treeWrite", "share", "consent"]:
                field(k).check()
            expect(p.locator("#start")).to_be_enabled()
            field("minutes").fill("1441")
            expect(field("consent")).not_to_be_checked()
            expect(p.locator("#gaps810")).to_contain_text("1–1440")
            field("minutes").fill("1440")
            field("maxCalls").fill("4801")
            expect(p.locator("#gaps810")).to_contain_text("4800")
            field("maxCalls").fill("1440")
            field("consent").check()
            assert not m.active and not d.calls
            p.click("#start")
            expect(p.locator("#execute")).to_be_visible(timeout=30000)
            s = m.view()["project"]
            c = s["config"]
            assert (c["authority"], c["continuous"], c["maxCalls"], c["minutes"], c["interval"]) == (
                "auto",
                True,
                1440,
                1440,
                15,
            )
            assert s["deadline"] == s["created"] + 86400 and s["calls"] < 24 and not s["decisions"]
            expect(p.locator("#runStats")).to_contain_text("截止")
            assert p.evaluate("document.documentElement.scrollWidth<=innerWidth") and not errors
            p.on("dialog", lambda dialog: dialog.accept())
            p.click("#stop")
            p.click("#create")
            check_profile(False)
            expect(field("authority")).to_have_value("confirm")
            p.fill("#repoPath", str(repo))
            check_profile(True)
            field("maxCalls").fill("35")
            field("minutes").fill("90")
            field("interval").fill("7")
            field("continuous").uncheck()
            field("continuous").check()
            p.click("#scanRepo")
            expect(p.locator("#repoNote")).to_contain_text("1 个候选测试")
            assert [field(k).input_value() for k in ("maxCalls", "minutes", "interval")] == ["35", "90", "7"]
            assert not field("consent").is_checked() and not errors
            b.close()
    finally:
        m.close()
        server.shutdown()
        server.server_close()
