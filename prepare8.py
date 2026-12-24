"""Create one isolated developer branch and freeze the local test and write scope."""

import argparse
import json
import os
import re
from pathlib import Path
import secrets
import shlex
import sys

from channel import check
from job6 import sha
import patch7
from supervise4 import digest
import targets6
import workspace8
import wt8


def prepare(
    repo, out, edits, tests, *, selection=None, create=(), engines=(),
    moves=(), deletes=(), allowCreate=False, allowMove=False, allowDelete=False, allowDocs=False,
):
    check(
        out.is_absolute()
        and out.resolve() == out
        and not os.path.lexists(out)
        and not out.is_relative_to(repo)
        and not Path(__file__).resolve().is_relative_to(repo),
        "须使用全新独立目录",
    )
    branch, head = targets6.repo_identity(repo, out / "state")
    check(
        type(allowCreate) is bool
        and type(allowMove) is bool
        and type(allowDelete) is bool
        and type(allowDocs) is bool,
        "结构授权设置无效",
    )
    check(len(set(edits)) == len(edits), "重复文件")
    check(type(moves) in (list, tuple) and type(deletes) in (list, tuple), "移动或删除列表无效")
    check(type(create) in (list, tuple), "新增列表无效")
    create = list(create)
    moves = list(moves)
    deletes = list(deletes)
    check(
        all(type(m) is dict and set(m) == {"from", "to"} and all(type(m[k]) is str for k in ("from", "to"))
            for m in moves),
        "移动列表格式无效",
    )
    check(all(type(d) is str for d in deletes), "删除列表格式无效")
    check(not moves or allowMove, "未授权移动或重命名")
    check(not deletes or allowDelete, "未授权删除文件")
    check(len(create) <= 4, "新增文件最多 4 份")
    check(
        not any(n.endswith((".md", ".txt")) for n in list(edits) + create) or allowDocs,
        "未授权文档编辑或新建",
    )
    if moves or deletes:
        from profile87 import is_test

        check(
            all(not is_test(m["from"]) and not is_test(m["to"]) for m in moves)
            and all(not is_test(d) for d in deletes),
            "不允许移动或删除测试入口",
        )
    check(
        all(
            m["from"] != m["to"] and Path(m["from"]).suffix == Path(m["to"]).suffix
            for m in moves
        ),
        "移动须保持文件类型",
    )
    if selection:
        import repository86

        base, files = repository86.snapshot(repo, out / "state")
        check(
            base["stamp"] == selection and (branch, head) == (base["branch"], base["head"]),
            "选定的仓库已变化",
        )
    else:
        files = workspace8.baseline(repo, head)
    names = patch7.validate_manifest(dict.fromkeys(edits, "0" * 64), worktree=True) if edits else []
    check(set(names + tests) <= files.keys(), "目标不在基线")
    move_targets = [m["to"] for m in moves]
    check(
        all(m["from"] in names for m in moves)
        and not (set(move_targets) & files.keys())
        and not (set(deletes) & set(move_targets))
        and set(deletes) <= set(names),
        "移动或删除目标不在授权范围",
    )
    check(len(set(move_targets)) == len(move_targets) and len(set(deletes)) == len(deletes), "重复的新路径")
    new_paths = list(create) + move_targets
    check(len(set(new_paths)) == len(new_paths) and not (set(new_paths) & files.keys()), "新增路径已存在")
    if new_paths:
        import layout86

        layout86.validate(new_paths)
    existing = {n.casefold() for n in files}
    parents = {n.rpartition("/")[0] for n in files}
    for name in new_paths:
        check(name.casefold() not in existing, "新增路径与现有文件冲突")
        parts = name.split("/")
        for index in range(1, len(parts)):
            check("/".join(parts[:index]).casefold() not in existing, "新增路径与现有文件冲突")
        if name.endswith((".py", ".js")):
            check(name in move_targets or allowCreate, "未授权新建代码文件")
        elif name.endswith((".md", ".txt")):
            check(allowDocs, "未授权新建文档")
        else:
            raise ValueError("不支持的新建文件类型")
        if name.rpartition("/")[0] not in parents:
            check(allowMove, "未授权新建目录")
    old = {n: targets6.tracked_text(repo, head, n, worktree=True) for n in names}
    hashes = {n: sha(v.encode()) for n, v in old.items()}
    if create:
        import addition87

        check(selection, "新建仅适用于网页自动工作区")
        if not (allowMove or allowDocs):
            addition87.validate(create, list(files), edits, 100, True)
    for name in new_paths:
        check(not os.path.lexists(repo / name), "新增路径已存在")
        old[name] = None
        hashes[name] = None
    patch7.check_snapshot(hashes, old, worktree=True)
    tree = "osas8-" + secrets.token_hex(6)
    cfg = dict(
        kind="patch",
        label="Worktree · " + tree,
        scope="允许读取该可信源码仓；仅在专属工作树编辑列出的 Python 文件，运行固定隔离测试。批准仅导出，不提交、不合并。",
        root=str(repo),
        branch=branch,
        head=head,
        tree=tree,
        files=hashes,
        suite=",".join(tests),
        sourceSha=digest(files),
    )
    if selection:
        cfg["layout"] = "auto86"
        cfg["profiles"] = ",".join(engines)
        cfg["scope"] = (
            "仅读取本人授权源码；在工作树按冻结清单编辑或新建代码，并在单独授权时编辑文档、移动或删除文件；"
            "隔离测试，导出不等于合并。"
        )
        if moves:
            cfg["moves"] = [dict(m) for m in moves]
        if deletes:
            cfg["deletes"] = list(deletes)
        if allowMove:
            cfg["allowMove"] = True
        if allowDelete:
            cfg["allowDelete"] = True
        if allowDocs:
            cfg["allowDocs"] = True
    workspace8.validate(cfg)
    check(
        re.fullmatch(r"[A-Za-z0-9_][A-Za-z0-9._/-]*", branch)
        and re.fullmatch(r"[A-Za-z0-9_][A-Za-z0-9._-]*", repo.name),
        "路径或分支不支持",
    )
    out.mkdir(mode=0o700)
    with (out / "intent.json").open("x") as f:
        os.fchmod(f.fileno(), 0o600)
        json.dump(cfg, f, ensure_ascii=False, indent=2)
    tree_path, actual = wt8.create(repo, tree)
    check(actual == head, "基线变化")
    workspace8.inspect_tree(cfg, out / "state", old)
    with (out / "target.json").open("x") as f:
        os.fchmod(f.fileno(), 0o600)
        json.dump(cfg, f, ensure_ascii=False, indent=2)
    check(targets6.load(out / "target.json", out / "state") == cfg, "冻结失败")
    return tree_path, targets6.public(cfg)


def main():
    os.umask(0o077)
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--repo", required=True, type=Path)
    ap.add_argument("--out", required=True, type=Path)
    ap.add_argument("--edit", nargs="+", required=True)
    ap.add_argument("--tests", nargs="+", required=True)
    a = ap.parse_args()
    try:
        tree, target = prepare(a.repo, a.out, a.edit, a.tests)
    except Exception as exc:
        raise SystemExit(
            "准备失败 ("
            + type(exc).__name__
            + ")；检查仓库、目录、授权与 intent.json，保留现场，不自动重试。"
        ) from None
    print(
        "Worktree:",
        tree,
        "\nBranch: codex/" + target["tree"],
        "\nBase:",
        target["head"],
        "\nFingerprint:",
        target["fingerprint"],
    )
    print(
        shlex.join(
            [
                sys.executable,
                "-B",
                str(Path(__file__).with_name("launch.py").resolve()),
                "--target",
                str(a.out / "target.json"),
                "--state",
                str(a.out / "state"),
            ]
        )
    )


if __name__ == "__main__":
    main()
