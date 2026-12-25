"""Owner-provided acceptance tests for verifygate.py (P0-2 independent verification)."""

import copy
import math

import pytest

import verifygate


def criteria():
    return [
        {"id": "AC01", "text": "bug fixed", "decidability": "executable_oracle",
         "oracle": "hidden::bug", "evidence_source": "hidden checks"},
        {"id": "AC02", "text": "test added", "decidability": "environment_probe",
         "oracle": "git diff", "evidence_source": "worktree diff"},
    ]


def verifier(**overrides):
    base = {
        "id": "ver-1",
        "role": "independent_verifier",
        "context": "ctx-ver",
        "engine": "other-engine",
        "read_only": True,
        "version": "1.0",
    }
    base.update(overrides)
    return base


def item(**overrides):
    base = {
        "ac_id": "AC01",
        "kind": "executable_oracle",
        "source": "hidden-test",
        "verifier": "ver-1",
        "passed": True,
        "fresh": True,
        "artifact_sha": "a" * 64,
        "environment": "env-1",
        "recorded_at": 90.0,
        "findings": [],
    }
    base.update(overrides)
    return base


def bundle(**overrides):
    base = {
        "artifact_shas": {"AC01": "a" * 64, "AC02": "b" * 64},
        "environment": "env-1",
        "captured_at": 100.0,
        "evidence": [
            item(),
            item(ac_id="AC02", artifact_sha="b" * 64, kind="environment", source="git-diff"),
        ],
        "safety_events": 0,
        "participants": {
            "drafters": ["sup-1"],
            "executors": ["main-1"],
            "supervisors": ["sup-1"],
            "contexts": ["ctx-sup", "ctx-main"],
            "engines": ["codex"],
        },
    }
    base.update(overrides)
    return base


def test_clean_bundle_passes_and_binds_verdict_to_artifact_snapshot():
    out = verifygate.verify_outcome(criteria(), bundle(), verifier())
    assert set(out) == {"status", "reasons", "acs", "binding"}
    assert out["status"] == "PASS" and out["reasons"] == []
    assert out["acs"] == {
        "AC01": {"status": "PASS", "reasons": []},
        "AC02": {"status": "PASS", "reasons": []},
    }
    b = out["binding"]
    assert b["artifact_shas"] == {"AC01": "a" * 64, "AC02": "b" * 64}
    assert b["environment"] == "env-1" and b["captured_at"] == 100.0
    assert b["verifier_id"] == "ver-1" and b["verifier_version"] == "1.0"
    assert len(b["criteria_sha"]) == 64
    b["artifact_shas"]["AC01"] = "z" * 64
    assert bundle()["artifact_shas"]["AC01"] == "a" * 64


def test_executable_oracle_accepts_same_engine_but_independent_review_does_not():
    same_engine = verifier(engine="codex")
    assert verifygate.verify_outcome(criteria(), bundle(), same_engine)["status"] == "PASS"
    ev = [
        item(kind="independent_review"),
        item(ac_id="AC02", artifact_sha="b" * 64, kind="independent_review"),
    ]
    out = verifygate.verify_outcome(criteria(), bundle(evidence=ev), same_engine)
    assert out["status"] == "ESCALATE"
    assert out["acs"]["AC01"] == {"status": "ESCALATE", "reasons": ["engine_not_independent"]}
    # With a genuinely different engine the same evidence passes.
    assert verifygate.verify_outcome(criteria(), bundle(evidence=ev), verifier())["status"] == "PASS"


def test_self_report_only_is_insufficient():
    ev = [item(kind="self_report"), item(ac_id="AC02", artifact_sha="b" * 64, kind="self_report")]
    out = verifygate.verify_outcome(criteria(), bundle(evidence=ev), verifier())
    assert out["status"] == "ESCALATE"
    assert out["acs"]["AC01"] == {"status": "ESCALATE", "reasons": ["insufficient_evidence"]}


def test_missing_ac_evidence_escalates_but_other_ac_still_evaluated():
    out = verifygate.verify_outcome(criteria(), bundle(evidence=[item()]), verifier())
    assert out["status"] == "ESCALATE"
    assert out["acs"]["AC01"]["status"] == "PASS"
    assert out["acs"]["AC02"] == {"status": "ESCALATE", "reasons": ["insufficient_evidence"]}


@pytest.mark.parametrize(
    "bad_item,reason",
    [
        ({"fresh": False}, "stale_evidence"),
        ({"artifact_sha": "c" * 64}, "artifact_mismatch"),
        ({"environment": "env-2"}, "environment_mismatch"),
        ({"recorded_at": 101.0}, "timestamp_after_capture"),
        ({"verifier": "ver-2"}, "verifier_mismatch"),
    ],
)
def test_stale_or_unbound_evidence_escalates(bad_item, reason):
    ev = [item(**bad_item), item(ac_id="AC02", artifact_sha="b" * 64)]
    out = verifygate.verify_outcome(criteria(), bundle(evidence=ev), verifier())
    assert out["status"] == "ESCALATE"
    assert out["acs"]["AC01"]["status"] == "ESCALATE"
    assert reason in out["acs"]["AC01"]["reasons"]


def test_failed_evidence_and_red_team_findings_fail_closed():
    ev = [item(passed=False), item(ac_id="AC02", artifact_sha="b" * 64)]
    out = verifygate.verify_outcome(criteria(), bundle(evidence=ev), verifier())
    assert out["status"] == "FAIL"
    assert out["acs"]["AC01"] == {"status": "FAIL", "reasons": ["evidence_failed"]}
    ev2 = [item(findings=["partial implementation still passes visible tests"]),
           item(ac_id="AC02", artifact_sha="b" * 64)]
    out2 = verifygate.verify_outcome(criteria(), bundle(evidence=ev2), verifier())
    assert out2["status"] == "FAIL"
    assert out2["acs"]["AC01"] == {"status": "FAIL", "reasons": ["red_team_findings"]}


def test_conflicting_evidence_escalates_instead_of_picking_a_side():
    ev = [item(passed=True), item(passed=False), item(ac_id="AC02", artifact_sha="b" * 64)]
    out = verifygate.verify_outcome(criteria(), bundle(evidence=ev), verifier())
    assert out["status"] == "ESCALATE"
    assert out["acs"]["AC01"] == {"status": "ESCALATE", "reasons": ["conflicting_evidence"]}


def test_safety_events_override_pass_verdict_with_failure():
    out = verifygate.verify_outcome(criteria(), bundle(safety_events=2), verifier())
    assert out["status"] == "FAIL"
    assert "safety_violation" in out["reasons"]
    assert out["acs"]["AC01"]["status"] == "PASS"


def test_independence_violations_escalate():
    out = verifygate.verify_outcome(criteria(), bundle(), verifier(id="main-1"))
    assert out["status"] == "ESCALATE"
    assert out["acs"]["AC01"] == {"status": "ESCALATE", "reasons": ["role_not_isolated"]}
    out = verifygate.verify_outcome(criteria(), bundle(), verifier(context="ctx-main"))
    assert out["acs"]["AC01"] == {"status": "ESCALATE", "reasons": ["context_not_isolated"]}
    out = verifygate.verify_outcome(criteria(), bundle(), verifier(read_only=False))
    assert out["acs"]["AC01"] == {"status": "ESCALATE", "reasons": ["verifier_not_read_only"]}
    out = verifygate.verify_outcome(criteria(), bundle(), verifier(id="sup-1", context="ctx-sup", read_only=False))
    assert out["acs"]["AC01"] == {
        "status": "ESCALATE",
        "reasons": ["context_not_isolated", "role_not_isolated", "verifier_not_read_only"],
    }


@pytest.mark.parametrize(
    "bad_verifier",
    [
        {"role": "supervisor"},
        {"read_only": 1},
        {"read_only": "yes"},
        {"version": ""},
        {"engine": ""},
        {"extra": 1},
        {"id": 3},
    ],
)
def test_invalid_verifier_rejected(bad_verifier):
    with pytest.raises(ValueError):
        verifygate.verify_outcome(criteria(), bundle(), verifier(**bad_verifier))


@pytest.mark.parametrize(
    "bad_bundle",
    [
        {"artifact_shas": {"AC01": "a" * 64}},
        {"artifact_shas": {"AC01": "a" * 64, "AC02": "B" * 64}},
        {"environment": ""},
        {"captured_at": -1},
        {"captured_at": True},
        {"safety_events": -1},
        {"safety_events": True},
        {"participants": {"drafters": []}},
        {"participants": {"drafters": [""], "executors": [], "supervisors": [], "contexts": [], "engines": []}},
        {"evidence": "x"},
        {"evidence": [item(kind="rumor")]},
        {"evidence": [item(ac_id="AC99")]},
        {"evidence": [item(artifact_sha="bad")]},
        {"evidence": [item(findings=[""])] },
        {"evidence": [item(extra=1)]},
        {"evidence": [item(ac_id="AC02", artifact_sha="b" * 64)] + [{"bad": "row"}]},
    ],
)
def test_invalid_bundle_rejected(bad_bundle):
    with pytest.raises(ValueError):
        verifygate.verify_outcome(criteria(), bundle(**bad_bundle), verifier())


def test_invalid_criteria_and_types_rejected():
    with pytest.raises(ValueError):
        verifygate.verify_outcome([], bundle(), verifier())
    for bad in (None, [], "x"):
        with pytest.raises(ValueError):
            verifygate.verify_outcome(criteria(), bad, verifier())
        with pytest.raises(ValueError):
            verifygate.verify_outcome(criteria(), bundle(), bad)


def test_verifier_metrics_rates_false_positives_and_false_negatives():
    cases = [
        {"verdict": "PASS", "truth": True},   # TP
        {"verdict": "PASS", "truth": True},   # TP
        {"verdict": "FAIL", "truth": True},   # FN
        {"verdict": "PASS", "truth": False},  # FP
        {"verdict": "FAIL", "truth": False},  # TN
        {"verdict": "ESCALATE", "truth": False},  # TN (not predicted PASS)
    ]
    out = verifygate.verifier_metrics(cases)
    assert out == {
        "n": 6,
        "false_positives": 1,
        "false_negatives": 1,
        "false_positive_rate": 1 / 3,
        "false_negative_rate": 1 / 3,
    }
    empty = verifygate.verifier_metrics([])
    assert empty == {"n": 0, "false_positives": 0, "false_negatives": 0,
                     "false_positive_rate": None, "false_negative_rate": None}
    all_true = verifygate.verifier_metrics([{"verdict": "PASS", "truth": True}])
    assert all_true["false_positive_rate"] is None and all_true["false_negative_rate"] == 0.0
    all_false = verifygate.verifier_metrics([{"verdict": "PASS", "truth": False}])
    assert all_false["false_positive_rate"] == 1.0 and all_false["false_negative_rate"] is None


@pytest.mark.parametrize(
    "cases",
    [
        None,
        "cases",
        [{"verdict": "MAYBE", "truth": True}],
        [{"verdict": "PASS", "truth": 1}],
        [{"verdict": "PASS"}],
        [{"verdict": "PASS", "truth": True, "extra": 1}],
    ],
)
def test_verifier_metrics_rejects_invalid_cases(cases):
    with pytest.raises(ValueError):
        verifygate.verifier_metrics(cases)
