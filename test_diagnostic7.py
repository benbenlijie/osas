"""Fault injection from the shape of dogfood run 01, no raw live data."""

import json
from pathlib import Path
import tempfile
import uuid
from unittest.mock import patch

import pytest

import engines5
from job6 import sha
from project5 import Manager
from test_project5 import FORM, ALL


def stream(sid):
    return [
        dict(type="thread.started", thread_id=sid),
        dict(type="turn.started"),
        *[dict(type="error", message="unit-test-sensitive-detail") for _ in range(4)],
        dict(type="item.completed", item=dict(type="agent_message", text="  message body  ")),
        dict(type="turn.completed"),
    ]


def wire(rows):
    return b"\n".join(json.dumps(row).encode() for row in rows) + b"\n"


def test_mixed_events_do_not_promote_or_leak():
    sid = str(uuid.uuid4())
    raw = wire(stream(sid))
    with pytest.raises(engines5.CodexStreamError) as err:
        engines5.parse("codex", raw, sid)
    assert str(err.value) == "CODEX_STREAM_ERROR"
    assert err.value.diagnostic == dict(
        stdoutSha=sha(raw), errorCount=4, completedMessageSha=sha(b"message body")
    )
    assert "unit-test-sensitive-detail" not in repr(err.value)


@pytest.mark.parametrize(
    "fault", ["thread", "short", "tool", "duplicate", "after", "unknown", "empty", "oversize", "nil"]
)
def test_no_message_hash_if_ambiguous(fault):
    sid = str(uuid.uuid4())
    rows = stream(sid)
    if fault == "thread":
        sid = str(uuid.uuid4())
    if fault == "short":
        rows.pop()
    if fault == "tool":
        rows.insert(-2, dict(type="item.completed", item=dict(type="command_execution")))
    if fault == "duplicate":
        rows.insert(-2, rows[-2])
    if fault == "after":
        rows.append(rows[2])
    if fault == "unknown":
        rows.append(dict(type="unrecognized"))
    if fault == "empty":
        rows[-2]["item"]["text"] = "  "
    if fault == "oversize":
        rows[-2]["item"]["text"] = "X" * 60001
    if fault == "nil":
        rows[0]["thread_id"] = str(uuid.UUID(int=0))
    with pytest.raises(engines5.CodexStreamError) as err:
        engines5.parse("codex", wire(rows), sid)
    assert err.value.diagnostic["completedMessageSha"] is None


def test_duplicate_keys_in_codex_events_rejected():
    raw = wire(stream(str(uuid.uuid4()))).replace(
        b'"type": "error"', b'"type":"item.completed","type":"error"'
    )
    with pytest.raises(ValueError):
        engines5.parse("codex", raw, None)


def test_mixed_events_reconcile_without_resend_or_implicit_recovery():
    raw = wire(stream(str(uuid.uuid4())))
    with (
        tempfile.TemporaryDirectory() as temp,
        patch("engines5.installed", return_value=ALL),
        patch("engines5.turn", side_effect=lambda *args: engines5.parse("codex", raw, None)) as turn,
    ):
        root = Path(temp).resolve()
        m = Manager(root)
        m.start(FORM, None)
        assert m.step() and not m.step()
        s = m.view()["project"]
        assert s["status"] == "RECONCILE" and s["pending"]["phase"] == "GOAL"
        assert (
            s["diagnostic"]["completedMessageSha"] == sha(b"message body")
            and s["diagnostic"]["errorCount"] == 4
        )
        assert "unit-test-sensitive-detail" not in repr(s) and "message body" not in repr(s)
        assert not s["receipts"] and not s["ticket"] and not s["sessions"]
        restored = Manager(root)
        assert restored.view()["project"] == s and not restored.step()
        for action in ("resume", "approve", "accept", "execute", "recheck"):
            with pytest.raises(ValueError):
                restored.control(s["id"], action)
        assert turn.call_count == 1


@pytest.mark.parametrize("raw,code", [
    (b"", "EMPTY_REPLY"),
    (b"not-json", "INVALID_JSON"),
    (b'{"type":"unexpected"}', "INVALID_REPLY"),
    (wire(stream(str(uuid.uuid4()))[:1]), "SESSION_MISMATCH"),
])
def test_parse_failure_has_only_safe_counters(tmp_path, raw, code):
    with (
        patch("engines5.shutil.which", return_value="/fake/codex"),
        patch("agent8.settings", return_value=[]),
        patch("engines5.invoke", return_value=raw),
        pytest.raises(engines5.CliFailure) as error,
    ):
        engines5.turn(tmp_path, "codex", "demo", str(uuid.uuid4()), "private", 1, lambda: False)
    assert error.value.facts == dict(stage="parse", code=code, outputBytes=len(raw))


def test_nonzero_exit_reports_only_classification(tmp_path):
    import sys
    import time

    body = wire([dict(type="thread.started", thread_id="private"),
                 dict(type="turn.failed", error=dict(message="stream disconnected private-detail"))])
    with pytest.raises(engines5.CliFailure) as error:
        engines5.invoke([sys.executable, "-IBc", "import sys;sys.stdout.buffer.write(sys.stdin.buffer.read());sys.exit(7)"],
                        tmp_path, {}, body, time.monotonic()+5, lambda: False)
    assert error.value.facts == dict(stage="process", code="CLI_EXIT", exitCode=7, outputBytes=len(body),
                                    lastEvent="turn.failed", hint="TRANSPORT")
    assert "private" not in repr(error.value)


@pytest.mark.parametrize("case", ["missing", "config", "io"])
def test_cli_setup_failures_are_sanitized(tmp_path, case):
    with (
        patch("engines5.shutil.which", return_value=None if case == "missing" else "/fake/codex"),
        patch("agent8.settings", side_effect=ValueError("private") if case == "config" else None, return_value=[]),
        patch("engines5.invoke", side_effect=OSError(13, "private")) as invoke,
        pytest.raises(engines5.CliFailure) as error,
    ):
        engines5.turn(tmp_path, "codex", "demo", None, "private", 1, lambda: False)
    assert "private" not in repr(error.value.facts)
    assert error.value.facts["code"] == {"missing":"MISSING_ENGINE", "config":"CLI_CONFIG", "io":"CLI_IO"}[case]
    assert invoke.call_count == int(case == "io")
