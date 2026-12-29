"""One-shot local Owner approval of a frozen JSON plan."""

import hashlib
import json
import math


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
