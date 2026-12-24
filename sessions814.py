"""Minimal session status for OSAS Alpha 8.14."""

from adopt89 import thread_id


def describe(s):
    result = {}
    pending = s["pending"] or {}
    for role in ("supervisor", "main"):
        engine = s["config"][role]
        session = s["sessions"].get(role)
        bound = isinstance(session, str) and bool(session)
        link = None
        if engine == "codex" and bound:
            try:
                if thread_id(session) == session:
                    link = f"codex://threads/{session}"
            except ValueError:
                pass
        result[role] = dict(
            engine=engine, bound=bound, link=link,
            turns=sum(r.get("role") == role for r in s["receipts"]),
            pendingPhase=pending.get("phase") if pending.get("role") == role else None,
        )
    return result
