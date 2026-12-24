"""OSAS 8.15: safe incremental event windows."""


def window(events, after, limit=25):
    if type(events) is not list:
        raise ValueError("events must be a list")
    total = len(events)
    if type(after) is not int or not 0 <= after <= total:
        raise ValueError("invalid after")
    if type(limit) is not int or not 1 <= limit <= 50:
        raise ValueError("invalid limit")

    levels = {
        "error": "critical", "owner": "decision",
        "long": "warning", "blocked": "warning",
        "rework": "warning", "recovery": "warning",
    }
    info = {
        "start", "plan", "ack", "check", "request", "review", "draft",
        "pause", "resume", "stop", "done", "test", "message", "tool",
        "tree", "wait", "survey", "discovery", "decision",
    }
    items = []
    for seq, event in enumerate(events[after:after + limit], start=after + 1):
        kind = event.get("kind")
        if not isinstance(kind, str) or (kind not in levels and kind not in info):
            kind = "other"
        items.append(dict(seq=seq, at=event["at"], kind=kind,
                          level=levels.get(kind, "info")))
    cursor = after + len(items)
    return dict(items=items, cursor=cursor, total=total, more=cursor < total)
