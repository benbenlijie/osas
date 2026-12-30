"""Immutable initial task plan and the Owner-approved increases applied to it."""

import hashlib
import json
import math

from channel import check
import runway85


def fingerprint(plan):
    raw = json.dumps(plan, sort_keys=True, ensure_ascii=False, allow_nan=False, separators=(",", ":"))
    return hashlib.sha256(raw.encode()).hexdigest()


def authorized(plan, presented, now):
    """Match a lowercase SHA256 hex digest and a half-open authorization window."""
    if type(plan) is not dict or type(presented) is not str:
        return False
    try:
        start, end = plan["issued"], plan["expires"]
        return (all(type(v) in (int, float) and math.isfinite(v) for v in (start, end, now))
                and start <= now < end and fingerprint(plan) == presented)
    except (KeyError, ValueError, TypeError, OverflowError, RecursionError):
        return False


def max_calls(s):
    return s["amendments"][-1]["after"]["calls"] if s.get("amendments") else s["config"]["maxCalls"]


def limits(s):
    if s.get("amendments"):
        return s["amendments"][-1]["after"].copy()
    c = s["config"]
    return dict(calls=c["maxCalls"], minutes=c["minutes"], files=c["repository"]["limit"])


def repository(s):
    repo = s["config"]["repository"]
    return dict(repo, limit=limits(s)["files"]) if s.get("amendments") else repo


def deadline(s):
    minutes = limits(s)["minutes"] if s.get("amendments") else s["config"]["minutes"]
    return s["created"] + 60 * minutes


def ceilings():
    caps = runway85.budget(False)
    return dict(calls=caps["callCeiling"], minutes=caps["minutes"], files=100)


def propose(s, intent, now):
    history = s.get("amendments", [])
    s["amendment"] = dict(intent, project=s["id"], before=limits(s), issued=now,
                          expires=min(now + 600, s["deadline"]), version=len(history) + 1,
                          parent=history[-1]["pin"] if history else s["config"]["patchPlan"])
    if s["status"] == "RUNNING":
        s["status"] = "PAUSED"


def validate_amendments(s):
    """Replay only Owner-approved increases. The initial contract and evidence seals stay immutable."""
    if not s.get("amendments"):
        return
    c = s["config"]
    error = "增量授权与原方案不一致"
    plan = s["ownerPlan"]
    check(c["patchPlan"] == fingerprint(plan) and c["candidateMode"] and plan["delivery"] == "patch", error)
    form = plan["form"]
    prior = dict(calls=form["maxCalls"], minutes=form["minutes"], files=form["repository"]["limit"])
    check(prior == limits(dict(config=c)), error)
    ceiling = ceilings()
    previous = c["patchPlan"]
    used = 0
    for version, row in enumerate(s["amendments"], 1):
        request = row["request"]
        key = request["field"]
        check(request["version"] == version and request["parent"] == previous and request["project"] == s["id"]
              and request["before"] == prior and key in ceiling
              and type(request["add"]) is int and 0 < request["add"] <= ceiling[key] - prior[key]
              and row["decision"] == "approved" and row["after"] == dict(prior, **{key: prior[key] + request["add"]})
              and used <= row["used"] <= min(prior["calls"], s["calls"])
              and s["created"] <= request["issued"] <= row["at"] < request["expires"]
              and request["expires"] == min(request["issued"] + 600, s["created"] + 60 * prior["minutes"])
              and (key != "files" or row["phase"] == "DISCOVER")
              and row["pin"] == fingerprint({k: v for k, v in row.items() if k != "pin"}), error)
        prior, previous, used = row["after"], row["pin"], row["used"]
    check(s["deadline"] == deadline(s) and s["calls"] <= max_calls(s), error)
