"""Owner acceptance for OSAS dynamic command protocol, policy freeze and chain checks."""

import json
from pathlib import Path

import pytest

import agent8
import commandgate
import workspace8
from job6 import sha
from supervise4 import digest


def test_agent_protocol_accepts_only_structured_command_calls():
    def decode(tools):
        return agent8.decode(json.dumps({"tag": "t", "tools": tools}), "t")

    calls = decode(
        [{"tool": "run_command", "argv": ["python3", "-V"], "cwd": "docs", "seconds": 2}]
    )
    assert calls == [{"tool": "run_command", "argv": ["python3", "-V"], "cwd": "docs", "seconds": 2}]
    assert decode([{"tool": "run_command", "argv": ["true"]}])[0]["argv"] == ["true"]

    for bad in (
        [{"tool": "run_command"}],
        [{"tool": "run_command", "argv": []}],
        [{"tool": "run_command", "argv": "echo hi"}],
        [{"tool": "run_command", "argv": ["echo", 1]}],
        [{"tool": "run_command", "argv": ["x"] * 65}],
        [{"tool": "run_command", "argv": ["echo"], "cwd": 1}],
        [{"tool": "run_command", "argv": ["echo"], "cwd": "a\x00b"}],
        [{"tool": "run_command", "argv": ["echo"], "seconds": True}],
        [{"tool": "run_command", "argv": ["echo"], "seconds": 1.5}],
        [{"tool": "run_command", "argv": ["echo"], "seconds": "5"}],
        [{"tool": "run_command", "argv": ["echo"], "shell": True}],
        [{"tool": "run_command", "argv": ["echo"], "extra": "x"}],
        [{"tool": "run_command", "argv": ["echo"]}, {"tool": "run_tests"}],
        [{"tool": "replace_source", "path": "a.py", "before": "x", "old": "a", "new": 1}],
        [{"tool": "other", "argv": ["echo"]}],
    ):
        with pytest.raises(ValueError):
            decode(bad)


def test_intake_freezes_command_policy_defaults_and_limits(monkeypatch):
    monkeypatch.setattr("intake86.agent8.settings", lambda: None)
    monkeypatch.setattr("intake86.workspace8.preflight", lambda: True)
    monkeypatch.setattr("intake86.sup.freeze", lambda c, history, catalog: {"frozen": True})

    def configure(**extra):
        import intake86

        form = {
            "share": True,
            "treeWrite": True,
            "strict": True,
            "criteria": "run command",
            "repository": {"limit": 1},
            "main": "codex",
            "supervisor": "codex",
            "mainModel": "m",
            "supervisorModel": "m",
        }
        form.update(extra)
        c = {
            "authority": "auto",
            "desktop": False,
            "acs": {"AC01": "run command"},
            "main": "codex",
            "supervisor": "codex",
            "mainModel": "m",
            "supervisorModel": "m",
            "maxCalls": 20,
            "minutes": 60,
            "interval": 15,
        }
        info = {
            "blocked": "",
            "name": "repo",
            "branch": "main",
            "head": "a" * 40,
            "stamp": "s",
            "sourceSha": "b" * 64,
            "report": {"stacks": [], "frameworks": []},
            "editable": [],
            "docs": [],
            "profiles": {},
            "unsupported": [],
            "disabled": {},
            "tests": [],
            "files": [],
        }
        intake86.configure(form, c, info)
        return c["commandPolicy"]

    default = configure()
    assert default["enabled"] is False
    assert (default["max_seconds"], default["max_output"], default["max_calls"], default["network"]) == (
        30,
        8192,
        5,
        False,
    )
    assert len(default["policySha"]) == 64

    enabled = configure(
        allowCommands=True,
        commandSeconds=9,
        commandCalls=3,
        commandOutput=1024,
        commandNetwork=True,
    )
    assert enabled == commandgate.freeze_policy(
        enabled=True, max_seconds=9, max_output=1024, max_calls=3, network=True
    )

    for bad in (
        dict(allowCommands=1),
        dict(allowCommands=True, commandSeconds=0),
        dict(allowCommands=True, commandSeconds=121),
        dict(allowCommands=True, commandSeconds=True),
        dict(allowCommands=True, commandCalls=0),
        dict(allowCommands=True, commandCalls=51),
        dict(allowCommands=True, commandOutput=255),
        dict(allowCommands=True, commandOutput=65537),
        dict(allowCommands=True, commandNetwork=1),
    ):
        with pytest.raises(ValueError):
            configure(**bad)



def test_workspace_chain_accepts_verified_command_rows_without_file_mutation(monkeypatch, tmp_path):
    initial = {"a.py": "one\n"}
    final_files = {"a.py": "two\n"}
    monkeypatch.setattr(workspace8, "inspect_tree", lambda cfg, state: (tmp_path, final_files))
    cfg = {"files": {"a.py": "baseline"}}
    read = {"tool": "read_source", "path": "a.py", "sha": sha(initial["a.py"].encode())}
    command = {
        "tool": "run_command",
        "tag": "tag-1",
        "argv": ["python3", "-V"],
        "cwd": "",
        "seconds": 1,
        "requestSha": "a" * 64,
        "sha": "a" * 64,
        "status": "finished",
        "exitCode": 0,
        "timedOut": False,
        "receiptSha": "f" * 64,
    }
    replace = {
        "tool": "replace_source",
        "path": "a.py",
        "before": read["sha"],
        "after": sha(final_files["a.py"].encode()),
    }
    tests = {"tool": "run_tests", "status": "PASS", "draftSha": digest(final_files)}
    assert workspace8.verify_chain(cfg, tmp_path, initial, [read, command, replace, tests], final=True) == final_files
    # A command after tests does not change the draft and does not invalidate the test receipt.
    assert workspace8.verify_chain(cfg, tmp_path, initial, [read, replace, tests, command], final=True) == final_files

    with pytest.raises(ValueError):
        workspace8.verify_chain(cfg, tmp_path, initial, [read, command], final=True)
    for bad in (
        dict(command, status="bogus"),
        dict(command, requestSha="short"),
        dict(command, sha="short"),
    ):
        with pytest.raises(ValueError):
            workspace8.verify_chain(cfg, tmp_path, initial, [read, bad, replace, tests], final=True)
