"""Owner acceptance for the dynamic command flow engine module."""

import json

import pytest

import commandgate
import commandflow
from supervise4 import digest


FILES = {"a.py": "one\n", "docs/note.md": "readme\n"}


def flow_state(**extra):
    policy = commandgate.freeze_policy(
        enabled=True, max_seconds=5, max_output=512, max_calls=2, network=False
    )
    config = {
        "commandPolicy": policy,
        "desktop": False,
        "deadline": 2000.0,
        "acs": {"AC01": "run command"},
        "original": {"a.py": "one\n"},
    }
    state = {
        "id": "a" * 24,
        "config": config,
        "seal": digest(config),
        "status": "RUNNING",
        "phase": "WORK",
        "calls": 3,
        "deadline": 2000.0,
        "events": [],
        "decisions": [],
        "activeTools": [],
        "toolResults": [],
        "commandUsed": 0,
    }
    state.update(extra)
    return state


def begin(s, call=None, tag="tag-1", now=1000.0, files=FILES):
    call = call or {
        "tool": "run_command",
        "argv": ["python3", "-V"],
        "cwd": "docs",
        "seconds": 2,
    }
    return commandflow.begin(s, tag, call, files, now=now)


def fake_receipt(policy, job, files, request, approval, *, now, consumed=False):
    return {
        "job": job,
        "ticket": approval["ticket"],
        "policySha": policy["policySha"],
        "snapshotSha": commandgate.snapshot_digest(files),
        "requestSha": request["requestSha"],
        "argv": request["argv"],
        "cwd": request["cwd"],
        "status": "finished",
        "exitCode": 0,
        "timedOut": False,
        "stdout": "ok\n",
        "stderr": "",
        "truncated": False,
        "finishedAt": now + 0.1,
        "receiptSha": "f" * 64,
    }


def test_command_begin_freezes_owner_ticket_and_rejects_unauthorised_requests():
    s = flow_state()
    pending = begin(s)
    req = pending["request"]
    assert s["status"] == "OWNER"
    assert s["ticket"]["kind"] == "command"
    assert s["commandPending"] is pending
    assert pending["tag"] == "tag-1"
    assert pending["snapshotSha"] == commandgate.snapshot_digest(FILES)
    assert req["requestSha"] == commandgate.validate_call(
        s["config"]["commandPolicy"],
        {"role": "main", "phase": "WORK", "used": 0},
        {"tool": "run_command", "argv": ["python3", "-V"], "cwd": "docs", "seconds": 2},
    )["requestSha"]
    assert s["ticket"]["issuedAt"] == 1000.0
    assert s["ticket"]["expiresAt"] == 1600.0
    assert s["ticket"]["commandSha"] == digest(pending)
    question = s["ticket"]["question"]
    assert all(token in question for token in req["argv"])
    assert "docs" in question and "2" in question and "批准" in question
    assert s["commandUsed"] == 0

    # Deadline caps the approval window.
    short = flow_state(deadline=1300.0)
    short["config"]["deadline"] = 1300.0
    short["seal"] = digest(short["config"])
    begin(short, now=1000.0)
    assert short["ticket"]["expiresAt"] == 1300.0

    for setup in (
        lambda st: st["config"].update(commandPolicy=commandgate.freeze_policy()),
        lambda st: st.update(commandUsed=2),
        lambda st: st.update(status="OWNER"),
        lambda st: st.update(status="RUNNING", ticket={"id": "x", "kind": "dispatch"}),
        lambda st: st.update(status="RUNNING", phase="REVIEW"),
    ):
        state = flow_state()
        setup(state)
        state["seal"] = digest(state["config"])
        before = json.dumps(state, sort_keys=True)
        with pytest.raises(ValueError):
            begin(state)
        assert json.dumps(state, sort_keys=True) == before

    for bad_call in (
        {"tool": "run_tests", "argv": ["true"]},
        {"tool": "run_command", "argv": ["echo"], "cwd": "/tmp"},
        {"tool": "run_command", "argv": ["echo"], "seconds": 6},
        {"tool": "run_command", "argv": ["echo"], "extra": "x"},
    ):
        state = flow_state()
        with pytest.raises(ValueError):
            begin(state, bad_call)
        assert state["status"] == "RUNNING" and not state.get("ticket")


def test_command_deny_records_tool_result_without_execution(monkeypatch):
    s = flow_state()
    pending = begin(s)
    ticket_id = s["ticket"]["id"]

    def forbidden(*args, **kwargs):
        raise AssertionError("denied command must not execute")

    monkeypatch.setattr(commandgate, "run_approved", forbidden)
    row = commandflow.control(s, "deny", ticket_id, now=1001.0)
    assert s["status"] == "RUNNING" and s["phase"] == "WORK"
    assert not s.get("ticket") and not s.get("commandPending") and not s.get("notification")
    assert s["commandUsed"] == 0 and not s.get("commandResults")
    assert row["tool"] == "run_command" and row["status"] == "denied"
    assert row["requestSha"] == pending["request"]["requestSha"]
    assert s["activeTools"] == [row]
    assert s["toolResults"][-1]["tool"] == "run_command"
    assert s["toolResults"][-1]["result"]["status"] == "denied"
    assert s["decisions"][-1]["kind"] == "command"
    assert any(e["kind"] == "decision" for e in s["events"])

    with pytest.raises(ValueError):
        commandflow.control(s, "deny", ticket_id, now=1002.0)


def test_command_approval_executes_once_with_bound_receipt_and_budget(monkeypatch):
    s = flow_state()
    pending = begin(s)
    ticket_id = s["ticket"]["id"]
    captured = []

    def run(policy, job, files, request, approval, *, now, consumed=False):
        captured.append((policy, job, files, request, approval, now, consumed))
        return fake_receipt(policy, job, files, request, approval, now=now, consumed=consumed)

    monkeypatch.setattr(commandgate, "run_approved", run)
    saved = []
    row = commandflow.control(
        s, "command", ticket_id, FILES, now=1001.0,
        commit=lambda state: saved.append(json.loads(json.dumps(state))),
    )
    assert len(saved) == 1 and saved[0]["commandClaim"]["ticket"] == ticket_id
    assert saved[0]["ticket"]["id"] == ticket_id and saved[0]["status"] == "OWNER"
    assert "commandClaim" not in s
    assert len(captured) == 1
    policy, job, files, request, approval, used_now, consumed = captured[0]
    assert job == s["id"] and files == FILES and request == pending["request"]
    assert policy == s["config"]["commandPolicy"] and consumed is False and used_now == 1001.0
    assert commandgate.verify_approval(
        approval,
        policy,
        s["id"],
        commandgate.snapshot_digest(FILES),
        request,
        now=1001.0,
    ) == approval
    assert s["status"] == "RUNNING" and s["phase"] == "WORK"
    assert not s.get("ticket") and not s.get("commandPending") and not s.get("notification")
    assert s["commandUsed"] == 1
    assert len(s["commandResults"]) == 1 and s["commandResults"][0]["receiptSha"] == "f" * 64
    assert row["tool"] == "run_command" and row["status"] == "finished" and row["exitCode"] == 0
    assert row["receiptSha"] == "f" * 64 and row["requestSha"] == request["requestSha"]
    assert row["sha"] == request["requestSha"] and row["tag"] == "tag-1"
    assert s["activeTools"] == [row]
    assert s["toolResults"] == [
        {
            "tool": "run_command",
            "path": None,
            "result": {
                "status": "finished",
                "exitCode": 0,
                "timedOut": False,
                "stdout": "ok\n",
                "stderr": "",
                "truncated": False,
                "receiptSha": "f" * 64,
                "requestSha": request["requestSha"],
                "argv": request["argv"],
                "cwd": request["cwd"],
            },
        }
    ]
    assert s["decisions"][-1]["kind"] == "command"
    assert any(e["kind"] == "command" for e in s["events"])

    # Same ticket cannot be replayed.
    with pytest.raises(ValueError):
        commandflow.control(s, "command", ticket_id, FILES, now=1002.0)
    assert s["commandUsed"] == 1 and len(s["activeTools"]) == 1

    # A second distinct request consumes the next policy slot.
    pending2 = begin(s, {"tool": "run_command", "argv": ["echo", "two"]}, tag="tag-2", now=1003.0)
    assert pending2["tag"] == "tag-2"
    commandflow.control(s, "command", s["ticket"]["id"], FILES, now=1004.0)
    assert s["commandUsed"] == 2 and len(s["activeTools"]) == 2
    with pytest.raises(ValueError):
        begin(s, {"tool": "run_command", "argv": ["echo", "three"]}, tag="tag-3", now=1005.0)


def test_command_approval_rejects_stale_expired_tampered_or_changed_state(monkeypatch):
    s = flow_state()
    pending = begin(s)
    ticket_id = s["ticket"]["id"]
    called = []

    def run(*args, **kwargs):
        called.append(1)
        return fake_receipt(*args, **kwargs)

    monkeypatch.setattr(commandgate, "run_approved", run)

    for action, ticket, files, now in (
        ("command", "wrong", FILES, 1001.0),
        ("execute", ticket_id, FILES, 1001.0),
        ("command", ticket_id, FILES, 999.0),
        ("command", ticket_id, FILES, 1600.0),
        ("command", ticket_id, {"a.py": "changed\n"}, 1001.0),
        ("command", ticket_id, None, 1001.0),
    ):
        with pytest.raises(ValueError):
            commandflow.control(s, action, ticket, files, now=now)
        assert s["status"] == "OWNER" and s["ticket"]["id"] == ticket_id
        assert "commandClaim" not in s
        assert not called

    tampered = flow_state()
    begin(tampered)
    tampered["ticket"]["commandSha"] = "0" * 64
    with pytest.raises(ValueError):
        commandflow.control(tampered, "command", tampered["ticket"]["id"], FILES, now=1001.0)
    assert not called

    altered = flow_state()
    begin(altered)
    altered["commandPending"]["request"]["argv"] = ["changed"]
    with pytest.raises(ValueError):
        commandflow.control(altered, "command", altered["ticket"]["id"], FILES, now=1001.0)
    assert not called

    exhausted = flow_state()
    begin(exhausted)
    exhausted["commandUsed"] = 2
    with pytest.raises(ValueError):
        commandflow.control(exhausted, "command", exhausted["ticket"]["id"], FILES, now=1001.0)
    assert not called




def test_command_claim_survives_crash_and_blocks_replay(monkeypatch):
    s = flow_state()
    pending = begin(s)
    ticket_id = s["ticket"]["id"]
    during = {}
    saved = []
    calls = []

    def crash(*args, **kwargs):
        calls.append("crash")
        during.update(json.loads(json.dumps(s)))
        raise RuntimeError("outcome unknown")

    monkeypatch.setattr(commandgate, "run_approved", crash)
    with pytest.raises(RuntimeError):
        commandflow.control(
            s, "command", ticket_id, FILES, now=1001.0,
            commit=lambda state: saved.append(json.loads(json.dumps(state))),
        )
    assert calls == ["crash"]
    assert during["status"] == "OWNER" and during["ticket"]["id"] == ticket_id
    assert during["commandClaim"]["ticket"] == ticket_id
    assert during["commandClaim"]["requestSha"] == pending["request"]["requestSha"]
    assert during["commandClaim"]["snapshotSha"] == pending["snapshotSha"]
    assert len(saved) == 1 and saved[0]["commandClaim"]["ticket"] == ticket_id
    assert "commandClaim" in s and s["ticket"]["id"] == ticket_id

    def recover(*args, **kwargs):
        calls.append("recover")
        return fake_receipt(*args, **kwargs)

    monkeypatch.setattr(commandgate, "run_approved", recover)
    for action in ("command", "deny"):
        with pytest.raises(ValueError):
            commandflow.control(s, action, ticket_id, FILES, now=1002.0)
    assert calls == ["crash"]
    assert "commandClaim" in s and s["status"] == "OWNER"
    assert s["commandUsed"] == 0 and not s.get("commandResults")

    # A fresh valid request after a completed command is unaffected.
    ok = flow_state()
    pending2 = begin(ok)
    monkeypatch.setattr(commandgate, "run_approved", fake_receipt)
    commandflow.control(ok, "command", ok["ticket"]["id"], FILES, now=1001.0)
    assert ok["status"] == "RUNNING" and "commandClaim" not in ok
    assert ok["commandUsed"] == 1 and ok["activeTools"][-1]["requestSha"] == pending2["request"]["requestSha"]
