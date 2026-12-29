"""Real loopback interface, deterministic synthetic agents. No live accounts."""

import http.client
import json
from pathlib import Path
import tempfile
import threading
import unittest
from unittest.mock import patch
import uuid

from playwright.sync_api import sync_playwright, expect
import engines5
import launch
from project5 import Manager, validate, notify as NOTIFY


FORM = dict(
    strict=False,  # Explicit Alpha 8 compatibility coverage.
    name="测试 · 文字项目",
    goal="写一份交接清单",
    criteria="提供责任人\n给出交接时间",
    source="周一下午交接",
    limits="不假设额外人员",
    supervisor="codex",
    main="opencode",
    mainModel="",
    supervisorModel="",
    maxCalls=15,
    interval=5,
    minutes=30,
    authority="auto",
    desktop=False,
    consent=True,
)
ALL = {name: True for name in engines5.LABELS}


class Agents:
    def __init__(self):
        self.calls = []
        self.fault = None
        self.ids = {}

    def __call__(self, folder, engine, model, sid, prompt, timeout, cancel):
        role = folder.name
        self.calls.append((role, engine, sid))
        assert self.ids.get(role) == sid
        if not sid:
            sid = "ses_" + uuid.uuid4().hex if engine == "opencode" else str(uuid.uuid4())
            self.ids[role] = sid
        context = json.loads(prompt.split("\n")[1])
        tag = prompt.rsplit('"tag":"', 1)[1].split('"')[0]
        if self.fault == "timeout":
            raise TimeoutError("never log this private value")
        if self.fault == "crash":
            raise KeyboardInterrupt()
        if "当前的根本目标是什么？" in prompt:
            assert role == "supervisor"
            body = dict(
                goal=context["goal"],
                verdict="DRIFT" if self.fault == "drift" else "ALIGNED",
                evidence="AC01 符合目标",
                action="核实交接内容",
            )
        elif context["phase"] == "READY":
            assert role == "main"
            body = dict(ready=True)
        elif context["phase"] == "PLAN":
            assert role == "supervisor"
            body = dict(acs=["AC01"], task="撰写完整清单")
        elif context["phase"] == "WORK":
            assert role == "main"
            body = dict(draft="交接清单：周一下午，由值班人完成。" + ("改进版" if context["draft"] else ""))
        else:
            assert context["phase"] == "REVIEW" and role == "supervisor"
            body = dict(
                checks={
                    k: dict(
                        verdict="REVISE" if self.fault == "revise" else "PASS",
                        quote="错引" if self.fault == "quote" else "交接清单",
                        reason="对照正文复核",
                    )
                    for k in context["criteria"]
                }
            )
        if self.fault == "stale":
            tag = "previous"
        if self.fault == "ask":
            body = {"ask": "请确认时间和责任人。"}
        return sid, json.dumps(dict(tag=tag, **body))


class TestProjects(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name).resolve()
        self.m = Manager(self.root)
        self.agent = Agents()
        self.alerts = []
        for mock in (
            patch("engines5.turn", side_effect=self.agent),
            patch("engines5.installed", return_value=ALL),
            patch("project5.notify", side_effect=lambda: self.alerts.append(1) or "模拟通知"),
        ):
            mock.start()
            self.addCleanup(mock.stop)

    def start(self, **changes):
        self.job = self.m.start(dict(FORM, **changes), None)["active"]

    def drain(self):
        for _ in range(22):
            if not self.m.step():
                return self.m.view()["project"]
        self.fail("unexpected loop")

    def test_mixed_sessions_revise_owner_accept(self):
        self.start(desktop=True)
        self.agent.fault = "revise"
        for _ in range(5):
            self.m.step()
        s = self.m.view()["project"]
        self.assertEqual((s["phase"], s["status"]), ("PLAN", "RUNNING"))
        self.agent.fault = None
        s = self.drain()
        self.assertEqual((s["ticket"]["kind"], s["calls"]), ("final", 8))
        self.assertIn("改进版", s["draft"])
        self.assertEqual(len(self.alerts), 1)
        self.assertEqual(self.agent.calls[:2], [("supervisor", "codex", None), ("main", "opencode", None)])
        self.assertTrue(all(c[2] for c in self.agent.calls[2:]))
        self.m.control(self.job, "accept", s["ticket"]["id"])
        self.assertEqual(self.drain()["status"], "DONE")
        self.assertEqual(Manager(self.root).view()["project"]["status"], "DONE")
        with self.assertRaises(ValueError):
            self.m.control(self.job, "accept", s["ticket"]["id"])

    def test_pause_duplicate_and_safe_restart(self):
        self.start()
        with self.assertRaises(ValueError):
            self.m.start(FORM, None)
        self.m.step()
        self.m.control(self.job, "pause")
        self.assertEqual(self.drain()["calls"], 1)
        self.m.control(self.job, "resume")
        self.m = Manager(self.root)
        self.assertEqual(self.drain()["status"], "PAUSED")
        self.m.control(self.job, "resume")
        self.assertEqual(self.drain()["calls"], 5)

    def test_no_retry_after_crash(self):
        self.start()
        self.agent.fault = "crash"
        with self.assertRaises(KeyboardInterrupt):
            self.m.step()
        self.m = Manager(self.root)
        self.assertEqual(self.drain()["status"], "RECONCILE")
        with self.assertRaises(ValueError):
            self.m.control(self.job, "resume")
        self.assertEqual(len(self.agent.calls), 1)

    def test_lost_reply(self):
        self.start(desktop=True)
        self.agent.fault = "timeout"
        s = self.drain()
        self.assertEqual((s["calls"], s["status"]), (1, "RECONCILE"))
        self.assertNotIn("private value", str(s))
        self.assertEqual(self.alerts, [1])

    def test_review_quote(self):
        self.start()
        self.agent.fault = "quote"
        self.assertEqual(self.drain()["status"], "RECONCILE")

    def test_stale_tag(self):
        self.start()
        self.agent.fault = "stale"
        self.assertEqual(self.drain()["status"], "RECONCILE")

    def test_budget(self):
        self.start(maxCalls=5)
        self.agent.fault = "revise"
        s = self.drain()
        self.assertEqual((s["ticket"]["kind"], s["calls"]), ("budget", 5))
        with self.assertRaises(ValueError):
            self.m.control(self.job, "feedback", s["ticket"]["id"], "再试试")

    def test_elapsed_limit(self):
        self.start()
        with patch("project5.time.time", return_value=self.m.view()["project"]["deadline"]):
            self.assertEqual(self.drain()["ticket"]["kind"], "budget")
        self.assertFalse(self.agent.calls)

    def test_goal_deadline_and_owner_correction(self):
        self.start()
        self.m.step()
        next_check = self.m.view()["project"]["nextCheck"]
        self.agent.fault = "drift"
        with patch("project5.time.time", return_value=next_check + 1):
            s = self.drain()
            self.assertEqual((s["calls"], s["ticket"]["kind"]), (2, "drift"))
            self.assertEqual(self.agent.calls[-1][0], "supervisor")
            self.agent.fault = None
            self.m.control(self.job, "feedback", s["ticket"]["id"], "只做文字清单")
            self.assertEqual(self.drain()["ticket"]["kind"], "final")

    def test_confirm_and_feedback(self):
        self.start(authority="confirm")
        s = self.drain()
        self.assertEqual(s["ticket"]["kind"], "dispatch")
        with self.assertRaises(ValueError):
            self.m.control(self.job, "approve", "bad")
        self.m.control(self.job, "approve", s["ticket"]["id"])
        self.assertEqual(self.drain()["ticket"]["kind"], "final")

    def test_ask_owner_and_resume_same_role(self):
        self.start()
        self.agent.fault = "ask"
        s = self.drain()
        self.assertEqual(s["ticket"]["kind"], "question")
        self.assertEqual(len(self.agent.calls), 1)
        self.m.control(self.job, "feedback", s["ticket"]["id"], "时间是周一下午")
        self.agent.fault = None
        self.assertEqual(self.drain()["ticket"]["kind"], "final")
        self.assertEqual(self.agent.calls[1][2], self.agent.ids["supervisor"])

    def test_pause_while_waiting(self):
        self.start()

        def paused(*args):
            self.m.control(self.job, "pause")
            return self.agent(*args)

        with patch("engines5.turn", side_effect=paused):
            result = self.drain()
        self.assertEqual((result["calls"], result["status"]), (1, "PAUSED"))
        self.m.control(self.job, "resume")
        self.assertEqual(self.drain()["ticket"]["kind"], "final")

    def test_pause_during_owner_question(self):
        self.start()
        self.agent.fault = "ask"

        def pause(*args):
            self.m.control(self.job, "pause")
            return self.agent(*args)

        with patch("engines5.turn", side_effect=pause):
            s = self.drain()
        self.assertEqual(s["status"], "PAUSED")
        with self.assertRaises(ValueError):
            self.m.control(self.job, "feedback", s["ticket"]["id"], "answer")
        self.m.control(self.job, "resume")
        self.assertEqual(self.drain()["status"], "OWNER")
        self.assertEqual(len(self.agent.calls), 1)

    def test_stop_and_new_project_not_old_decision(self):
        self.start(authority="confirm")
        old = self.drain()
        self.m.control(self.job, "stop")
        with self.assertRaises(ValueError):
            self.m.start(FORM, None)
        self.m.start(FORM, self.job)
        with self.assertRaises(ValueError):
            self.m.control(self.job, "approve", old["ticket"]["id"])
        self.assertEqual(self.m.view(self.job)["project"]["status"], "STOPPED")

    def test_notify_send_does_not_include_material(self):
        import project5
        import subprocess

        self.start(desktop=True, authority="confirm")
        for _ in range(3):
            self.m.step()
        with patch("subprocess.run", return_value=subprocess.CompletedProcess([], 1)) as sender:
            self.assertIn("失败", NOTIFY())
            self.assertNotIn(FORM["source"], str(sender.call_args))
            self.assertNotIn(FORM["name"], str(sender.call_args))
            self.assertEqual(sender.call_args.args[0][0], "/usr/bin/notify-send")
        self.assertFalse(project5.notify is NOTIFY)

    def test_permissions_and_inputs(self):
        for item in [
            dict(main="arbitrary"),
            dict(goal=" "),
            dict(maxCalls=True),
            dict(minutes=0),
            dict(interval=-1),
            dict(supervisorModel="-x"),
            dict(authority="shell"),
            dict(consent=False),
        ]:
            with self.subTest(item=item), self.assertRaises(ValueError):
                validate(dict(FORM, **item), ALL)
        with self.assertRaises(ValueError):
            validate(FORM, dict(ALL, codex=False))

    def test_storage_change_blocks_dispatch(self):
        self.start()
        f = self.root / ("job-" + self.job) / "state.json"
        data = json.loads(f.read_bytes())
        data["state"]["calls"] = 0
        data["state"]["config"]["goal"] = "different"
        f.write_text(json.dumps(data))
        with self.assertRaises(ValueError):
            self.m.step()
        with self.assertRaises(ValueError):
            Manager(self.root)
        self.assertFalse(self.agent.calls)

    def server(self):
        srv = launch.serve(self.m)
        self.addCleanup(srv.server_close)
        self.addCleanup(srv.shutdown)
        threading.Thread(target=srv.serve_forever, daemon=True).start()
        return srv

    def test_reject_foreign_origin_or_missing_key(self):
        srv = self.server()
        for origin, key in [("https://example.org", srv.key), ("http://" + srv.host, "")]:
            conn = http.client.HTTPConnection(srv.host, timeout=3)
            conn.request(
                "POST",
                "/api/start",
                "{}",
                {"Origin": origin, "X-OSAS": key, "Content-Type": "application/json"},
            )
            self.assertEqual(conn.getresponse().status, 403)
            conn.close()
        self.assertFalse(self.m.active)

    def test_browser(self):
        srv = self.server()
        self.m.run()
        self.addCleanup(self.m.close)
        with sync_playwright() as pw:
            browser = pw.chromium.launch()
            p = browser.new_page(viewport={"width": 1440, "height": 1024})
            p.set_default_timeout(5500)
            errors = []
            p.on("pageerror", lambda e: errors.append(e))
            p.goto("http://" + srv.host + "/#" + srv.key)
            expect(p.locator("#health")).to_have_text("本机已连接")
            p.click("#sample")
            p.uncheck("[name=strict]")  # Legacy protocol remains selectable outside Worktree.
            p.select_option("[name=main]", "opencode")
            expect(p.locator("#start")).to_be_disabled()
            p.check("[name=consent]")
            p.click("#start")
            expect(p.locator("#approve")).to_be_visible()
            p.click("#approve")
            expect(p.locator("#accept")).to_be_visible()
            expect(p.locator("#draft")).to_contain_text("交接清单")
            with p.expect_download() as download:
                p.click("#download")
            self.assertIn("交接清单", download.value.path().read_text())
            p.click("#accept")
            expect(p.locator("#badge")).to_have_text("已交付")
            p.reload()
            expect(p.locator("#badge")).to_have_text("已交付")
            p.set_viewport_size({"width": 375, "height": 812})
            self.assertEqual(p.evaluate("document.documentElement.scrollWidth"), 375)
            self.assertFalse(errors)
            browser.close()


class TestEngines(unittest.TestCase):
    def test_codex_reject_tool_even_with_metadata(self):
        sid = str(uuid.uuid4())
        rows = [
            dict(type="thread.started", thread_id=sid),
            dict(
                type="item.completed",
                item=dict(
                    type="error",
                    message="Model metadata for `stub` not found. Defaulting to fallback metadata; this can degrade performance and cause issues.",
                ),
            ),
            dict(type="turn.started"),
            dict(type="item.completed", item=dict(type="agent_message", text="ok")),
            dict(type="turn.completed"),
        ]

        def parse():
            return engines5.parse("codex", "\n".join(map(json.dumps, rows)).encode(), sid)

        self.assertEqual(parse(), (sid, "ok"))
        rows.insert(3, dict(type="item.completed", item=dict(type="command_execution")))
        with self.assertRaises(ValueError):
            parse()

    def test_opencode_missing_session_never_creates(self):
        with (
            patch("engines5.shutil.which", return_value="/mock/opencode"),
            patch("engines5.invoke", return_value=b"[]") as invoke,
        ):
            with self.assertRaisesRegex(ValueError, "MISSING_SESSION"):
                engines5.turn(Path.cwd(), "opencode", "", "ses_123456789", "hello", 5, lambda: False)
        self.assertEqual(invoke.call_count, 1)
        self.assertIn("list", invoke.call_args.args[0])

    def test_codex_tolerates_benign_config_warnings(self):
        sid = str(uuid.uuid4())
        warn = lambda message: dict(
            type="item.completed", item=dict(type="error", message=message)
        )
        rows = [
            dict(type="thread.started", thread_id=sid),
            warn("`[features].multi_agent` is deprecated. It still controls the V1 fallback."),
            warn(
                "Codex is ignoring 2 unrecognized configuration settings. Check for typos or "
                "deprecated settings.\n  user (/tmp/config.toml): `disable_response_storage` is ignored."
            ),
            warn("`[features].multi_agent` is deprecated. It still controls the V1 fallback."),
            warn("Codex is ignoring 2 unrecognized configuration settings. Check for typos or deprecated settings."),
            dict(type="turn.started"),
            dict(type="item.completed", item=dict(type="agent_message", text="ok")),
            dict(type="turn.completed"),
        ]
        parse = lambda: engines5.parse("codex", "\n".join(map(json.dumps, rows)).encode(), sid)
        self.assertEqual(parse(), (sid, "ok"))
        rows.insert(6, warn("model overloaded"))
        with self.assertRaises(ValueError):
            parse()

    def test_claude_binding_and_denials(self):
        sid = str(uuid.uuid4())
        obj = dict(
            type="result", subtype="success", is_error=False, num_turns=1, session_id=sid, result="OK"
        )
        with self.assertRaises(ValueError):
            engines5.parse("claude", json.dumps(obj), str(uuid.uuid4()))
        with self.assertRaises(ValueError):
            engines5.parse("claude", json.dumps(dict(obj, permission_denials=["any"])), sid)
