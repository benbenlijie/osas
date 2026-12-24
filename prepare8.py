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


def prepare(repo, out, edits, tests, *, selection=None, create=(), engines=()):
    check(
        out.is_absolute()
        and out.resolve() == out
        and not os.path.lexists(out)
        and not out.is_relative_to(repo)
        and not Path(__file__).resolve().is_relative_to(repo),
        "须使用全新独立目录",
    )
    branch, head = targets6.repo_identity(repo, out / "state")
    check(len(set(edits)) == len(edits), "重复文件")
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
    old = {n: targets6.tracked_text(repo, head, n, worktree=True) for n in names}
    hashes = {n: sha(v.encode()) for n, v in old.items()}
    if create:
        import addition87

        check(selection, "新建仅适用于网页自动工作区")
        addition87.validate(create, list(files), edits, 100, True)
        for name in create:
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
            "仅读取本人授权源码；在工作树编辑冻结的 Python / JavaScript 清单，仅允许创建列为新增的文件；隔离测试，导出不等于合并。"
        )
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
