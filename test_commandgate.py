"""Owner acceptance for the dynamic command tool protocol and permission gate."""

import subprocess
from pathlib import Path
from unittest.mock import patch

import pytest

from commandgate import (
    APPROVAL_SECONDS,
    TOOL,
    freeze_policy,
    issue_approval,
    run_approved,
    sandbox_command,
    snapshot_digest,
    validate_call,
    verify_approval,
    verify_policy,
)


JOB = "a" * 24
SNAPSHOT = "b" * 64
FILES = {"hello.txt": "hi\n", "docs/note.md": "readme\n"}


def policy(**extra):
    return freeze_policy(enabled=True, **extra)


def request(pol=None, **extra):
    call = {"tool": TOOL, "argv": ["python3", "-c", "print(1)"], "cwd": "", "seconds": 5}
    call.update(extra)
    context = {"role": "main", "phase": "WORK", "used": 0}
    return validate_call(pol or policy(), context, call)


def ticket(pol=None, req=None):
    pol = pol or policy()
    req = req or request(pol)
    return issue_approval(pol, JOB, snapshot_digest(FILES), req, now=1000.0)


def test_policy_defaults_deny_and_validation_is_strict():
    default = freeze_policy()
    assert default["enabled"] is False
    assert default["max_seconds"] == 30
    assert default["max_output"] == 8192
    assert default["max_calls"] == 5
    assert default["network"] is False
    assert len(default["policySha"]) == 64
    assert verify_policy(default) == default

    for bad in (
        dict(enabled=1),
        dict(max_seconds=0),
        dict(max_seconds=121),
        dict(max_seconds=True),
        dict(max_output=255),
        dict(max_output=65537),
        dict(max_calls=0),
        dict(max_calls=51),
        dict(max_calls=True),
        dict(network=0),
    ):
        with pytest.raises(ValueError):
            freeze_policy(**bad)

    for mutate in (
        lambda p: p.update(enabled=False),
        lambda p: p.update(max_calls=99),
        lambda p: p.update(policySha="0" * 64),
        lambda p: p.update(extra=1),
        lambda p: p.pop("network"),
    ):
        changed = freeze_policy(enabled=True)
        mutate(changed)
        with pytest.raises(ValueError):
            verify_policy(changed)


def test_validate_call_enforces_role_phase_budget_and_protocol_fields():
    pol = policy(max_calls=2)
    context = {"role": "main", "phase": "WORK", "used": 0}
    call = {"tool": TOOL, "argv": ["echo", "hello world"]}
    req = validate_call(pol, context, call)
    assert req["argv"] == ["echo", "hello world"]
    assert req["cwd"] == ""
    assert req["seconds"] == 30
    assert len(req["requestSha"]) == 64
    assert req != validate_call(pol, context, dict(call, argv=["echo", "other"]))

    for bad_context in (
        {"role": "supervisor", "phase": "WORK", "used": 0},
        {"role": "main", "phase": "REVIEW", "used": 0},
        {"role": "main", "phase": "WORK", "used": 2},
        {"role": "main", "phase": "WORK", "used": True},
        {"role": "main", "phase": "WORK", "used": -1},
        {"role": "main", "phase": "WORK"},
        {"role": "main", "phase": "WORK", "used": 0, "extra": 1},
    ):
        with pytest.raises(ValueError):
            validate_call(pol, bad_context, call)

    with pytest.raises(ValueError):
        validate_call(freeze_policy(), context, call)

    for bad_call in (
        {"tool": "run_tests", "argv": ["echo"]},
        {"tool": TOOL},
        {"tool": TOOL, "argv": []},
        {"tool": TOOL, "argv": "echo hi"},
        {"tool": TOOL, "argv": ["", "x"]},
        {"tool": TOOL, "argv": ["echo", 1]},
        {"tool": TOOL, "argv": ["echo", "bad\x00arg"]},
        {"tool": TOOL, "argv": ["echo"] * 65},
        {"tool": TOOL, "argv": ["echo", "x" * 1025]},
        {"tool": TOOL, "argv": ["echo", "x" * 4095]},
        {"tool": TOOL, "argv": ["echo"], "shell": True},
        {"tool": TOOL, "argv": ["echo"], "env": {"A": "B"}},
        {"tool": TOOL, "argv": ["echo"], "cwd": "/tmp"},
        {"tool": TOOL, "argv": ["echo"], "cwd": "a/../b"},
        {"tool": TOOL, "argv": ["echo"], "cwd": "./a"},
        {"tool": TOOL, "argv": ["echo"], "cwd": "a//b"},
        {"tool": TOOL, "argv": ["echo"], "cwd": "a\\b"},
        {"tool": TOOL, "argv": ["echo"], "cwd": "a/" + "x" * 200},
        {"tool": TOOL, "argv": ["echo"], "seconds": 0},
        {"tool": TOOL, "argv": ["echo"], "seconds": 31},
        {"tool": TOOL, "argv": ["echo"], "seconds": True},
        {"tool": TOOL, "argv": ["echo"], "seconds": 1.5},
    ):
        with pytest.raises(ValueError):
            validate_call(pol, context, bad_call)

    req2 = validate_call(pol, context, {"tool": TOOL, "argv": ["echo"], "cwd": "docs/sub", "seconds": 1})
    assert req2["cwd"] == "docs/sub" and req2["seconds"] == 1


def test_approval_is_single_use_and_bound_to_all_context():
    pol = policy()
    req = request(pol)
    snap = snapshot_digest(FILES)
    issued = issue_approval(pol, JOB, snap, req, now=1000.0)
    assert len(issued["ticket"]) == 24
    assert issued["issuedAt"] == 1000.0
    assert issued["expiresAt"] == 1000.0 + APPROVAL_SECONDS
    assert verify_approval(issued, pol, JOB, snap, req, now=1000.0, consumed=False) == issued
    assert verify_approval(issued, pol, JOB, snap, req, now=1599.999, consumed=False) == issued

    for kwargs in (
        dict(now=1600.0),
        dict(now=999.0),
        dict(now=1000.0, consumed=True),
        dict(now=1000.0, consumed=1),
    ):
        with pytest.raises(ValueError):
            verify_approval(issued, pol, JOB, snap, req, **kwargs)

    for args in (
        (pol, "b" * 24, snap, req),
        (pol, JOB, "c" * 64, req),
        (pol, JOB, snap, request(pol, argv=["echo", "changed"])),
    ):
        with pytest.raises(ValueError):
            verify_approval(issued, *args, now=1000.0)

    for key, value in (
        ("ticket", "0" * 24),
        ("job", "b" * 24),
        ("policySha", "0" * 64),
        ("snapshotSha", "c" * 64),
        ("requestSha", "d" * 64),
        ("issuedAt", 999.0),
        ("expiresAt", 9999.0),
        ("extra", 1),
    ):
        changed = dict(issued, **{key: value})
        with pytest.raises(ValueError):
            verify_approval(changed, pol, JOB, snap, req, now=1000.0)

    changed = dict(issued, request=dict(issued["request"], cwd="docs"))
    with pytest.raises(ValueError):
        verify_approval(changed, pol, JOB, snap, req, now=1000.0)


def test_issue_approval_rejects_disabled_policy_and_bad_bindings():
    req = request()
    snap = snapshot_digest(FILES)
    cases = [
        (freeze_policy(), JOB, snap, req, 1000.0, 60),
        (policy(), "not-a-job", snap, req, 1000.0, 60),
        (policy(), JOB, "short", req, 1000.0, 60),
        (policy(), JOB, snap, req, float("nan"), 60),
        (policy(), JOB, snap, req, 1000.0, 0),
        (policy(), JOB, snap, req, 1000.0, 601),
        (policy(), JOB, snap, req, 1000.0, True),
    ]
    for pol, job, sha, request_row, now, ttl in cases:
        with pytest.raises(ValueError):
            issue_approval(pol, job, sha, request_row, now=now, ttl_seconds=ttl)


def test_snapshot_digest_is_deterministic_and_rejects_unsafe_paths():
    first = snapshot_digest(FILES)
    assert len(first) == 64
    assert first == snapshot_digest(dict(reversed(list(FILES.items()))))
    assert first != snapshot_digest({"hello.txt": "different\n"})
    assert snapshot_digest({"a.txt": "x"}) != snapshot_digest({"b.txt": "x"})

    for bad in (
        [],
        {"../escape": "x"},
        {"/abs": "x"},
        {"a//b": "x"},
        {"a/./b": "x"},
        {"a\\b": "x"},
        {"": "x"},
        {"a" * 250: "x"},
        {"ok.txt": b"bytes"},
        {"ok.txt": 1},
        {"ok.txt": None},
        {"ok.txt": "bad\x00text"},
        {"a/b/c/d/e/f/g/h/i/j/k.txt": "x"},
        {"x": "a" * (4 * 1024 * 1024 + 1)},
    ):
        with pytest.raises(ValueError):
            snapshot_digest(bad)


def test_sandbox_command_isolates_snapshot_and_network_policy():
    pol = policy(max_seconds=9)
    req = validate_call(pol, {"role": "main", "phase": "WORK", "used": 0},
                        {"tool": TOOL, "argv": ["echo", "-n", "a b"], "cwd": "docs", "seconds": 9})
    root = "/tmp/osas-command-root"
    cmd = sandbox_command(pol, root, req)
    assert cmd[0] == "/usr/bin/bwrap"
    assert cmd[-3:] == ["echo", "-n", "a b"]
    assert "--unshare-net" in cmd
    assert "ALL" in cmd
    assert cmd[cmd.index("--ro-bind") + 1:cmd.index("--ro-bind") + 3] == ["/usr", "/usr"]
    assert cmd[cmd.index(root) + 1] == "/work"
    assert "docs" not in cmd[:cmd.index("--chdir")]
    assert cmd[cmd.index("--chdir") + 1] == "/work/docs"
    assert cmd[cmd.index("--tmpfs") + 1] == "/tmp"
    assert "--remount-ro" in cmd and cmd[cmd.index("--remount-ro") + 1] == "/"
    env = {cmd[i + 1]: cmd[i + 2] for i, v in enumerate(cmd) if v == "--setenv"}
    assert env["HOME"] == "/tmp" and env["TMPDIR"] == "/tmp" and env["LANG"] == "C.UTF-8"
    assert env["PATH"] == "/usr/bin:/bin"
    assert any(v.startswith("--cpu=9:9") for v in cmd)
    assert any(v.startswith("--nproc=") for v in cmd)
    assert any(v.startswith("--as=") for v in cmd)
    assert any(v.startswith("--fsize=") for v in cmd)
    assert not any("bash -c" in v for v in cmd)

    req_root = validate_call(pol, {"role": "main", "phase": "WORK", "used": 0},
                             {"tool": TOOL, "argv": ["true"], "seconds": 2})
    cmd_root = sandbox_command(pol, root, req_root)
    assert cmd_root[cmd_root.index("--chdir") + 1] == "/work"

    net_pol = policy(network=True)
    req_net = validate_call(net_pol, {"role": "main", "phase": "WORK", "used": 0},
                            {"tool": TOOL, "argv": ["true"], "seconds": 2})
    assert "--unshare-net" not in sandbox_command(net_pol, root, req_net)

    for bad_root in ("relative/path", "", "/tmp/bad\x00path"):
        with pytest.raises(ValueError):
            sandbox_command(pol, bad_root, req)


def test_run_approved_materializes_read_only_snapshot_and_returns_receipt():
    pol = policy(max_seconds=5)
    req = request(pol)
    issued = ticket(pol, req)
    snap = snapshot_digest(FILES)
    seen = {}

    def fake_run(cmd, **kwargs):
        seen["cmd"] = cmd
        seen["kwargs"] = kwargs
        seen["cwd"] = Path(kwargs["cwd"])
        seen["files"] = {p.relative_to(seen["cwd"]).as_posix(): p.read_text() for p in seen["cwd"].rglob("*") if p.is_file()}
        return subprocess.CompletedProcess(cmd, 0, stdout=b"ok\n", stderr=b"")

    with patch("commandgate.subprocess.run", side_effect=fake_run) as run:
        receipt = run_approved(pol, JOB, FILES, req, issued, now=1000.0)
        assert run.call_count == 1

    assert seen["files"] == FILES
    assert not seen["cwd"].exists()
    assert isinstance(seen["cmd"], list) and seen["cmd"][0] == "/usr/bin/bwrap"
    assert seen["kwargs"]["shell"] is False
    assert seen["kwargs"]["env"] == {}
    assert seen["kwargs"]["stdin"] == subprocess.DEVNULL
    assert receipt["status"] == "finished" and receipt["exitCode"] == 0 and receipt["timedOut"] is False
    assert receipt["stdout"] == "ok\n" and receipt["stderr"] == ""
    assert receipt["truncated"] is False
    assert receipt["job"] == JOB and receipt["ticket"] == issued["ticket"]
    assert receipt["policySha"] == pol["policySha"]
    assert receipt["snapshotSha"] == snap and receipt["requestSha"] == req["requestSha"]
    assert receipt["argv"] == req["argv"] and receipt["cwd"] == ""
    assert len(receipt["receiptSha"]) == 64


def test_run_approved_handles_failure_timeout_truncation_and_rejection():
    pol = policy(max_output=256)
    req = request(pol)
    issued = ticket(pol, req)

    with patch("commandgate.subprocess.run",
               return_value=subprocess.CompletedProcess(["x"], 2, stdout=b"bad", stderr=b"err")):
        failed = run_approved(pol, JOB, FILES, req, issued, now=1000.0)
    assert failed["status"] == "failed" and failed["exitCode"] == 2 and failed["timedOut"] is False
    assert failed["stdout"] == "bad" and failed["stderr"] == "err"

    timeout = subprocess.TimeoutExpired(["x"], 5, output=b"partial", stderr=b"late")
    with patch("commandgate.subprocess.run", side_effect=timeout):
        timed = run_approved(pol, JOB, FILES, req, issued, now=1000.0)
    assert timed["status"] == "timeout" and timed["exitCode"] is None and timed["timedOut"] is True
    assert timed["stdout"] == "partial" and timed["stderr"] == "late"

    with patch("commandgate.subprocess.run", side_effect=OSError("unavailable")):
        missing = run_approved(pol, JOB, FILES, req, issued, now=1000.0)
    assert missing["status"] == "unavailable" and missing["exitCode"] is None and missing["timedOut"] is False

    with patch("commandgate.subprocess.run",
               return_value=subprocess.CompletedProcess(["x"], 0, stdout=b"a" * 300, stderr=b"b" * 300)):
        truncated = run_approved(pol, JOB, FILES, req, issued, now=1000.0)
    assert truncated["status"] == "finished" and truncated["truncated"] is True
    assert len(truncated["stdout"].encode()) == 256
    assert len(truncated["stderr"].encode()) == 256

    with patch("commandgate.subprocess.run") as run:
        for bad_call in (
            lambda: run_approved(pol, "c" * 24, FILES, req, issued, now=1000.0),
            lambda: run_approved(pol, JOB, FILES, req, issued, now=1000.0, consumed=True),
            lambda: run_approved(pol, JOB, FILES, req, dict(issued, snapshotSha="d" * 64), now=1000.0),
            lambda: run_approved(pol, JOB, FILES, req, issued, now=2000.0),
            lambda: run_approved(pol, JOB, {"../bad": "x"}, req, issued, now=1000.0),
        ):
            with pytest.raises(ValueError):
                bad_call()
        run.assert_not_called()
