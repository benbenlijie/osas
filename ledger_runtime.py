"""Bind role disclosures and their review to a verified worktree candidate."""

from channel import check
from evidence81 import build_ledger
from supervise4 import digest


def _text(value, limit):
    check(type(value) is str and value.strip() and len(value) <= limit
          and "\x00" not in value, "证据文本为空或超限")
    value.encode("utf-8")


def _quote(draft, path, quote):
    _text(path, 240)
    _text(quote, 300)
    check(type(draft.get(path)) is str and quote in draft[path], "证据引文不在当前候选文件")


def submit(s, draft, disclosure, allowed):
    """Use only controller-read candidate files as observation sources."""
    check(type(disclosure) is dict and disclosure.keys() == {"facts", "unknowns"}, "缺少 Main 证据披露")
    facts, unknowns = disclosure["facts"], disclosure["unknowns"]
    check(type(facts) is list and len(facts) <= 12 and type(unknowns) is list and len(unknowns) <= 8,
          "证据披露超限")
    for text in unknowns:
        _text(text, 300)

    candidate = digest(draft)
    previous = s.get("evidenceLedger", {})
    items = previous.get("items", {})
    sources, claims = {}, {}
    for row in facts:
        check(type(row) is dict and row.keys() == {"ac", "path", "quote", "kind", "interpretation"},
              "证据字段不符")
        ac, path, quote = row["ac"], row["path"], row["quote"]
        check(type(ac) is str and ac in allowed, "证据验收项不在本轮复核范围")
        _quote(draft, path, quote)
        _text(row["interpretation"], 500)
        key = digest([ac, candidate, path, quote])
        sources[key] = dict(ac=ac, candidate=candidate, observation=quote, aliases=[], path=path)
        claims.setdefault(ac, []).append(dict(ac=ac, candidate=candidate, source=key, kind=row["kind"],
                                              interpretation=row["interpretation"]))

    result = {}
    for ac in sorted(set(allowed) | items.keys()):
        old = items.get(ac)
        ac_sources = {k: v for k, v in sources.items() if v["ac"] == ac}
        versions = []
        carry = None
        if old:
            ledger = old["ledger"]
            critical = ledger["critical"]
            observed = {k: ledger["observations"][k] for k in critical}
            carry = dict(ac=ac, candidate=ledger["candidate"], observations=observed,
                         support={}, counter={}, critical=critical)
            for key, fact in observed.items():
                ac_sources[key] = dict(fact, aliases=[], path=old["paths"][key])
                if fact["candidate"] != ledger["candidate"] and fact["candidate"] not in versions:
                    versions.append(fact["candidate"])
            versions.append(ledger["candidate"])
        if candidate not in versions:
            versions.append(candidate)
        check(versions[-1] == candidate, "不能恢复为仍有未决反证的旧候选")
        registry = {k: {n: v for n, v in row.items() if n != "path"} for k, row in ac_sources.items()}
        ledger = build_ledger(ac, {ac: versions}, registry, claims.get(ac, []), carry)
        check(len(ledger["critical"]) <= 24, "未决关键反证过多，请人工核查")
        result[ac] = dict(ledger=ledger, paths={k: ac_sources[k]["path"] for k in ledger["observations"]})
    return dict(candidate=candidate, items=result, unknowns=unknowns)


def critical(state):
    return {key: (ac, item["paths"][key], item["ledger"]["observations"][key])
            for ac, item in state["items"].items() for key in item["ledger"]["critical"]}


def review(s, dispositions, checks):
    state = s["evidenceLedger"]
    candidate = digest(s["draft"])
    check(state["candidate"] == candidate, "证据账本与候选失配")
    pending = critical(state)
    check(type(dispositions) is dict and dispositions.keys() == pending.keys(), "关键反证须逐条处置")
    receipt = s["testReceipt"]
    for key, row in dispositions.items():
        ac, path, observation = pending[key]
        check(type(row) is dict and row.get("status") in ("open", "resolved"), "关键反证处置无效")
        _text(row.get("reason"), 500)
        if row["status"] == "open":
            check(row.keys() == {"status", "reason"} and checks[ac]["verdict"] == "REVISE",
                  "有未解决的关键反证，验收项不能通过")
        else:
            check(row.keys() == {"status", "reason", "quote"} and observation["candidate"] != candidate
                  and receipt["status"] == "PASS" and receipt["draftSha"] == candidate
                  and observation["observation"] not in (s["draft"].get(path) or ""),
                  "关闭关键反证需要新候选、变更引文及当前隔离复测")
            _quote(s["draft"], path, row["quote"])
    return dict(candidate=candidate, receipt=digest(receipt), dispositions=dispositions)


def final_evidence(s):
    state = s["evidenceLedger"]
    check(set(state["items"]) == set(s["config"]["acs"]), "缺少验收项证据账本")
    stored = state["review"]
    check(stored == review(s, stored["dispositions"], s["review"])
          and all(row["status"] == "resolved" for row in stored["dispositions"].values()),
          "关键反证仍未解决或证据复核已过期")
    return state
