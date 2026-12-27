"""Offline controller runs with new role instances after interruption."""

from copy import deepcopy
from unittest.mock import patch

import pytest

import goal_runtime
import project5
import supervision81 as sup
from test_continuity85 import Driver, start
from test_supervision81 import drive, start as text_start
from test_workspace8 import tree  # noqa: F401


def test_dispatch_and_text_acceptance(tmp_path):
    m, agent = text_start(tmp_path)
    state = drive(m, agent)
    assert state["goalContract"] == goal_runtime.contract(state)
    assert "suiteVerification" not in state
    assert state["executionState"]["nextAction"] == "READY_FOR_ACCEPTANCE"
    for order, step in zip(state["orders"], state["route"]["steps"], strict=True):
        assert order["contribution"] == goal_runtime.contribution(state, step)
    m.control(m.active, "accept", state["ticket"]["id"])
    assert m.view()["project"]["executionState"]["nextAction"] == "DONE"


def test_cold_start_inside_work_does_not_repeat_edit(tree, monkeypatch):
    m = start(tree, monkeypatch, criteria="return 2")
    before = drive(m, Driver(), steps=7)
    assert before["executionState"]["lastTool"] == "run_tests"
    restored = project5.Manager(m.root, m.target_path)
    paused = restored.view()["project"]
    assert paused["status"] == "PAUSED" and not restored.step()
    restored.control(m.active, "resume")
    cold = Driver()
    cold.sessions = dict(paused["sessions"])
    end = drive(restored, cold)
    first = cold.calls[0]
    assert first["executionState"]["assignmentId"] == before["assignment"]["id"]
    assert first["executionState"]["nextAction"] == "WORK"
    assert first["toolResults"][-1]["result"]["status"] == "PASS"
    assert len(end["orders"]) == 1
    assert [r["tool"] for r in end["workLog"][0]].count("replace_source") == 1
    assert end["suiteVerification"]["status"] == "PASS"
    assert end["ticket"]["kind"] == "execute" and not end.get("result")


def test_pending_is_never_a_retry(tree, monkeypatch):
    m = start(tree, monkeypatch)
    drive(m, Driver(), steps=6)
    with patch("engines5.turn", side_effect=KeyboardInterrupt), pytest.raises(KeyboardInterrupt):
        m.step()
    waiting = m.view()["project"]["executionState"]
    assert waiting["nextAction"] == "WAITING_RESULT"
    restored = project5.Manager(m.root, m.target_path)
    cursor = restored.view()["project"]["executionState"]
    assert cursor["inflight"] == waiting["inflight"]
    assert cursor["nextAction"] == "RECONCILE" and not restored.step()


def test_suite_evidence_and_goal_bound_to_delivery(tree, monkeypatch):
    m = start(tree, monkeypatch)
    state = drive(m, Driver())
    assert state["finalSeal"] == sup.final_seal(state)
    assert state["suiteVerification"]["acs"].keys() == state["config"]["acs"].keys()
    for field in ("draftSha", "environment"):
        bad = deepcopy(state)
        for item in (bad["testReceipt"], bad["testHistory"][-1]):
            item[field] = "0" * 64
        with pytest.raises(ValueError):
            sup.final_seal(bad)
    for changes in (dict(pending={"phase": "WORK"}), dict(uncertain=True),
                    dict(suiteVerification=None), dict(goalContract={"goal": "changed"})):
        with pytest.raises(ValueError):
            sup.final_seal(state | changes)


def test_earlier_failure_changes_dispatch_only_for_independent_gaps(tree, monkeypatch):
    m = start(tree, monkeypatch)
    driver = Driver()
    drive(m, driver, steps=3)
    state = m.projects[m.active]
    assert state["phase"] == "PLAN"
    state["failed"] = {"ac01": ["apply"]}
    assert sup.next_gap(state) == "AC01"
    state["route"]["steps"][1]["depends"] = []
    state["routeSeal"] = sup.scope(state)
    m.save(state)
    plan = drive(m, driver, steps=1)
    assert driver.calls[-1]["currentStep"]["ac"] == "AC02"
    assert driver.calls[-1]["executionState"]["activeAC"] == "AC02"
    assert plan["assignment"]["contribution"]["ac"] == "AC02"


def test_claimed_command_survives_restart_without_reapproval(tmp_path):
    m, agent = text_start(tmp_path)
    drive(m, agent, steps=5)
    state = m.projects[m.active]
    project5.ask(state, "command", "Review")
    state["commandClaim"] = dict(requestSha="a" * 64, claimedAt=state["created"])
    m.save(state)
    restored = project5.Manager(m.root)
    after = restored.view()["project"]
    assert after["status"] == "RECONCILE" and not restored.step()
    assert after["executionState"]["inflight"][0]["phase"] == "COMMAND"
    with pytest.raises(ValueError):
        restored.control(m.active, "resume")


def test_invalidated_suite_cannot_auto_resume(tree, monkeypatch):
    m = start(tree, monkeypatch)
    drive(m, Driver(), steps=10)
    state = m.projects[m.active]
    state["suiteVerification"]["receiptSha"] = "a" * 64
    m.save(state)
    restored = project5.Manager(m.root, m.target_path)
    assert restored.view()["project"]["status"] == "PAUSED"
    assert not restored.step()
