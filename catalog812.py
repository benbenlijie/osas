"""CLI model discovery only: no prompts, account enumeration or project arguments."""

import json
import os
import re
import shutil
import subprocess
import tempfile
import threading
import time
from pathlib import Path

import engines5
from modelids812 import candidates


COMMANDS = {
    "codex": ["debug", "models"],
    "opencode": ["models", "--standalone"],
    "claude": ["--help"],
}


def parse(engine, raw):
    text = raw.decode("utf-8")
    if engine == "codex":
        rows = json.loads(text)["models"]
        return candidates(
            engine,
            [
                r.get("slug")
                for r in rows
                if isinstance(r, dict)
                and r.get("visibility") == "list"
                and r.get("supported_in_api") is not False
            ],
        )
    if engine == "opencode":
        return candidates(engine, text.splitlines())
    # Claude Code has no complete list command. Only show aliases documented by this CLI.
    match = re.search(r"^\s*--model\s+<model>(.*?)(?=\n\s*-|\Z)", text, re.M | re.S)
    return candidates(engine, re.findall(r"['\"]([a-z0-9-]+)['\"]", match[1]) if match else [])


def discover(engine):
    if engine not in COMMANDS:
        raise ValueError("不支持的引擎")
    exe = shutil.which(engine)
    if not exe or not os.path.isabs(exe):
        return dict(models=[], source="未找到本机 CLI")
    env = {
        k: v
        for k, v in os.environ.items()
        if not k.startswith("GIT_")
        and k
        not in (
            "CODEX_THREAD_ID",
            "CLAUDECODE",
            "OPENCODE_SERVER",
            "OPENCODE_SERVER_URL",
            "OPENCODE_CONFIG_CONTENT",
        )
    }
    env.update(
        NO_COLOR="1",
        OPENCODE_DISABLE_AUTOUPDATE="true",
        OPENCODE_DISABLE_PROJECT_CONFIG="true",
        OPENCODE_DISABLE_EXTERNAL_SKILLS="true",
        OPENCODE_DISABLE_DEFAULT_PLUGINS="true",
    )
    try:
        with tempfile.TemporaryDirectory() as tmp:
            raw = engines5.invoke(
                [exe, *COMMANDS[engine]], Path(tmp), env, b"", time.monotonic() + 10, lambda: False
            )
        models = parse(engine, raw)
        if models:
            source = {
                "codex": "Codex 模型目录",
                "opencode": "OpenCode 模型目录",
                "claude": "Claude CLI 帮助中的别名（非完整列表）",
            }
            return dict(models=models, source=source[engine])
    except (OSError, ValueError, KeyError, TypeError, RecursionError, subprocess.SubprocessError):
        pass
    return dict(models=[], source="未取得模型列表，可刷新或手填")


class Catalog:
    def __init__(self):
        self.locks = {k: threading.Lock() for k in COMMANDS}
        self.cache = {}

    def get(self, engine, refresh=False):
        if type(engine) is not str or engine not in COMMANDS or type(refresh) is not bool:
            raise ValueError("引擎或刷新参数无效")
        with self.locks[engine]:
            stamp, data = self.cache.get(engine, (0, None))
            if data is None or time.monotonic() - stamp >= (2 if refresh else 300 if data["models"] else 15):
                data = discover(engine)
                self.cache[engine] = time.monotonic(), data
            return data
