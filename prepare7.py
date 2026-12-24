"""Freeze an export-only patch preset. No model, server, repo changes or writes to existing files."""

import argparse
import json
import os
from pathlib import Path
import re
import shlex
import sys

from channel import check
from job6 import sha
from patch7 import validate_manifest, check_snapshot
from targets6 import repo_identity, tracked_text, public, testable_paths


def prepare(root, output, paths, *, allow_isolated_tests=False):
    check(
        output.is_absolute() and output.resolve() == output and not os.path.lexists(output),
        "需要全新绝对目录",
    )
    check(
        root.is_absolute()
        and root.resolve(strict=True) == root
        and not output.is_relative_to(root)
        and not Path(__file__).resolve().is_relative_to(root),
        "仓库、应用和输出目录必须分开",
    )
    check(len(set(paths)) == len(paths), "路径重复")
    # Validate the explicit allowlist before reading any of its files.
    names = validate_manifest(dict.fromkeys(paths, "0" * 64))
    if allow_isolated_tests:
        check(testable_paths(names), "隔离测试需要根目录 Python 模块和 test_*.py")
    branch, head = repo_identity(root, output / "state")
    check(re.fullmatch(r"[A-Za-z0-9_][A-Za-z0-9._/-]*", branch), "分支名称不支持")
    originals = {name: tracked_text(root, head, name) for name in names}
    files = {name: sha(text.encode()) for name, text in originals.items()}
    check_snapshot(files, originals)
    check(repo_identity(root, output / "state") == (branch, head), "读取期间仓库变化")
    cfg = dict(
        kind="patch",
        label=f"审阅 {len(names)} 个文件",
        scope="仅允许生成和导出统一补丁，不写入目标仓库。",
        root=str(root),
        head=head,
        branch=branch,
        files=files,
    )
    if allow_isolated_tests:
        cfg.update(testMode="unittest71", scope="仅导出补丁，不写仓库。另行勾选授权才在本机只读沙箱运行候选 unittest。")
    output.mkdir(mode=0o700)
    with (output / "target.json").open("x") as stream:
        json.dump(cfg, stream, ensure_ascii=False, indent=2)
        stream.write("\n")
    return public(cfg)


def main():
    os.umask(0o077)
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--repo", type=Path, required=True, help="已授权、干净的 Git 仓库绝对路径")
    parser.add_argument("--out", type=Path, required=True, help="新建的私有预设目录绝对路径")
    parser.add_argument(
        "--allow-isolated-tests", action="store_true", help="允许在控制台另行授权只读隔离 unittest"
    )
    parser.add_argument("paths", nargs="+", help="2–4 个仓库相对路径")
    args = parser.parse_args()
    try:
        target = prepare(args.repo, args.out, args.paths, allow_isolated_tests=args.allow_isolated_tests)
    except Exception:
        raise SystemExit("预设未就绪。请核对新目录、干净分支及文件路径、权限和文本限制。") from None
    print("只读基线：", target["branch"], target["head"])
    for name, value in target["files"].items():
        print(name, value)
    print("预设指纹：", target["fingerprint"])
    print(
        shlex.join(
            [
                sys.executable,
                "-B",
                str(Path(__file__).resolve().with_name("launch.py")),
                "--state",
                str(args.out / "state"),
                "--target",
                str(args.out / "target.json"),
            ]
        )
    )


if __name__ == "__main__":
    main()
