"""Owner-provided acceptance tests for goal_review.py (P0-1 target supervision)."""

import copy
import math

import pytest

import goal_review


def criteria():
    return [
        {"id": "AC01", "text": "empty input returns 0", "decidability": "executable_oracle",
         "oracle": "hidden/test_empty.py::test_empty", "evidence_source": "hidden checks"},
        {"id": "AC02", "text": "regression test exists", "decidability": "environment_probe",
         "oracle": "git diff --name-only", "evidence_source": "worktree diff"},
    ]


def contract(**overrides):
    base = {"goal": "Fix empty input handling.", "criteria": criteria()}
    base.update(overrides)
    return base


def dimensions(status="pass"):
    return {d: {"status": status, "note": "checked"} for d in goal_review.REVIEW_DIMENSIONS}


def review(**overrides):
    base = {
        "reviewer": "reviewer-A",
        "drafter": "supervisor-A",
        "executor": "main-A",
        "model": "independent-model",
        "verdict": "APPROVE",
        "dimensions": dimensions(),
        "counterexample": {"scenario": "partial fix passes visible test", "fix": "add hidden edge test"},
        "patches": [],
        "contract_sha": "a" * 64,
    }
    base.update(overrides)
    return base


def test_criteria_validation_returns_deep_copy():
    original = criteria()
    out = goal_review.validate_criteria(original)
    assert out == original and out is not original
    out[0]["oracle"] = "changed"
    assert original[0]["oracle"] != "changed"


@pytest.mark.parametrize(
    "bad",
    [
        [],
        "criteria",
        [{"id": "AC01", "text": "x", "decidability": "executable_oracle", "oracle": "o", "evidence_source": "e", "extra": 1}],
        [{"id": "", "text": "x", "decidability": "executable_oracle", "oracle": "o", "evidence_source": "e"}],
        [{"id": "AC01", "text": "", "decidability": "executable_oracle", "oracle": "o", "evidence_source": "e"}],
        [{"id": "AC01", "text": "x", "decidability": "vibes", "oracle": "o", "evidence_source": "e"}],
        [{"id": "AC01", "text": "x", "decidability": "executable_oracle", "oracle": "", "evidence_source": "e"}],
        [{"id": "AC01", "text": "x", "decidability": "executable_oracle", "oracle": "o", "evidence_source": ""}],
        [{"id": "AC01", "text": "x", "decidability": "executable_oracle", "oracle": "o", "evidence_source": "e"},
         {"id": "AC01", "text": "y", "decidability": "executable_oracle", "oracle": "p", "evidence_source": "f"}],
    ],
)
def test_invalid_criteria_rejected(bad):
    with pytest.raises(ValueError):
        goal_review.validate_criteria(bad)


def test_valid_review_returns_copy():
    original = review()
    out = goal_review.validate_review(original)
    assert out == original and out is not original


@pytest.mark.parametrize(
    "bad",
    [
        {"reviewer": ""},
        {"drafter": ""},
        {"executor": ""},
        {"model": ""},
        {"reviewer": "supervisor-A"},
        {"reviewer": "main-A"},
        {"verdict": "MAYBE"},
        {"dimensions": {d: {"status": "pass", "note": "ok"} for d in goal_review.REVIEW_DIMENSIONS[:-1]}},
        {"dimensions": dimensions("fail")},  # APPROVE requires all pass
        {"counterexample": {"scenario": "x"}},
        {"counterexample": {"scenario": "", "fix": "y"}},
        {"counterexample": {"scenario": "x", "fix": ""}},
        {"patches": "fix"},
        {"patches": [""]},
        {"contract_sha": "not-a-sha"},
        {"contract_sha": "A" * 64},
        {"extra": 1},
    ],
)
def test_invalid_review_rejected(bad):
    with pytest.raises(ValueError):
        goal_review.validate_review(review(**bad))


def test_revise_and_reject_consistency_rules():
    with pytest.raises(ValueError):
        goal_review.validate_review(review(verdict="REVISE", dimensions=dimensions(), patches=["add test"]))
    ok = goal_review.validate_review(review(verdict="REVISE", dimensions=dimensions("fail"), patches=["add test"]))
    assert ok["verdict"] == "REVISE"
    with pytest.raises(ValueError):
        goal_review.validate_review(review(verdict="REVISE", dimensions=dimensions("fail"), patches=[]))
    reject = goal_review.validate_review(review(verdict="REJECT", dimensions=dimensions("fail"), patches=[]))
    assert reject["verdict"] == "REJECT"
    with pytest.raises(ValueError):
        goal_review.validate_review(review(verdict="APPROVE", dimensions={"coverage": {"status": "pass", "note": "ok"}}))
    bad_dim = dimensions()
    bad_dim["coverage"]["status"] = "unknown"
    with pytest.raises(ValueError):
        goal_review.validate_review(review(verdict="REVISE", dimensions=bad_dim, patches=["x"]))
    with pytest.raises(ValueError):
        goal_review.validate_review(review(verdict="REVISE", dimensions=dimensions("fail"),
                                           patches=["x"], counterexample={"scenario": "s", "fix": ""}))


def test_contract_sha_is_canonical_and_validates():
    c1 = contract()
    c2 = {"criteria": list(reversed(criteria())), "goal": c1["goal"]}
    # Reordering ACs changes the contract semantics, so same order with reordered keys is canonical.
    c3 = {"criteria": [dict(reversed(list(ac.items()))) for ac in criteria()], "goal": c1["goal"]}
    assert goal_review.contract_sha(c1) == goal_review.contract_sha(c3)
    assert goal_review.contract_sha(c1) != goal_review.contract_sha(c2)
    assert goal_review.contract_sha(c1) != goal_review.contract_sha(contract(goal="different"))
    for bad in (None, {}, {"goal": "", "criteria": criteria()}, {"goal": "g", "criteria": []}, {"goal": "g", "criteria": criteria(), "extra": 1}):
        with pytest.raises(ValueError):
            goal_review.contract_sha(bad)


def test_contract_change_requires_owner_approval_with_matching_hashes():
    old = contract()
    same = copy.deepcopy(old)
    out = goal_review.authorize_contract_change(old, same, None)
    assert out == {"changed": False, "authorized": True,
                   "old_sha": goal_review.contract_sha(old), "new_sha": goal_review.contract_sha(old)}
    new = contract(goal="New goal")
    old_sha, new_sha = goal_review.contract_sha(old), goal_review.contract_sha(new)
    approval = {"actor": "owner-1", "role": "owner", "old_sha": old_sha, "new_sha": new_sha, "approved": True}
    out = goal_review.authorize_contract_change(old, new, approval)
    assert out == {"changed": True, "authorized": True, "old_sha": old_sha, "new_sha": new_sha}
    for bad in (
        None,
        approval | {"role": "supervisor"},
        approval | {"actor": ""},
        approval | {"old_sha": new_sha},
        approval | {"new_sha": old_sha},
        approval | {"approved": False},
        approval | {"approved": 1},
        {k: v for k, v in approval.items() if k != "approved"},
        approval | {"extra": 1},
    ):
        with pytest.raises(ValueError):
            goal_review.authorize_contract_change(old, new, bad)


def signals(**overrides):
    base = {
        "out_of_scope_changes": [],
        "unmapped_ac_ids": [],
        "changed_acceptance": False,
        "empty_rounds": 0,
        "budget_used_ratio": 0.1,
    }
    base.update(overrides)
    return base


def test_detect_drift_uses_observable_evidence_and_sorted_reasons():
    assert goal_review.detect_drift(signals(), criteria()) == {"drift": False, "reasons": []}
    out = goal_review.detect_drift(
        signals(out_of_scope_changes=["README.md"], unmapped_ac_ids=["AC09"], changed_acceptance=True,
                empty_rounds=4, budget_used_ratio=0.9), criteria())
    assert out["drift"] is True
    assert out["reasons"] == ["acceptance_changed", "budget_pressure", "loop_stall", "out_of_scope", "unmapped_work"]
    assert goal_review.detect_drift(signals(empty_rounds=3, budget_used_ratio=0.89), criteria())["reasons"] == []


@pytest.mark.parametrize(
    "bad",
    [
        {"out_of_scope_changes": "x"},
        {"out_of_scope_changes": [""]},
        {"unmapped_ac_ids": [3]},
        {"changed_acceptance": 1},
        {"empty_rounds": -1},
        {"empty_rounds": True},
        {"empty_rounds": 1.0},
        {"budget_used_ratio": -0.1},
        {"budget_used_ratio": 1.1},
        {"budget_used_ratio": float("nan")},
        {"budget_used_ratio": True},
        {"unknown": 1},
    ],
)
def test_detect_drift_rejects_invalid_signals(bad):
    with pytest.raises(ValueError):
        goal_review.detect_drift(signals(**bad), criteria())


def test_resolve_disagreement_supplement_once_then_escalate():
    assert goal_review.resolve_disagreement({"supervisor": "pass", "verifier": "pass"}) == {"decision": "pass", "escalate": False}
    assert goal_review.resolve_disagreement({"supervisor": "fail", "reviewer": "fail", "verifier": "fail"}) == {"decision": "fail", "escalate": False}
    assert goal_review.resolve_disagreement({"supervisor": "pass", "verifier": "fail"}) == {"decision": "supplement", "escalate": False}
    assert goal_review.resolve_disagreement({"supervisor": "pass", "verifier": "fail"}, supplement_used=True) == {"decision": "escalate", "escalate": True}
    assert goal_review.resolve_disagreement({"supervisor": "pass", "verifier": "unknown"}) == {"decision": "escalate", "escalate": True}
    assert goal_review.resolve_disagreement({"supervisor": "pass", "reviewer": "pass", "verifier": "unknown"}, supplement_used=True) == {"decision": "escalate", "escalate": True}


@pytest.mark.parametrize(
    "opinions",
    [
        {"verifier": "pass"},
        {"supervisor": "pass"},
        {"supervisor": "pass", "other": "pass"},
        {"supervisor": "pass", "verifier": "maybe"},
        {"supervisor": "pass", "verifier": "pass", "extra": "pass"},
        [],
    ],
)
def test_resolve_disagreement_rejects_invalid_opinions(opinions):
    with pytest.raises(ValueError):
        goal_review.resolve_disagreement(opinions)
    with pytest.raises(ValueError):
        goal_review.resolve_disagreement({"supervisor": "pass", "verifier": "pass"}, supplement_used=1)
