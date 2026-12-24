"""Desktop self-check: no live notifications or provider calls in this test suite."""

import http.client
import subprocess
import threading
from unittest.mock import patch

import pytest
from playwright.sync_api import expect, sync_playwright

import launch
import notification7
from project5 import Manager
from test_project5 import FORM, ALL


@pytest.mark.parametrize(
    "result", [0, 3, PermissionError("private detail"), subprocess.TimeoutExpired("sensitive", 5)]
)
def test_fixed_request_no_retry(result):
    with patch("notification7.subprocess.run") as sender:
        if isinstance(result, Exception):
            sender.side_effect = result
        else:
            sender.return_value = subprocess.CompletedProcess([], result)
        reply = notification7.test_notification()
        sender.assert_called_once_with(
            ["/usr/bin/notify-send", "-a", "OSAS", "OSAS · 通知测试", "这是本机测试，不涉及项目操作。"],
            capture_output=True,
            timeout=5,
        )
        assert reply == (
            "已请求测试通知，请检查本机桌面。" if result == 0 else "测试通知失败，请检查本机通知服务。"
        )


def test_no_untrusted_body_or_task(tmp_path):
    m = Manager(tmp_path)
    srv = launch.serve(m)
    threading.Thread(target=srv.serve_forever, daemon=True).start()

    def request(key, body):
        conn = http.client.HTTPConnection(srv.host, timeout=5)
        try:
            conn.request(
                "POST",
                "/api/test-notification",
                body,
                {"Content-Type": "application/json", "Origin": "http://" + srv.host, "X-OSAS": key},
            )
            return conn.getresponse().status
        finally:
            conn.close()

    try:
        with (
            patch("notification7.test_notification", return_value="fixed") as fn,
            patch("engines5.installed", return_value=ALL),
            patch("engines5.turn") as turn,
        ):
            assert request("", "{}") == 403
            assert request(srv.key, '{"body":"arbitrary"}') == 409
            fn.assert_not_called()
            assert request(srv.key, "{}") == 200 and m.active is None
            m.start(FORM, None)
            assert request(srv.key, "{}") == 409
            fn.assert_called_once_with()
            turn.assert_not_called()
    finally:
        srv.shutdown()
        srv.server_close()


def test_browser_explicit_probe_only(tmp_path):
    m = Manager(tmp_path)
    srv = launch.serve(m)
    threading.Thread(target=srv.serve_forever, daemon=True).start()
    try:
        with (
            patch("notification7.test_notification", return_value="测试通知失败，请检查本机通知服务。") as fn,
            patch("project5.os.access", return_value=True),
            patch("engines5.turn") as turn,
            sync_playwright() as pw,
        ):
            browser = pw.chromium.launch()
            p = browser.new_page()
            p.goto("http://" + srv.host + "/#" + srv.key)
            expect(p.locator("#probe")).to_be_enabled()
            fn.assert_not_called()
            p.click("#probe")
            expect(p.locator("#desktopNote")).to_contain_text("测试通知失败")
            fn.assert_called_once_with()
            turn.assert_not_called()
            assert not m.active
            assert not p.is_checked("[name=consent]") and not p.is_checked("[name=desktop]")
            browser.close()
    finally:
        srv.shutdown()
        srv.server_close()
