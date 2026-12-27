"""Derive goal, dispatch and verification records from controller-owned state."""

from channel import check
from goal_review import contract_sha
from supervise4 import digest
from verifygate import verify_outcome


def contract(s):
    c = s["config"]
    tested = c.get("isolatedTests")
    criteria = [
        dict(id=ac, text=text,
             decidability="executable_oracle" if tested else "independent_rubric",
             oracle="isolatedTests + Supervisor review" if tested else "Supervisor review + Owner acceptance",
             evidence_source="testReceipt + review" if tested else "review")
        for ac, text in c["acs"].items()
    ]
    core = dict(goal=c["goal"], criteria=criteria)
    return dict(**core, constraints=c["limits"], version=digest([contract_sha(core), s["seal"]]))


def contribution(s, step):
    ac = step["ac"]
    review = s["review"].get(ac, {})
    gap = review.get("reason") if review.get("verdict") == "REVISE" else None
    rework = s.get("rework") or {}
    if not rework.get("resubmitted") and rework.get("gap", {}).get("ac") == ac:
        gap = s["check"]["action"]
    return dict(
        contractVersion=s["goalContract"]["version"], parentGoal=s["config"]["goal"],
        ac=ac, currentGap=gap or s.get("correctionReason") or step["criterion"],
        expectedEvidence=step["deliverable"], verification=step["verify"], stopCondition=step["stop"],
    )


def environment_id(s):
    return digest([s["seal"], s["routeSeal"], s["assignment"]["id"]])


def verify_tests(s, keys):
    """Evaluate the shared suite on the reviewed snapshot. It cannot replace AC review."""
    receipt = s["testReceipt"]
    history = s.get("testHistory")
    check(
        history and history[-1] == receipt and receipt["phase"] == "TEST"
        and s["created"] <= receipt["at"] <= receipt["end"] <= s["receipts"][-1]["end"]
        and receipt["end"] <= s["deadline"],
        "缺少当前隔离测试记录或时间顺序异常",
    )
    criteria = [row for row in s["goalContract"]["criteria"] if row["id"] in keys]
    check(len(criteria) == len(keys) and criteria, "验收项与目标契约不符")
    sha = digest(s["draft"])
    env = environment_id(s)
    verifier = dict(id="controller:isolatedTests", role="independent_verifier",
                    context="isolated-copy", engine="local-tests", version="1", read_only=True)
    sessions = s["sessions"]
    participants = dict(drafters=[sessions["main"]], executors=[sessions["main"]],
                        supervisors=[sessions["supervisor"]], contexts=list(sessions.values()),
                        engines=[s["config"][role] for role in ("main", "supervisor")])
    evidence = [
        dict(ac_id=ac, kind="executable_oracle", source=receipt["tag"], verifier=verifier["id"],
             passed=receipt["status"] == "PASS", fresh=receipt["environment"] == env,
             artifact_sha=receipt["draftSha"], environment=receipt["environment"],
             recorded_at=receipt["end"], findings=[])
        for ac in keys
    ]
    bundle = dict(artifact_shas=dict.fromkeys(keys, sha), environment=env, captured_at=receipt["end"],
                  evidence=evidence, participants=participants, safety_events=int(bool(s.get("uncertain"))))
    result = verify_outcome(criteria, bundle, verifier)
    result["receiptSha"] = digest(receipt)
    return result


def suite_current(s):
    if not s.get("goalContract") or not s["config"].get("isolatedTests"):
        return True
    try:
        checked = verify_tests(s, s["review"])
        return checked["status"] == "PASS" and checked == s.get("suiteVerification")
    except (KeyError, ValueError, TypeError, IndexError):
        return False
