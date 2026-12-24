"""Local-only selection of an owned, clean Git root. No model requests or source execution."""

import hashlib
import os
from pathlib import Path
import re
import stat
import subprocess

from channel import check
import layout86
import scan86
import profile87
import runner87
import targets6
from supervise4 import digest

MODULE = r"(?:[A-Za-z_][A-Za-z0-9_]*/){0,5}[A-Za-z_][A-Za-z0-9_]*\.py"
TEST = r"(?:[A-Za-z_][A-Za-z0-9_]*/){0,5}test_[A-Za-z0-9_]+\.py"
METADATA = {".gitignore", "LICENSE", "pyproject.toml", "setup.cfg", "pytest.ini"}


def choose():
    try:
        r = subprocess.run(
            ["/usr/bin/zenity", "--file-selection", "--directory", "--title=选择可信 Git 仓库"],
            stdin=subprocess.DEVNULL,
            capture_output=True,
            timeout=90,
        )
        if r.returncode == 0:
            return r.stdout.decode().removesuffix("\n")
    except (OSError, subprocess.SubprocessError, UnicodeError):
        pass
    raise ValueError("未选择目录或本机无图形对话框。可以直接粘贴本机仓库绝对路径。")


def read_sources(root, head=None):
    check(root.resolve(strict=True) == root, "目录不安全")
    files = {}
    total = 0

    def walk(directory, depth):
        nonlocal total
        check(depth <= 9, "目录过深")
        check(
            directory.stat().st_uid == os.getuid() and not directory.stat().st_mode & 0o022,
            "拒绝共享可写目录",
        )
        for path in directory.iterdir():
            if not depth and path.name == ".git":
                continue
            check(not path.is_symlink() and path.resolve(strict=True) == path, "源码目录不能含符号链接")
            if path.is_dir():
                check(
                    re.fullmatch("[A-Za-z_][A-Za-z0-9_-]*", path.name)
                    and path.name.lower()
                    not in ("node_modules", "venv", "__pycache__", "build", "dist", "private", "secrets"),
                    "含缓存或不支持的目录，请使用干净源码副本",
                )
                walk(path, depth + 1)
                continue
            name = path.relative_to(root).as_posix()
            if name not in METADATA:
                try:
                    layout86.validate([name], project=True)
                except ValueError:
                    raise ValueError(
                        "包含敏感或不支持的文件名，请使用干净、可分享的源码副本"
                    ) from None
            st = path.lstat()
            check(
                len(files) < 256
                and stat.S_ISREG(st.st_mode)
                and st.st_nlink == 1
                and st.st_uid == os.getuid()
                and stat.S_IMODE(st.st_mode) in (0o600, 0o640, 0o644)
                and st.st_size <= 131072,
                "文件类型、数量、权限或大小不支持",
            )
            with os.fdopen(os.open(path, os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK), "rb") as stream:
                check(os.path.samestat(st, os.fstat(stream.fileno())), "源文件变化")
                raw = stream.read(131073)
            total += len(raw)
            check(total <= 4194304 and len(raw) <= 131072 and b"\0" not in raw, "含二进制或超限文件")
            files[name] = raw.decode("utf-8")

    walk(root, 0)
    check(len(set(k.casefold() for k in files)) == len(files), "路径大小写冲突")
    if head:
        entries = targets6.git(root, "ls-tree", "-rz", head).rstrip(b"\0").split(b"\0")
        check(len(entries) == len(files), "仅支持全部已提交的源码，不能包含忽略文件")
        for line in entries:
            meta, name = line.split(b"\t", 1)
            name = name.decode()
            check(meta.startswith(b"100644 blob ") and name in files, "提交范围不符")
            raw = files[name].encode()
            blob = b"blob " + str(len(raw)).encode() + b"\0" + raw
            check(hashlib.sha1(blob).hexdigest().encode() == meta.split()[-1], "当前文件与 Git 提交不一致")
    return dict(sorted(files.items()))


def snapshot(root, state):
    check(
        root.is_absolute()
        and root.resolve(strict=True) == root
        and root.is_dir()
        and root.stat().st_uid == os.getuid()
        and not root.stat().st_mode & 0o022
        and not Path(__file__).resolve().is_relative_to(root)
        and not root.is_relative_to(Path(__file__).resolve().parent)
        and not root.is_relative_to(Path.home() / ".codex" / "worktrees")
        and not (Path.home() / ".codex" / "worktrees").is_relative_to(root)
        and re.fullmatch("[A-Za-z0-9_][A-Za-z0-9._-]*", root.name),
        "请选择本人独占、无别名的 Git 主仓；如为仓库子目录，请勾选「子项目源码快照」后重查",
    )
    git = root / ".git"
    check(
        git.is_dir()
        and git.resolve() == git
        and git.stat().st_uid == os.getuid()
        and not git.stat().st_mode & 0o022,
        "此处不是可信 Git 主仓库；若为子目录，请勾选「子项目源码快照」后重查",
    )
    branch, head = targets6.repo_identity(root, state)
    check(
        re.fullmatch("[a-f0-9]{40}", head) and re.fullmatch("[A-Za-z0-9_][A-Za-z0-9._/-]*", branch),
        "不支持的 Git 分支或对象格式",
    )
    files = read_sources(root, head)
    check((branch, head) == targets6.repo_identity(root, state), "盘点期间仓库发生变化")
    stamp = digest([str(root), git.stat().st_dev, git.stat().st_ino, branch, head, digest(files)])
    return dict(branch=branch, head=head, stamp=stamp, sourceSha=digest(files)), files


def preview(path, state, memory):
    check(type(path) is str and 0 < len(path) <= 4096 and path.isprintable(), "请输入本机绝对路径")
    root = Path(path)
    check(
        str(root) == path and not (memory.is_relative_to(root) or root.is_relative_to(memory)),
        "项目与记忆库须分开",
    )
    try:
        base, files = snapshot(root, state)
    except (OSError, subprocess.SubprocessError, UnicodeError, RuntimeError):
        raise ValueError("无法打开仓库，请核对 Git、路径、文件权限和 UTF-8 编码") from None
    return describe(root, base, files)


def describe(root, base, files):
    report = scan86.analyze(files)
    editable, profiles, unsupported = profile87.candidates(files, report)
    docs = sorted(
        p
        for p, v in files.items()
        if re.fullmatch(profile87.DOC, p)
        and p not in report["invalid"]
        and v.strip()
        and len(v) <= 96000
        and "\r" not in v
    )
    report["frameworks"] = sorted(
        set(report["frameworks"]) | set(profiles.values()) | ({"node:test"} if unsupported else set())
    )
    # Test only controller-owned probes, before the user pays for investigation.
    missing = sorted(k for k in set(profiles.values()) - {"unittest"} if not runner87.probe(k))
    disabled = {n: k for n, k in profiles.items() if k in missing}
    profiles = {n: k for n, k in profiles.items() if k not in missing}
    tests = list(profiles)
    kinds = set(profiles.values())
    editable = [
        n
        for n in editable
        if n not in disabled
        and ("quickjs" in kinds if n.endswith(".js") else bool(kinds & {"unittest", "pytest"}))
    ]
    reason = ""
    if missing and not tests:
        reason = "测试环境自检未通过：" + ", ".join(missing) + "。请使用带依赖的环境启动，不会改用宿主测试。"
    elif not tests:
        reason = "无可运行的 unittest、pytest 或同步 QuickJS 测试；不执行 node:test、npm 或安装脚本。"
    elif not any(not profile87.is_test(k) for k in editable):
        reason = "无可编辑的 Python 或 JavaScript 实现模块。"
    return dict(
        **base,
        name=root.name,
        report=report,
        editable=editable,
        docs=docs,
        profiles=profiles,
        unsupported=unsupported,
        disabled=disabled,
        tests=tests,
        files=list(files),
        blocked=reason,
    )
