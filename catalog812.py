"""CLI model discovery only: no prompts, account enumeration or project arguments."""

import codecs
import os
import re
import shutil
import subprocess
import tempfile
import threading
import time
from pathlib import Path

import engines5
from catalogstream import codex_models
from modelids812 import add_model


COMMANDS = {
    "codex": ["debug", "models"],
    "opencode": ["models", "--standalone"],
    "claude": ["--help"],
}


def _lines(chunks):
    # A malformed line cannot make us accumulate the entire CLI output.
    line = ""
    for chunk in codecs.iterdecode(chunks, "utf-8"):
        pieces = chunk.split("\n")
        for i, piece in enumerate(pieces):
            if line is not None:
                line = line + piece if len(line) + len(piece) <= 65536 else None
            if i < len(pieces) - 1:
                if line is not None:
                    yield line.rstrip("\r")
                line = ""
    if line:
        yield line


def read_models(engine, chunks):
    if engine == "codex":
        return codex_models(chunks)
    models = {}
    aliases = False
    done = False
    for line in _lines(chunks):
        if engine == "opencode":
            add_model(models, engine, line)
        elif not done:
            # Claude only documents aliases in the --model section of its help.
            if aliases and line.lstrip().startswith("-"):
                done = True
                continue
            if not aliases:
                aliases = bool(re.match(r"^\s*--model\s+<model>", line))
            if aliases:
                for alias in re.findall(r"""['"]([a-z0-9-]+)['"]""", line):
                    add_model(models, engine, alias)
    return list(models)


def parse(engine, raw):
    return read_models(engine, (raw[i:i+65536] for i in range(0, len(raw), 65536)))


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
            models = engines5.invoke(
                [exe, *COMMANDS[engine]], Path(tmp), env, b"", time.monotonic() + 10, lambda: False,
                consume=lambda chunks: read_models(engine, chunks),
            )
        if models:
            source = {
                "codex": "Codex 模型目录",
                "opencode": "OpenCode 模型目录",
                "claude": "Claude CLI 帮助中的别名（非完整列表）",
            }
            return dict(models=models, source=source[engine])
    except TimeoutError:
        return dict(models=[], source="模型目录查询超时，可刷新或手填")
    except (ValueError, RecursionError) as exc:
        reason = "CLI 退出异常" if str(exc) == "CLI_EXIT" else "模型目录格式无效"
        return dict(models=[], source=reason + "，可刷新或手填")
    except (OSError, KeyError, TypeError, subprocess.SubprocessError):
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
