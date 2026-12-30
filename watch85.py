"""OSAS 8.5: watch85.py"""

import taskplan


def cutoff(s):
    """Return the absolute deadline for in-flight work within the project budget."""
    pending = s["pending"]
    seconds = 240
    if pending.get("role") in ("main", "supervisor"):
        minutes = s.get("config", {}).get("requestMinutes", 30)
        if type(minutes) is not int or not 1 <= minutes <= 1440:
            raise ValueError("requestMinutes must be an integer from 1 to 1440")
        seconds = 60 * minutes
    return min(s["deadline"], pending["at"] + seconds)


def classify(s, now, heartbeat, alive):
    """Classify a controller snapshot without changing it or waking workers."""
    status = s["status"]
    if status != "RUNNING":
        return status

    # In-flight work takes precedence over budget and scheduler health.
    pending = s.get("pending")
    if isinstance(pending, dict) and pending:
        return "OVERDUE" if now >= cutoff(s) else "BUSY"

    if now >= s["deadline"] or s["calls"] >= taskplan.max_calls(s):
        return "LIMIT"
    if s.get("waitingForCheck") and now < s["nextCheck"]:
        return "PACED"
    if not alive:
        return "DOWN"
    if now - heartbeat >= 15:
        return "IDLE"
    return "READY"
