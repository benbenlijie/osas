"""Owner acceptance for the dynamic command permission form and approval controls."""

from pathlib import Path


ROOT = Path(__file__).resolve().parent


def test_command_permission_form_and_approval_controls_are_wired():
    html = (ROOT / "console.html").read_text(encoding="utf-8")
    js = (ROOT / "app.js").read_text(encoding="utf-8")
    for marker in (
        'id="commandPermit"',
        'name="allowCommands"',
        'id="commandSeconds"',
        'id="commandCalls"',
        'id="commandOutput"',
        'id="commandNetwork"',
        'id="commandApprove"',
        'id="commandDeny"',
    ):
        assert marker in html, marker
    for marker in (
        "commandPermit",
        "commandPolicyFields",
        "inputs.allowCommands",
        "commandSeconds",
        "commandCalls",
        "commandOutput",
        "commandNetwork",
        "action:'command'",
        "action:'deny'",
        "commandApprove",
        "commandDeny",
        "commandPolicy",
        "commandPending",
        "commandResults",
    ):
        assert marker in js, marker
