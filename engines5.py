"""Alpha 5 text turns. Fixed local CLIs only. Input is always sent via stdin."""

import hashlib
import json
import os
from pathlib import Path
import re
import shutil
import signal
import subprocess
import time
import uuid

from channel import response, check
from supervise4 import unique_fields


LABELS = {"codex": "Codex", "opencode": "OpenCode", "claude": "Claude Code"}


class CodexStreamError(ValueError):
    def __init__(self, stdout_sha, error_count, completed_message_sha, candidate=None):
        super().__init__("CODEX_STREAM_ERROR")
        # Only for the private reconciliation file. Never expose in diagnostics.
        self.candidate = candidate
        self.diagnostic = {
            "stdoutSha": stdout_sha,
            "errorCount": error_count,
            "completedMessageSha": completed_message_sha,
        }


def installed():
    return {name: shutil.which(name) is not None for name in LABELS}


def session_id(engine, value):
    if engine == "opencode":
        check(isinstance(value, str) and re.fullmatch("ses_[A-Za-z0-9_-]{8,120}", value), "BAD_SESSION")
    else:
        parsed = uuid.UUID(value)
        check(parsed.int and str(parsed) == value, "BAD_SESSION")
    return value


def _reject_codex_constant(_):
    raise ValueError("INVALID_CODEX_JSONL")


def _codex_event(line):
    try:
        event = json.loads(
            line.decode("utf-8"),
            object_pairs_hook=unique_fields,
            parse_constant=_reject_codex_constant,
        )
    except (ValueError, RecursionError):
        raise ValueError("INVALID_CODEX_JSONL") from None
    if not isinstance(event, dict):
        raise ValueError("INVALID_CODEX_JSONL")
    return event


_BENIGN_NOTICES = (
    re.compile(
        r"Model metadata for `[^`\n]+` not found\. Defaulting to fallback metadata; "
        r"this can degrade performance and cause issues\."
    ),
    re.compile(r"`\[features\]\.[A-Za-z0-9_]+` is deprecated\..*", re.S),
    re.compile(r"Codex is ignoring \d+ unrecognized configuration settings\..*", re.S),
)


def _benign_notice(event):
    if event.get("type") != "item.completed":
        return False
    item = event.get("item")
    if not isinstance(item, dict) or item.get("type") != "error":
        return False
    message = item.get("message")
    return (
        isinstance(message, str)
        and len(message) <= 4000
        and any(pattern.fullmatch(message) for pattern in _BENIGN_NOTICES)
    )


def _completed_message_sha(events, expected):
    if (
        len(events) < 5
        or events[0].get("type") != "thread.started"
        or events[1].get("type") != "turn.started"
        or any(event.get("type") != "error" for event in events[2:-2])
        or events[-2].get("type") != "item.completed"
        or events[-1].get("type") != "turn.completed"
    ):
        return None
    sid = events[0].get("thread_id")
    if not isinstance(sid, str) or (expected and sid != expected):
        return None
    try:
        parsed = uuid.UUID(sid)
    except ValueError:
        return None
    if not parsed.int or str(parsed) != sid:
        return None
    item = events[-2].get("item")
    if not isinstance(item, dict) or item.get("type") != "agent_message":
        return None
    text = item.get("text")
    if not isinstance(text, str):
        return None
    text = text.strip()
    if not 0 < len(text) <= 60000:
        return None
    try:
        return hashlib.sha256(text.encode("utf-8")).hexdigest()
    except UnicodeEncodeError:
        return None


def parse(engine, raw, expected):
    if engine == "codex":
        # Validate the entire original stream before any metadata filtering.
        lines = raw.splitlines()
        events = [_codex_event(line) for line in lines]
        error_count = sum(event.get("type") == "error" for event in events)
        if error_count:
            message_sha = _completed_message_sha(events, expected)
            raise CodexStreamError(
                hashlib.sha256(raw).hexdigest(),
                error_count,
                message_sha,
                events[-2]["item"]["text"].strip() if message_sha and expected else None,
            )

        # Codex 0.172 prints benign startup notices as item.completed/error items
        # (model metadata fallback, deprecated feature flags, ignored settings).
        # Drop only these known notices; model errors, tool items and other
        # events still reach the strict response() parser below.
        kept = [line for line, event in zip(lines, events) if not _benign_notice(event)]
        raw = b"\n".join(kept)
        sid, text = response(raw, expected, lambda _: None)
    elif engine == "claude":
        obj = json.loads(raw, object_pairs_hook=unique_fields)
        check(
            obj["type"] == "result"
            and obj["subtype"] == "success"
            and obj["is_error"] is False
            and obj.get("num_turns") == 1
            and not obj.get("permission_denials"),
            "CLAUDE_ERROR",
        )
        sid, text = obj["session_id"], obj["result"]
    else:
        rows = [
            json.loads(line, object_pairs_hook=unique_fields) for line in raw.splitlines() if line.strip()
        ]
        rows = [e for e in rows if e["type"] != "reasoning"]
        check([e["type"] for e in rows] == ["step_start", "text", "step_finish"], "OPENCODE_EVENTS")
        sid = rows[0]["sessionID"]
        check(
            all(
                r["sessionID"] == r["part"]["sessionID"] == sid
                and r["part"]["messageID"] == rows[0]["part"]["messageID"]
                for r in rows
            )
            and rows[-1]["part"]["reason"] == "stop",
            "OPENCODE_MISMATCH",
        )
        text = rows[1]["part"]["text"]
    check(not expected or sid == expected, "SESSION_MISMATCH")
    check(isinstance(text, str) and 0 < len(text.strip()) <= 60000, "INVALID_TEXT")
    return session_id(engine, sid), text.strip()


class RequestGuard:
    """One CLI turn. Output is evidence of I/O only; it never renews a deadline."""

    def __init__(self, tag, cutoff, shutdown):
        self.tag = tag
        self.cutoff = cutoff
        self.shutdown = shutdown
        self.last_output = None

    def __call__(self):
        return self.shutdown.is_set() or time.time() >= self.cutoff


def invoke(argv, cwd, env, body, deadline, cancelled):
    if cancelled() or time.monotonic() >= deadline:
        raise TimeoutError("NOT_STARTED")
    proc = subprocess.Popen(
        argv,
        cwd=cwd,
        env=env,
        stdin=subprocess.PIPE,
        stdout=subprocess.PIPE,
        stderr=subprocess.DEVNULL,
        start_new_session=True,
    )
    seen = 0
    finished = False
    try:
        while True:
            left = deadline - time.monotonic()
            if left <= 0 or cancelled():
                raise TimeoutError("INTERRUPTED")
            try:
                raw, _ = proc.communicate(body, timeout=min(left, 0.5))
            except subprocess.TimeoutExpired as exc:
                # communicate retries expose cumulative stdout, not a fresh chunk.
                size = len(exc.output or b"")
                check(size <= 4_000_000, "CLI_EXIT")
                if size > seen and isinstance(cancelled, RequestGuard):
                    cancelled.last_output = time.time()
                seen = size
                body = None
                continue
            finished = True
            if len(raw) > seen and isinstance(cancelled, RequestGuard):
                cancelled.last_output = time.time()
            if time.monotonic() >= deadline or cancelled():
                raise TimeoutError("INTERRUPTED")
            break
        check(proc.returncode == 0 and len(raw) <= 4_000_000, "CLI_EXIT")
        return raw
    finally:
        # A child may hold the pipe open after the CLI leader has exited.
        if not finished:
            try:
                os.killpg(proc.pid, signal.SIGKILL)
            except ProcessLookupError:
                pass
        proc.wait()
        proc.stdin.close()
        proc.stdout.close()


def turn(folder, engine, model, sid, prompt, timeout, cancelled, *, tree_mode=False, private_handoff=False):
    """No arbitrary argv, workspace or environment settings from browser or agent."""
    check(engine in LABELS and folder.resolve() == folder and folder.is_dir(), "INVALID_ENGINE_OR_PATH")
    if sid:
        session_id(engine, sid)
    exe = shutil.which(engine)
    check(exe and Path(exe).is_absolute(), "MISSING_ENGINE")
    until = time.monotonic() + timeout
    env = os.environ.copy()
    env["OSAS_INTERNAL_AGENT"] = "1"
    for key in (
        "CODEX_THREAD_ID",
        "CLAUDECODE",
        "OPENCODE_SERVER",
        "OPENCODE_SERVER_URL",
        "GIT_DIR",
        "GIT_WORK_TREE",
        "GIT_INDEX_FILE",
    ):
        env.pop(key, None)
    opt = ["--model", model] if model else []
    if engine == "codex":
        flags = [
            arg
            for feature in (
                "apps",
                "hooks",
                "multi_agent",
                "plugins",
                "shell_tool",
                "unified_exec",
                "image_generation",
                "view_image",
                "goals",
            )
            for arg in ("--disable", feature)
        ]
        argv = [
            exe,
            "exec",
            "--sandbox",
            "read-only",
            "--json",
            "-c",
            'web_search="disabled"',
            *flags,
            *opt,
        ]
        # A managed Codex must never call its own controller via a registered MCP server.
        import agent8

        argv.extend(agent8.settings())
        if private_handoff:
            check(tree_mode and sid, "INVALID_HANDOFF")
            argv += ["--cd", str(folder)]
        if sid:
            argv += ["resume", sid]
        argv.append("-")
    elif engine == "opencode":
        env.update(
            OPENCODE_DISABLE_AUTOUPDATE="true",
            OPENCODE_DISABLE_PROJECT_CONFIG="true",
            OPENCODE_DISABLE_EXTERNAL_SKILLS="true",
            OPENCODE_DISABLE_DEFAULT_PLUGINS="true",
            OPENCODE_CONFIG_CONTENT=json.dumps(
                {
                    "permission": {"*": "deny"},
                    "agent": {
                        "osas5": {
                            "mode": "primary",
                            "description": "OSAS text only",
                            "permission": {"*": "deny"},
                        }
                    },
                }
            ),
        )
        argv = [exe, "run", "--standalone", "--format", "json", "--agent", "osas5", *opt]
        if sid:
            # `run --session` can create missing sessions; do not use a missing binding.
            listing = invoke(
                [exe, "session", "list", "--standalone", "--format", "json"],
                folder,
                env,
                b"",
                until,
                cancelled,
            )
            check(
                sum(r["id"] == sid and r["directory"] == str(folder) for r in json.loads(listing)) == 1,
                "MISSING_SESSION",
            )
            argv += ["--session", sid]
        else:
            argv += ["--title", "OSAS " + folder.name]
    else:
        argv = [
            exe,
            "-p",
            "--safe-mode",
            "--restricted",
            "--strict-mcp-config",
            "--tools",
            "",
            "--output-format",
            "json",
            *opt,
        ]
        if sid:
            argv += ["--resume", sid]
    raw = invoke(argv, folder, env, prompt.encode(), until, cancelled)
    return parse(engine, raw, sid)
