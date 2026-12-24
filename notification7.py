"""OSAS desktop decision reminders, extracted from Alpha 6.1 project5."""

import subprocess


def notify():
    # Never send user material or agent-generated text to the lock screen.
    try:
        result = subprocess.run(
            [
                "/usr/bin/notify-send",
                "-a",
                "OSAS",
                "OSAS · 等待处理",
                "项目需要你确认。请回到本机 OSAS 查看。",
            ],
            capture_output=True,
            timeout=5,
        )
        if not result.returncode:
            return "已请求桌面通知，未确认送达"
    except (OSError, subprocess.TimeoutExpired):
        pass
    return "桌面通知失败，请查看本页"


def test_notification() -> str:
    try:
        result = subprocess.run(
            [
                "/usr/bin/notify-send",
                "-a",
                "OSAS",
                "OSAS · 通知测试",
                "这是本机测试，不涉及项目操作。",
            ],
            capture_output=True,
            timeout=5,
        )
        if result.returncode == 0:
            return "已请求测试通知，请检查本机桌面。"
    except (OSError, subprocess.TimeoutExpired):
        pass
    return "测试通知失败，请检查本机通知服务。"
