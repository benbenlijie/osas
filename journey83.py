"""Bounded project projections, never a second authority or an executable task queue."""

import json
import os
import re

import atlas83
import habits83
from channel import check
from job6 import read_file
from supervise4 import digest, unique_fields

LIMIT = 12


def project_paths(c):
    target = c.get("target", {})
    if target.get("kind") == "repo":
        return [target["file"]]
    return sorted(target.get("files", {}))


def projection(s):
    """Only whitelisted metadata. In particular no draft, prompt, old permission, ticket or free-form notes."""
    from supervision81 import remaining

    c = s["config"]
    h = c["oversight"]
    issues = s.get("issueLock") or h["issues"]
    pool = c["memory"]["pool"]
    touched = project_paths(c)
    unknown = s["status"] == "RECONCILE" or s.get("uncertain", False)
    status = "UNKNOWN" if unknown else s["status"]
    # A stopped review is not a delivery. Resume always rechecks the whole contract.
    progress = {}
    if c.get("continuous") and not unknown:
        from continuity85 import summary

        info = summary(s)
        progress["route85"] = dict(
            nextAC=info["activeAC"] or info["roadmap"]["nextAC"],
            states={r["ac"]: r["state"] for r in info["roadmap"]["rows"]},
            lastProgress=info["lastProgress"],
            handoffs=len(s["run85"]["handoffs"]),
        )
    return dict(
        **progress,
        id=s["id"],
        at=s["created"],
        rev=s["rev"],
        goal=c["goal"],
        status=status,
        acs=c["acs"],
        missing=remaining(s),
        mapping=issues,
        issues=[k for k in issues.values() if not re.fullmatch(r"ac[0-9]+", k)],
        depends={x["ac"]: x["depends"] for x in s.get("route", {}).get("steps", [])},
        paths=touched,
        head=c.get("target", {}).get("head", ""),
        parent=c["journey"]["parent"],
        architecture=c["journey"]["architecture"],
        used={
            k: pool[k]["version"]
            for k, n in s.get("memoryUse", {}).items()
            if n["use"] == "apply" and k.startswith("P:") and pool[k]["kind"] == "decision"
        },
        resumable=status == "STOPPED"
        and not s.get("result")
        and not s.get("activeTools")
        and not s.get("workLog")
        and (not s.get("draft") or not c.get("target"))
        and not h["versions"]
        and not h["deferred"]
        and not h["reopen"]
        and not c["journey"]["references"],
        needSource=bool(c["source"]),
        needLimits=bool(c["limits"]),
    )


def read(root, pid, binding):
    check(re.fullmatch("[a-f0-9]{24}", pid), "档案 ID 异常")
    path = root / f"trail-{pid}.json"
    if not os.path.lexists(path):
        return path, dict(id=pid, binding=binding, rows=[], older=0)
    try:
        raw = json.loads(read_file(path, 4_000_000), object_pairs_hook=unique_fields)
        data = raw["data"]
        check(raw["digest"] == digest(data) and data["id"] == pid and data["binding"] == binding, "scope")
        check(
            type(data["rows"]) is list
            and len(data["rows"]) <= LIMIT
            and len({r["run"]["id"] for r in data["rows"]}) == len(data["rows"]),
            "rows",
        )
        return path, data
    except (KeyError, ValueError, TypeError, RecursionError, OSError) as e:
        raise ValueError("项目脉络异常，请核查，未使用历史记录。") from e


def record(lib, pid, binding, s):
    path, data = read(lib.root, pid, binding)
    rows = data["rows"]
    old = next((r for r in rows if r["run"]["id"] == s["id"]), None)
    if old:
        check(old["run"]["rev"] <= s["rev"], "历史状态倒退")
    else:
        check(s["rev"] == 1, "脉络条目缺失，禁止从旧状态重新创建")
        check(digest(data) == s["config"]["journey"]["stamp"], "项目脉络已经变化，请重新核查")
    run = projection(s)
    # Only individually opted-in Owner corrections, never model replies or approvals.
    samples = list(
        dict.fromkeys(
            part
            for i in s.get("patternInputs", [])
            for part in habits83.fragments(s["decisions"][i]["answer"])
        )
    )
    new = dict(run=run, feedback=samples)
    if old and old["run"]["rev"] == s["rev"]:
        check(old == new, "同一轮次的记录不一致")
        return
    rows[:] = [r for r in rows if r is not old] + [new]
    rows.sort(key=lambda r: (r["run"]["at"], r["run"]["id"]))
    if len(rows) > LIMIT:
        check(rows[0]["run"]["status"] in ("DONE", "STOPPED"), "最早任务未结束，无法滚动记录")
        rows.pop(0)
        data["older"] += 1
    payload = dict(data=data, digest=digest(data))
    check(len(json.dumps(payload, ensure_ascii=False).encode()) <= 4_000_000, "项目脉络过大")
    lib.write(path, payload)


def history(lib, pid, binding, book):
    _, data = read(lib.root, pid, binding)
    runs = [r["run"] for r in data["rows"]]
    events = [dict(job=r["run"]["id"], kind="feedback", text=x) for r in data["rows"] for x in r["feedback"]]
    known = [v["text"] for v in book["items"].values() if v["kind"] == "preference"]
    decisions = [k for k, v in book["items"].items() if v["kind"] == "decision"]
    options = [
        r for r in habits83.patterns(events, known) if digest(r["text"]) not in data.get("ignored", [])
    ]
    for row in options:
        row["key"] = "habit-" + digest(row["text"])[:16]
    links = atlas83.links(runs, decisions)
    for r in runs:
        # Matching a key is only a hint. Reuse is proven only by the same confirmed revision.
        links[r["id"]]["sameDecisions"] = [
            k for k, rev in r["used"].items() if k[2:] in decisions and book["items"][k[2:]]["version"] == rev
        ]
    return dict(
        stamp=digest(data),
        runs=runs,
        older=data["older"],
        links=links,
        patterns=options,
    )


def freeze(lib, c, request, catalog, references):
    check(
        type(request) is dict
        and set(request) == {"stamp", "share", "parent"}
        and request["share"] is True
        and "memory" in c
        and type(request["parent"]) is str,
        "请先选择项目并明确确认脉络分享",
    )
    mem = c["memory"]
    target = c.get("target", {}).get("fingerprint", "")
    view = lib.request({"action": "timeline", "target": target, "id": mem["id"], "global": False})
    check(view["stamp"] == request["stamp"], "脉络已变化，请重新预览")
    # Local suggestions and the text used to derive them never enter the model snapshot.
    view.pop("patterns")
    parent = request["parent"]
    runs = view["runs"]
    paths = project_paths(c)
    if parent:
        prior = next((r for r in runs if r["id"] == parent), None)
        check(
            prior and prior["resumable"] and not any(r["parent"] == parent for r in runs),
            "仅能续接未另行接续的安全停止任务",
        )
        check(
            prior["goal"] == c["goal"]
            and prior["acs"] == c["acs"]
            and prior["paths"] == paths
            and prior["mapping"] == c["oversight"]["issues"],
            "续接目标、条件、问题键或文件范围变化，请另行立项",
        )
        check(
            (not prior["needSource"] or c["source"]) and (not prior["needLimits"] or c["limits"]),
            "请重新提供本轮材料和约束，不自动使用旧内容",
        )
    files = catalog or (c.get("original") if isinstance(c.get("original"), dict) else {})
    if not files and paths and isinstance(c.get("original"), str):
        files = {paths[0]: c["original"]}
    focus = sorted(set(paths) | set(references))
    try:
        graph = atlas83.imports(files, focus)
    except (RecursionError, ValueError, OverflowError) as exc:
        raise ValueError("无法完成本轮静态依赖核查，请检查文件和范围。") from exc
    graph["omitted"] = max(0, len(graph["edges"]) - 80)
    graph["edges"] = graph["edges"][:80]
    graph["files"] = focus
    view.update(parent=parent, architecture=graph, references=references)
    c["journey"] = view
    h = c["oversight"]
    # This comparison is only an aid to planning, not a dependency or progress claim.
    current = dict(
        id="current",
        paths=paths,
        issues=[k for k in h["issues"].values() if not re.fullmatch(r"ac[0-9]+", k)],
    )
    view["currentLinks"] = atlas83.links([*runs, current], list(h["closed"]))["current"]
    extra = {}
    indexes = {r["id"]: f"H{i:02d}" for i, r in enumerate(runs, 1)}
    for r in runs:
        key = indexes[r["id"]]
        link = view["links"][r["id"]]
        related = [
            indexes[v["id"]] + " (" + ", ".join(v["issues"] + v["paths"]) + ")" for v in link["related"]
        ]
        for match in view["currentLinks"]["related"]:
            if match["id"] == r["id"]:
                related.append("本次同键或同文件：" + ", ".join(match["issues"] + match["paths"]))
        if r["parent"] in indexes:
            related.append("续接 " + indexes[r["parent"]])
        status = {"DONE": "历史已由 Owner 验收", "UNKNOWN": "现场待核查"}.get(
            r["status"], r["status"] + " 未交付"
        )
        lines = [f"{key} {status}：{r['goal']}"]
        for ac, text in r["acs"].items():
            progress = "未过复核" if ac in r["missing"] else "该稿曾过复核"
            lines.append(f"{ac} {r['mapping'].get(ac,'')} {progress}：{text}")
        lines.append(
            "涉及文件："
            + ", ".join(r["paths"])
            + "；关联："
            + ", ".join(related)
            + "；对应已决键："
            + ", ".join(link["decisions"])
        )
        if r.get("route85"):
            info = r["route85"]
            lines.append(f"历史交接 {info['handoffs']} 次，关注项 {info['nextAC'] or '无'}；不沿用历史通过结论。")
            for ac, deps in r["depends"].items():
                lines.append(f"{ac} 当时依赖 {', '.join(deps) or '无'}，状态 {info['states'][ac]}")
        if link["sameDecisions"]:
            lines.append(
                "当时采用且当前仍有效的已决版本："
                + ", ".join(f"{k} v{r['used'][k]}" for k in link["sameDecisions"])
            )
        if r["head"]:
            lines.append(
                "当时基线："
                + r["head"][:12]
                + "；当时静态依赖示例："
                + ", ".join(a + " -> " + b for a, b in r["architecture"]["edges"][:10])
            )
        extra[key] = "\n".join(lines)
    required = ["OWNER"]
    if runs:
        required.append(indexes[parent or runs[-1]["id"]])
    if focus:
        extra["ARCH"] = (
            "当前基线静态依赖（不等于运行时调用）："
            + ", ".join(focus)
            + "\n"
            + "\n".join(a + " -> " + b for a, b in graph["edges"])
            + f"\n解析失败：{graph['invalid']}；未展示边数：{graph['omitted']}"
        )
        required.append("ARCH")
    check(not extra.keys() & h["sources"].keys(), "脉络来源重名")
    h["sources"].update(extra)
    check(sum(map(len, h["sources"].values())) <= 220000, "合计取证超过 220000 字符，请缩小本轮范围")
    view.update(required=required, historical=list(indexes.values()))
