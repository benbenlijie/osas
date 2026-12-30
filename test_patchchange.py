"""Deterministic Owner amendments with real Git, isolated tests and simulated model turns."""
import copy
import json
import threading
from concurrent.futures import ThreadPoolExecutor

import pytest

import catalog812
import delegate814
import local814
import owner_forms as forms
import project5
import taskplan
from test_intake86 import Driver, fresh
from test_owner_forms import answer
from test_patchtask import TASK, RID, reopen
from test_supervision81 import drive


@pytest.fixture
def running(fresh, monkeypatch):
    m, repo = fresh
    monkeypatch.setattr(catalog812, "discover", lambda _: dict(models=["gpt-demo"]))
    d = delegate814.Desk(m)
    d.owner(dict(action="enable"))
    m.select_repo(str(repo))
    d.execute("osas_prepare_task", TASK | dict(call_limit=15))
    card = d.panel()["patch"]
    d.owner(dict(action="startPatch", id=card["id"], pin=card["pin"]))
    return d, m.projects[m.active], repo


def propose(d, field="minutes", add=10):
    view = d.execute("osas_get_task", RID)
    args = RID | dict(field=field, add=add, base_revision=view["revision"], reason="Need more room")
    pending = d.execute("osas_request_change", args)
    assert pending["decision"] == "amendment" and pending["needs_owner"]
    assert not d.manager.step()
    page = d.execute("osas_get_events", local814.arguments("osas_get_events",
                     dict(project_id=view["project_id"], after=view["event_cursor"])))
    assert page["needs_owner"] and page["decision"] == "amendment"
    assert page["alerts"][-1]["level"] == "decision" and args["reason"] not in str(page)
    assert d.execute("osas_request_change", args) == pending
    assert d.execute("osas_connection", {})["exceptions"][0]["decision"] == "amendment"
    return args


def decide(d, decision=forms.INCREASE):
    h = forms.OwnerForms(d)
    form = h.issue(dict(kind="project", ref=d.manager.active))
    assert "Need more room" in form["message"]
    return answer(h, form, decision)


def test_amend_and_deliver_preserves_evidence_and_original_contract(running):
    d, s, repo = running
    m, driver = d.manager, Driver()
    plan, deadline = copy.deepcopy(s["ownerPlan"]), s["deadline"]
    propose(d, "files", 1)
    assert decide(d)["limits"]["files"] == 5
    while not s.get("workLog"):
        assert s["status"] == "RUNNING" and s["calls"] < 15
        drive(m, driver, 1)
    assert next(x for x in driver.calls if x["supervisionPhase"] == "DISCOVER")["limit"] == 5
    logs, calls, seal = copy.deepcopy(s["workLog"]), s["calls"], s["seal"]
    propose(d, "calls", 5)
    assert decide(d)["max_calls"] == 20
    args = propose(d)
    result = decide(d)
    assert result["status"] == "RUNNING" and result["plan_version"] == 4
    assert result["deadline"] == deadline + 600 and result["calls"] == calls
    assert s["seal"] == seal and s["ownerPlan"] == plan and s["workLog"] == logs
    assert d.execute("osas_request_change", args) == result
    assert drive(m, driver)["status"] == "PATCH_READY"
    assert (repo / "demo/value.py").read_text() == "value = 1\n"
    other = reopen(d)
    other.owner(dict(action="enable"))
    assert other.execute("osas_get_task", RID)["limits"] == dict(calls=20, minutes=70, files=5)
    other.manager.close()


def test_restart_and_duplicate_decisions(running):
    d, s, _ = running
    propose(d)
    stale = d.panel()["change"]
    d = reopen(d)
    try:
        assert not d.execute("osas_connection", {})["exceptions"]
        d.owner(dict(action="enable"))
        with pytest.raises(ValueError):
            d.owner(dict(action="approveChange", id=s["id"], pin=stale["pin"]))
        card = d.panel()["change"]
        barrier = threading.Barrier(2)

        def confirm(action):
            barrier.wait(timeout=3)
            try:
                d.owner(dict(action=action, id=s["id"], pin=card["pin"]))
                return True
            except ValueError:
                return False

        with ThreadPoolExecutor(2) as pool:
            assert sum(pool.map(confirm, ("approveChange", "rejectChange"))) == 1
        assert d.execute("osas_get_task", RID)["limits"]["minutes"] in (60, 70)
        assert not d.panel()["change"]
    finally:
        d.manager.close()


def test_decline_keeps_budget_and_pause_then_owner_resumes(running):
    d, s, _ = running
    args = propose(d)
    with pytest.raises(ValueError):
        d.manager.control(s["id"], "resume")
    before = taskplan.limits(s)
    result = decide(d, forms.DECLINE)
    assert result["limits"] == before and result["status"] == "PAUSED"
    assert not d.manager.step()
    assert d.execute("osas_request_change", args)["last_change"]["decision"] == "rejected"
    with pytest.raises(ValueError):
        d.execute("osas_request_change", dict(args, add=11))
    h = forms.OwnerForms(d)
    form = h.issue(dict(kind="project", ref=s["id"]))
    assert answer(h, form, forms.RESUME)["status"] == "RUNNING"
    assert taskplan.limits(s) == before


def test_budget_ticket_stays_until_approved(running):
    d, s, _ = running
    project5.ask(s, "budget", "budget")
    d.manager.save(s)
    ticket = s["ticket"].copy()
    propose(d, "calls", 2)
    assert decide(d, forms.DECLINE)["status"] == "OWNER" and s["ticket"] == ticket
    propose(d, "calls", 2)
    assert decide(d)["status"] == "RUNNING" and not s["ticket"]
    assert taskplan.max_calls(s) == 17


def test_refuse_stale_oversized_noninteger_unsafe_or_frozen_changes(running):
    d, s, _ = running
    args = RID | dict(field="calls", add=1, reason="more", base_revision=s["rev"])
    for extra in (dict(field="network"), dict(add=True), dict(add=66), dict(field="files", add=97),
                  dict(field="minutes", add=421), dict(base_revision=0), dict(add=-1)):
        with pytest.raises(ValueError):
            d.execute("osas_request_change", args | extra)
    with pytest.raises(ValueError):
        local814.arguments("osas_request_change", args | dict(approved=True))
    drive(d.manager, Driver(), 4)
    assert s["config"].get("target")
    with pytest.raises(ValueError):
        d.execute("osas_request_change", args | dict(base_revision=s["rev"], field="files"))
    project5.reconcile(s, "unknown")
    d.manager.save(s)
    with pytest.raises(ValueError):
        d.execute("osas_request_change", args | dict(base_revision=s["rev"]))
    assert d.execute("osas_connection", {})["exceptions"][0]["decision"] == "inspect"
    assert not s.get("amendments")


def test_expired_change_or_tampered_repository_never_resumes(running, monkeypatch):
    d, s, repo = running
    propose(d)
    card = d.panel()["change"]
    with monkeypatch.context() as patch:
        patch.setattr("patchtask.time.time", lambda: card["request"]["expires"])
        with pytest.raises(ValueError):
            d.owner(dict(action="approveChange", id=s["id"], pin=card["pin"]))
    assert s["status"] == "PAUSED"
    (repo / "other.py").write_text("value = 5\n")
    with pytest.raises(ValueError):
        decide(d)
    assert s["status"] == "RECONCILE" and not s.get("amendments")
    assert not d.manager.step()


def test_replay_detects_tampered_amendment_even_with_new_state_digest(running):
    d, s, _ = running
    propose(d)
    decide(d)
    file = d.manager.folder(s) / "state.json"
    record = json.loads(file.read_bytes())
    record["state"]["amendments"][0]["after"]["calls"] = 50
    record["digest"] = project5.digest(record["state"])
    project5.atomic(file, record)
    with pytest.raises(ValueError, match="增量授权"):
        reopen(d)


@pytest.mark.parametrize("mode", ["approve", "reject", "invalid"])
def test_actual_extra_scope_requires_owner_before_worktree(fresh, monkeypatch, mode):
    import targets6

    m, repo = fresh
    extra = ["extra1.py", "extra2.py", "extra3.py", "other.py"]
    for name in extra[:-1]:
        (repo / name).write_text("value = 0\n")
    targets6.git(repo, "add", "--", *extra)
    targets6.git(repo, "-c", "user.name=T", "-c", "user.email=test@localhost", "commit", "-qm", "fixture")
    monkeypatch.setattr(catalog812, "discover", lambda _: dict(models=["gpt-demo"]))
    d = delegate814.Desk(m)
    d.owner(dict(action="enable"))
    m.select_repo(str(repo))
    d.execute("osas_prepare_task", TASK)
    card = d.panel()["patch"]
    d.owner(dict(action="startPatch", id=card["id"], pin=card["pin"]))

    class Wider(Driver):
        def __call__(self, *args, **kwargs):
            sid, raw = super().__call__(*args, **kwargs)
            response = json.loads(raw)
            if "inspect" in response:
                response["inspect"].extend(extra)
            elif "scope" in response:
                scope = response["scope"]
                scope["edits"].extend(extra)
                scope["quotes"].update(dict.fromkeys(extra, "value = 0"))
                if mode == "invalid":
                    scope["quotes"]["other.py"] = "not present"
            return sid, json.dumps(response)

    driver = Wider()
    drive(m, driver)
    s = m.projects[m.active]
    assert not (m.folder(s) / "prepared").exists() and taskplan.limits(s)["files"] == 4
    if mode == "invalid":
        assert s["status"] == "RECONCILE" and not d.panel()["change"]
        return
    assert s["status"] == "PAUSED" and s["amendment"]["add"] == 1
    h = forms.OwnerForms(d)
    form = h.issue(dict(kind="project", ref=s["id"]))
    assert all(name in form["message"] for name in extra)
    if mode == "reject":
        answer(h, form, forms.DECLINE)
        assert not m.step() and not s.get("scope86") and taskplan.limits(s)["files"] == 4
        return
    answer(h, form, forms.INCREASE)
    assert s["phase"] == "PREPARE" and taskplan.limits(s)["files"] == 5
    assert drive(m, driver)["status"] == "PATCH_READY"
    assert len(s["config"]["target"]["files"]) == 5


def test_caller_withdrawal_cannot_resume_or_consume_a_newer_card(running):
    d, s, _ = running
    propose(d)
    card = d.panel()["change"]
    args = RID | dict(field="withdraw", base_revision=s["rev"], reason="no longer needed")
    result = d.execute("osas_request_change", args)
    assert result["last_change"]["decision"] == "withdrawn" and not d.manager.step()
    assert result["status"] == "PAUSED" and result["limits"]["minutes"] == 60
    propose(d, "calls", 2)
    assert d.execute("osas_request_change", args)["change"]["field"] == "calls"
    with pytest.raises(ValueError):
        d.owner(dict(action="approveChange", id=s["id"], pin=card["pin"]))
    assert decide(d)["limits"] == dict(calls=17, minutes=60, files=4)


def test_no_inflight_amendment_or_hidden_receipt_loss(running):
    d, s, _ = running

    class InFlight(Driver):
        def __call__(self, *args, **kwargs):
            view = d.execute("osas_get_task", RID)
            assert s["pending"] and not view["can_request_change"]
            with pytest.raises(ValueError):
                d.execute("osas_request_change", RID | dict(field="minutes", add=1, reason="extra",
                                                             base_revision=view["revision"]))
            return super().__call__(*args, **kwargs)

    drive(d.manager, InFlight(), 1)
    propose(d)
    (d.manager.folder(s) / "turn-01.json").write_text("{}")
    with pytest.raises(ValueError):
        decide(d)
    assert s["status"] == "RECONCILE" and not s.get("amendments")


def test_insufficient_initial_budget_does_not_consume_id(fresh):
    m, _ = fresh
    d = delegate814.Desk(m)
    d.owner(dict(action="enable"))
    task = TASK | dict(criteria="first\nsecond")
    for limit in (13, 18, 81, True, -1):
        with pytest.raises(ValueError):
            d.execute("osas_prepare_task", task | dict(call_limit=limit))
        assert not d.patches.pending and not d.patches.history
    assert d.execute("osas_prepare_task", task | dict(call_limit=19))["status"] == "SELECT_REPOSITORY"
    with pytest.raises(ValueError):
        d.execute("osas_prepare_task", task | dict(call_limit=20))
