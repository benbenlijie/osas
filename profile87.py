"""Control-plane decisions only. Never infer an executable command from repo metadata."""

import re
from pathlib import Path

import catalog87
from channel import check
import restructure87
import scope86

MODULE = r"(?:[A-Za-z_][A-Za-z0-9_]*/){0,9}[A-Za-z_][A-Za-z0-9_]*\.py"
TEST = r"(?:[A-Za-z_][A-Za-z0-9_]*/){0,9}(?:test_[A-Za-z0-9_]+|[A-Za-z_][A-Za-z0-9_]*_test)\.py"
JS = r"(?:[A-Za-z_][A-Za-z0-9_-]*/){0,9}[A-Za-z_][A-Za-z0-9_.-]*\.c?js"
JSTEST = r"(?:[A-Za-z_][A-Za-z0-9_-]*/){0,9}[A-Za-z_][A-Za-z0-9_.-]*\.(test|spec)\.c?js"
DOC = restructure87.DOC


def is_test(p):
    name = Path(p).name
    return name.startswith("test_") or name.endswith(("_test.py", ".test.js", ".spec.js", ".test.cjs", ".spec.cjs"))


def candidates(files, report):
    valid = {
        p: v
        for p, v in files.items()
        if p not in report["invalid"] and v.strip() and len(v) <= 96000 and "\r" not in v
    }
    try:
        classified = catalog87.classify(valid, [p for p in report["tests"] if p in valid])
    except (ValueError, RecursionError) as exc:
        raise ValueError("测试文件解析异常") from exc
    selected = {p: k for p, k in classified.items() if k != "node" and re.fullmatch(TEST, p)}
    for p, v in valid.items():
        if re.fullmatch(JSTEST, p) and p not in classified and re.search(r"\b(?:test|it)\s*\(", v):
            selected[p] = "quickjs"
    editable = [
        p
        for p in valid
        if (re.fullmatch(MODULE, p) or re.fullmatch(JS, p)) and (not is_test(p) or p in selected)
    ]
    return editable, dict(sorted(selected.items())), sorted(p for p in classified if classified[p] == "node")


def validate(plan, repo, seen):
    check(type(plan) is dict, "选单须为对象")
    plan = plan.copy()
    create = plan.pop("create", [])
    edits = plan.get("edits")
    tests = plan.get("tests")
    check(set(plan) <= {"edits", "tests", "quotes", "reason", "moves", "deletes"},
          "选单包含未知字段")
    restructure87.validate_plan(
        {"edits": edits, "tests": tests, "quotes": plan.get("quotes"), "reason": plan.get("reason"),
         "create": create, "moves": plan.get("moves", []), "deletes": plan.get("deletes", [])},
        repo, seen, edits, tests, create,
    )
    if repo.get("snapshot"):
        import pick810

        blocked = {n.casefold() for n in repo["snapshot"]["excluded"]}
        moved = [m["to"] for m in plan.get("moves", [])]
        check(not pick810.partition(create + moved)[1]
              and not any(n.casefold() in blocked for n in create + moved),
              "新建与快照排除项冲突")
    moved = [m["to"] for m in plan.get("moves", [])]
    check(len(repo["files"]) + len(create) + len(moved) <= 256 and seen, "未查阅源码或超出文件上限")
    check(type(tests) is list and all(type(p) is str for p in tests), "非法测试")
    check(
        not any(is_test(p) for p in create + moved),
        "新建仅限非测试实现，测试须使用已有入口",
    )
    check(all(not is_test(p) or p in tests for p in edits), "修改的测试须纳入固定套件")
    check(any(not is_test(p) for p in edits + create), "至少选择一个非测试文件")
    allowed = list(repo["editable"])
    if repo.get("allowDocs", False):
        allowed.extend(repo.get("docs", []))
    base = {k: plan[k] for k in ("edits", "tests", "quotes", "reason")}
    scope86.validate(base, allowed, repo["tests"], seen, repo["limit"], additions=create)
    kinds = {repo["profiles"][p] for p in tests}
    for p in edits + create + moved:
        if p.endswith((".py", ".js", ".cjs")) and not is_test(p):
            check(
                ("quickjs" in kinds) if p.endswith((".js", ".cjs")) else bool(kinds & {"pytest", "unittest"}),
                "每种实现语言都必须有对应测试",
            )
    return create, [repo["profiles"][n] for n in tests]
