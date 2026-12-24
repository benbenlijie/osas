"""Explicit, local-only flat source import. Never invoke Git in the shared checkout."""

import ast
import grp
import os
from pathlib import Path
import pwd
import re
import stat
import sys

from channel import check
import pick810
import repository86
from supervise4 import digest
import targets6


def owned(path, st):
    """Linux user-private groups only. Never accept a shared writer or an extended ACL."""
    if st.st_uid != os.getuid() or st.st_mode & 0o002:
        return False
    if not st.st_mode & 0o020:
        return True
    user = pwd.getpwuid(os.getuid())
    group = grp.getgrgid(st.st_gid)
    return (
        user.pw_uid != 0
        and user.pw_gid == st.st_gid == os.getgid()
        and group.gr_name == user.pw_name
        and not set(group.gr_mem) - {user.pw_name}
        and not any(v.pw_gid == st.st_gid and v.pw_uid != user.pw_uid for v in pwd.getpwall())
        and "system.posix_acl_access" not in os.listxattr(path, follow_symlinks=False)
    )


def _location(path, state, memory):
    check(type(path) is str and 0 < len(path) <= 4096 and path.isprintable(), "请输入本机子项目绝对路径")
    raw = Path(path)
    check(raw.is_absolute() and str(raw) == path and ".." not in raw.parts, "子项目路径不规范")
    root = raw.resolve(strict=True)
    # A system-owned mount alias such as /data is acceptable, not a user-controlled redirect.
    prefix = Path("/") / raw.parts[1] if len(raw.parts) > 1 else raw
    if root != raw:
        check(
            prefix.is_symlink()
            and prefix.lstat().st_uid == 0
            and prefix.resolve(strict=True) / raw.relative_to(prefix) == root
            and not any(p.is_symlink() for p in (raw, *raw.parents) if p != prefix),
            "仅支持系统管理的顶层路径别名，请使用真实路径",
        )
    check(
        re.fullmatch(r"[A-Za-z0-9_][A-Za-z0-9._-]*", root.name)
        and root.is_dir()
        and owned(root, root.stat()),
        "子项目须本人独占，不能由其他账号写入",
    )
    for excluded in (
        state,
        memory,
        Path(__file__).resolve().parent,
        Path.home() / ".codex",
        state.parent / "osas810-imports",
    ):
        check(not root.is_relative_to(excluded) and not excluded.is_relative_to(root), "子项目与运行目录重叠")
    parent = next((p for p in (root, *root.parents) if os.path.lexists(p / ".git")), None)
    check(parent and parent != root, "此模式只接受 Git 主仓内的子目录，整仓请取消子项目快照")
    check(
        not state.is_relative_to(parent)
        and not (state.parent / "osas810-imports").is_relative_to(parent)
        and not (Path.home() / ".codex/worktrees").is_relative_to(parent),
        "运行目录、快照及工作树须在父仓之外",
    )
    check(
        all(
            not piece.startswith(".")
            and piece.casefold() not in ("private", "secrets", "node_modules", "venv")
            for piece in root.relative_to(parent).parts
        ),
        "不支持隐藏、私有或依赖目录",
    )
    marker = parent / ".git"
    check(
        marker.resolve(strict=True) == marker
        and marker.is_dir()
        and owned(marker, marker.stat())
        and (marker / "HEAD").is_file()
        and not (marker / "HEAD").is_symlink(),
        "父仓 Git 身份异常",
    )
    for directory in root.parents:
        check(owned(directory, directory.stat()), "子项目上级存在共享写入权限")
        if directory == parent:
            break
    return root, parent


def _capture(path, state, memory):
    root, parent = _location(path, state, memory)
    marker = (parent / ".git").stat()
    directory = root.stat()
    fd = os.open(root, os.O_DIRECTORY | os.O_NOFOLLOW | os.O_RDONLY)
    files = {}
    total = 0
    try:
        check(os.path.samestat(directory, os.fstat(fd)), "目录在检查期间发生变化")
        names = []
        with os.scandir(fd) as entries:
            for entry in entries:
                check(len(names) < 2048, "子项目顶层条目过多")
                names.append(entry.name)
        selected, excluded = pick810.partition(names)
        for name in selected:
            st = os.stat(name, dir_fd=fd, follow_symlinks=False)
            check(
                stat.S_ISREG(st.st_mode)
                and st.st_nlink == 1
                and st.st_size <= 131072
                and owned(root / name, st),
                "候选源码含链接、特殊文件、共享写入或超限文件",
            )
            with os.fdopen(os.open(name, os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK, dir_fd=fd), "rb") as f:
                check(os.path.samestat(st, os.fstat(f.fileno())), "源码在读取前变化")
                data = f.read(131073)
                check(
                    os.fstat(f.fileno()).st_ctime_ns == st.st_ctime_ns and len(data) == st.st_size,
                    "源码在读取期间变化",
                )
            total += len(data)
            check(total <= 4194304 and b"\0" not in data, "子项目源码超限或含二进制内容")
            files[name] = data.decode("utf-8")
        check(
            _location(path, state, memory) == (root, parent)
            and os.path.samestat(directory, root.stat())
            and os.path.samestat(marker, (parent / ".git").stat())
            and directory.st_ctime_ns == root.stat().st_ctime_ns,
            "扫描期间子项目目录变化，请重新检查",
        )
    finally:
        os.close(fd)
    sha = digest(files)
    source = dict(
        path=str(root),
        parent=str(parent),
        excluded=excluded,
        identity=digest([str(root), directory.st_dev, directory.st_ino, marker.st_dev, marker.st_ino, sha]),
    )
    return source, files


def _import_hints(files, excluded):
    # Static hints only. Do not import modules, resolve host packages or send excluded names.
    outside, omitted = set(), set()
    for name, text in files.items():
        if not name.endswith(".py"):
            continue
        try:
            tree = ast.parse(text)
        except (SyntaxError, ValueError, RecursionError):
            continue
        for node in ast.walk(tree):
            if isinstance(node, ast.Import):
                modules = [alias.name for alias in node.names]
            elif isinstance(node, ast.ImportFrom) and node.module:
                modules = [node.module]
            else:
                continue
            for module in modules:
                top = module.split(".")[0]
                if top + ".py" in files or top in sys.stdlib_module_names or top == "pytest":
                    continue
                if top + ".py" in excluded or top in excluded:
                    omitted.add(top)
                else:
                    outside.add(top)
    return {"omitted": len(omitted), "external": len(outside)}


def preview(path, state, memory):
    try:
        source, files = _capture(path, state, memory)
        sha = digest(files)
        base = dict(snapshot=source, sourceSha=sha, stamp=source["identity"], branch="本地源码快照", head=sha)
        info = repository86.describe(Path(source["path"]), base, files)
        info["importHints"] = _import_hints(files, set(source["excluded"]))
        if not files:
            info["blocked"] = "未找到可纳入的顶层 .py / .js 源码；当前快照模式不递归子目录。"
        return info
    except (OSError, KeyError, RuntimeError, UnicodeError):
        raise ValueError("无法安全读取子项目，请检查路径、权限、用户组和 UTF-8 编码") from None


def materialize(path, state, memory, selected, job_id):
    """Only after the grants are verified. Preserve any partial initialization for inspection."""
    source, files = _capture(path, state, memory)
    check(source == selected["snapshot"] and digest(files) == selected["sourceSha"], "快照已变化，请重新检查")
    base = state.parent / "osas810-imports"
    check(
        base.resolve() == base
        and not base.is_relative_to(state)
        and not state.is_relative_to(base)
        and not base.is_relative_to(memory)
        and not memory.is_relative_to(base)
        and re.fullmatch("[a-f0-9]{24}", job_id),
        "快照存储位置异常",
    )
    base.mkdir(mode=0o700, exist_ok=True)
    check(base.stat().st_uid == os.getuid() and not base.stat().st_mode & 0o077, "快照存储必须私有")
    destination = base / job_id
    destination.mkdir(mode=0o700)
    repo = destination / selected["name"]
    repo.mkdir(mode=0o700)
    check(repo.resolve(strict=True) == repo, "快照路径异常")
    for name, body in files.items():
        with (repo / name).open("xb") as f:
            os.fchmod(f.fileno(), 0o600)
            f.write(body.encode())
    git = targets6.git
    git(repo, "init", "--template=", "-q", "-b", "codex/import810")
    git(repo, "add", "--force", "--", *files)
    git(
        repo,
        "-c",
        "user.name=OSAS local",
        "-c",
        "user.email=osas@localhost",
        "commit",
        "-qm",
        "chore(snapshot): bind owner-selected source subset",
    )
    baseline, actual = repository86.snapshot(repo, state)
    check(files == actual and selected["sourceSha"] == baseline["sourceSha"], "私有副本与授权源码不符")
    return str(repo), baseline
