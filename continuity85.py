"""Bind continuation decisions to controller receipts, never to a model's progress report."""

import cycle85
import goal_runtime
import runway85
import recovery84
import supervision81 as sup
from channel import check
from supervise4 import digest


def next_order(s):
    """A repair is tied to the interrupted AC; a new order uses only current evidence."""
    return recovery84.planning_ac(s) or sup.roadmap(s)["nextAC"]


def on_review(s, revise, at):
    run = s["run85"]
    ac = s["assignment"]["order"]["ac"]
    target = sup.roadmap(s)["nextAC"]
    if revise:
        counts = run["revisions"]
        counts[ac] = counts.get(ac, 0) + 1
        if counts[ac] >= 3:
            return "同一验收项已三次退回，未收敛。请核查需求、证据和实现路径。"
        return ""
    check(s["testReceipt"]["draftSha"] == s["reviewSha"] and s["testReceipt"]["status"] == "PASS", "测试不符")
    run["handoffs"].append(dict(ac=ac, nextAC=target, at=at, sha=s["reviewSha"], order=s["assignment"]["id"]))
    run["lastProgress"] = at
    return ""


def batch_action(s, rows, at):
    """Limit new-but-useless reads as well as the older repeated I/O detector."""
    run = s["run85"]
    ac = s["assignment"]["order"]["ac"]
    start = digest(s["draft"] or s["config"]["original"])
    history = run["history"].setdefault(ac, [start])
    if history[-1] != start and len(rows) == len(s["activeTools"]):
        # Another AC changed the common draft before a regression was discovered.
        history.append(start)
    snapshot = digest(s["workingDraft"])
    writes = ("replace_source", "create_source", "move_source", "delete_source")
    edited = any(r["tool"] in writes for r in rows)
    dirty = any(r["tool"] in writes for r in s["activeTools"])
    stalls = run["stalls"].get(ac, 0)
    action = cycle85.decide(history, snapshot, edited, stalls, dirty)
    history.append(snapshot)
    if edited and action == "CONTINUE":
        run["lastProgress"] = at
    if action == "CYCLE":
        return action
    if action == "CONTINUE" and not sup.stalled(s, rows):
        return action
    if dirty or s.get("probe84") or s.get("repair84", {}).get("stage") not in (None, "VERIFIED"):
        return "HOLD"
    if stalls:
        return "ESCALATE"
    run["stalls"][ac] = 1
    # Give a new method its own idle window; retain earlier distinct snapshots.
    while len(history) > 1 and history[-1] == history[-2]:
        history.pop()
    return "REPLAN"


def runway(s, now):
    """Estimate only at an uncommitted PLAN boundary. Never a grant or a completion claim."""
    if s["phase"] != "PLAN" or s["pending"] or recovery84.planning_ac(s):
        return None
    n = len(sup.remaining(s))
    if not n:
        return None
    c = s["config"]
    due = bool(s.get("waitingForCheck")) or now >= s["nextCheck"]
    left = c["maxCalls"] - s["calls"]
    return dict(
        items=n,
        required=runway85.needed(n, c["paced"], due),
        affordable=runway85.capacity(max(0, left), n, c["paced"], due),
    )


def _resume_available(run, now):
    """Consumed orders must form an ordered subsequence of earlier handoffs."""
    history = run.get("resumeHistory", [])
    handoffs = run["handoffs"]
    if not isinstance(history, list) or not isinstance(handoffs, list):
        return False
    seen = set()
    previous = None
    earlier = iter(handoffs[:-1])
    for entry in history:
        if not isinstance(entry, dict):
            return False
        order, at = entry.get("order"), entry.get("at")
        if not isinstance(order, str) or not order or order in seen:
            return False
        if type(at) not in (int, float) or not at <= now or (previous is not None and at < previous):
            return False
        for handoff in earlier:
            if not isinstance(handoff, dict):
                return False
            if handoff.get("order") == order:
                break
        else:
            return False
        if not (
            handoff.get("ac") and handoff.get("nextAC")
            and isinstance(handoff.get("sha"), str) and handoff["sha"]
            and handoff["sha"] == entry.get("sha")
            and type(handoff.get("at")) in (int, float) and handoff["at"] <= at
        ):
            return False
        seen.add(order)
        previous = at
    last = handoffs[-1]
    return bool(
        run.get("resumedAt") == previous
        and not isinstance(run.get("resumedAt"), bool)
        and isinstance(last, dict) and isinstance(last.get("order"), str)
        and last["order"] and last["order"] not in seen
    )


def record_resume(s, now):
    if not can_resume(s, now):
        raise ValueError("Resume not allowed")
    run = s["run85"]
    last = run["handoffs"][-1]
    run.setdefault("resumeHistory", []).append(dict(order=last["order"], at=now, sha=last["sha"]))
    run["resumedAt"] = now


def can_resume(s, now):
    """Only the durable, independently tested boundary between two ACs. Once per order."""
    run = s.get("run85")
    if not (
        run
        and run["handoffs"]
        and s["config"].get("continuous")
        and s["config"].get("treeWrite")
        and s["config"]["authority"] == "auto"
        and all(s["config"][role] in ("codex", "opencode") for role in ("main", "supervisor"))
        and s["sessions"]["main"] != s["sessions"]["supervisor"]
        and s["status"] == "RUNNING"
        and s["phase"] == "PLAN"
        and _resume_available(run, now)
        and s["created"] <= now <= s["deadline"] - 17
        and s["deadline"] == s["created"] + 60 * s["config"]["minutes"]
        and not any(
            s.get(k)
            for k in (
                "pending",
                "ticket",
                "result",
                "activeTools",
                "workingDraft",
                "probe84",
                "uncertain",
                "notice",
                "correctionReason",
            )
        )
        and s.get("repair84", {}).get("stage", "VERIFIED") == "VERIFIED"
        and s["calls"] == len(s["receipts"])
        and s["config"]["maxCalls"] - s["calls"] >= 8
    ):
        return False
    last = run["handoffs"][-1]
    receipt = s["receipts"][-1]
    return bool(
        last["nextAC"]
        and last["nextAC"] == next_order(s)
        and receipt["phase"] == "REVIEW"
        and receipt["end"] == last["at"] <= now
        and receipt["role"] == "supervisor"
        and receipt["tag"] == f"{s['id']}-{s['calls']}"
        and last["ac"] == s["assignment"]["order"]["ac"]
        and s["review"][last["ac"]]["verdict"] == "PASS"
        and receipt["session"] == s["sessions"]["supervisor"]
        and last["order"] == s["assignment"]["id"] == s["ackId"]
        and s["assignmentSeal"] == digest(s["assignment"])
        and sup.scope(s) == s["routeSeal"]
        and goal_runtime.suite_current(s)
        and s["testReceipt"]["status"] == "PASS"
        and last["sha"] == s["testReceipt"]["draftSha"] == s["reviewSha"] == digest(s["draft"])
    )


def summary(s):
    run = s["run85"]
    active = s["phase"] in ("ACK", "WORK", "REVIEW") and s.get("assignment")
    return dict(
        roadmap=sup.roadmap(s),
        activeAC=active["acs"][0] if active else recovery84.planning_ac(s),
        lastProgress=run["lastProgress"],
        handoffs=run["handoffs"][-1:],
        stalls=run["stalls"],
        revisions=run["revisions"],
        resumedAt=run.get("resumedAt"),
        resumeCount=len(run.get("resumeHistory", [])),
    )
