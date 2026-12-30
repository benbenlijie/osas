"""OSAS 8.15: bounded worktree documentation and structural edits.

This module is deliberately opt-in. Existing projects keep the old
replace/create-only semantics unless the owner explicitly authorizes docs,
move/rename, or delete operations in the project form.
"""

import hashlib
import os
from pathlib import Path
import re
import stat

import addition87
from channel import check
import layout86
from targets6 import source_mode_ok


CODE = r"(?:[A-Za-z_][A-Za-z0-9_]*/){0,9}[A-Za-z_][A-Za-z0-9_.-]*\.(py|js)"
DOC = r"(?:[A-Za-z_][A-Za-z0-9_]*/){0,9}[A-Za-z_][A-Za-z0-9_.-]*\.(md|txt)"
_RESERVED = frozenset(
    {"__init__.py", "conftest.py", "setup.py", "sitecustomize.py", "usercustomize.py"}
)


def is_doc(path):
    return type(path) is str and re.fullmatch(DOC, path) is not None


def is_test(path):
    name = Path(path).name
    return name.startswith("test_") or name.endswith(("_test.py", ".test.js", ".spec.js", ".test.cjs", ".spec.cjs"))


def _layout(path):
    check(type(path) is str and 1 <= len(path) <= 240, "路径无效")
    layout86.validate([path])


def _sha(data):
    return hashlib.sha256(data).hexdigest()


def _existing_parents(files):
    return {p.rpartition("/")[0] for p in files}


def validate_plan(plan, repo, seen, edits, tests, create):
    """Validate optional moves/deletes and broader create rules.

    Returns the normalized ``(moves, deletes, create)`` lists. Existing callers
    that do not use the new fields still go through the original addition87
    rules when all flags are false.
    """
    check(type(plan) is dict and type(create) is list, "范围格式错误")
    moves = plan.get("moves", [])
    deletes = plan.get("deletes", [])
    allow_docs = repo.get("allowDocs", False)
    allow_move = repo.get("allowMove", False)
    allow_delete = repo.get("allowDelete", False)
    for name, value in (
        ("allowDocs", allow_docs),
        ("allowMove", allow_move),
        ("allowDelete", allow_delete),
    ):
        check(type(value) is bool, f"{name} 授权无效")
    check(set(plan) <= {"edits", "tests", "quotes", "reason", "create", "moves", "deletes"},
          "范围包含未知字段")
    if moves:
        check(allow_move, "未授权移动或重命名")
    if deletes:
        check(allow_delete, "未授权删除文件")
    check(type(moves) is list and all(type(m) is dict and set(m) == {"from", "to"} for m in moves),
          "move 列表格式无效")
    check(type(deletes) is list and all(type(d) is str for d in deletes), "delete 列表格式无效")
    existing = set(repo["files"])
    existing_cf = {p.casefold() for p in existing}
    seen_cf = {p.casefold() for p in seen}
    test_set = set(tests)
    affected = set(edits) | set(create) | set(deletes)
    move_from = []
    move_to = []
    for move in moves:
        src, dst = move["from"], move["to"]
        _layout(src)
        _layout(dst)
        check(src in edits and src in seen and src in existing, "移动源不在授权范围")
        check(src not in test_set and not is_test(src), "不允许移动测试入口")
        check(
            dst.casefold() not in existing_cf and dst.casefold() not in seen_cf,
            "移动目标已存在或已查看",
        )
        check(dst not in edits and dst not in tests and dst not in create and dst not in deletes,
              "移动目标冲突")
        for index in range(1, len(dst.split("/"))):
            check(
                "/".join(dst.split("/")[:index]).casefold() not in existing_cf,
                "移动目标与现有文件冲突",
            )
        check(Path(src).suffix == Path(dst).suffix, "移动须保持文件类型")
        if is_doc(src):
            check(allow_docs, "未授权文档移动")
        else:
            check(src.endswith((".py", ".js")) and dst.endswith((".py", ".js")), "只允许移动代码或文档")
        move_from.append(src)
        move_to.append(dst)
    check(len(set(move_from)) == len(move_from) and len(set(move_to)) == len(move_to),
          "重复移动路径")
    check(len({p.casefold() for p in move_to}) == len(move_to), "移动目标大小写冲突")
    check(not (set(deletes) & set(move_from)), "移动源不能同时删除")
    for path in deletes:
        _layout(path)
        check(path in edits and path in seen and path in existing, "删除源不在授权范围")
        check(path not in test_set and not is_test(path), "不允许删除测试入口")
    affected.update(move_from)
    affected.update(move_to)
    check(len(affected) <= repo["limit"], "修改和新建文件总数超过上限")
    if not (allow_docs or allow_move or allow_delete):
        addition87.validate(create, list(repo["files"]), edits, repo["limit"], repo["allowCreate"])
        return moves, deletes, create
    check(len(create) <= 4, "新增文件最多 4 份")
    parents = _existing_parents(existing)
    seen_paths = existing_cf | {p.casefold() for p in move_to}
    for path in create:
        _layout(path)
        check(path.casefold() not in seen_paths, "新增路径已存在")
        identity = path.casefold()
        seen_paths.add(identity)
        name = Path(path).name
        if name.endswith((".py", ".js")):
            check(repo["allowCreate"] is True, "未授权新建代码文件")
            check(re.fullmatch(r"[A-Za-z_][A-Za-z0-9_]*\.(py|js)", name), "非法的代码模块名")
            check(name not in _RESERVED, "禁止新建保留文件")
        elif name.endswith((".md", ".txt")):
            check(allow_docs, "未授权新建文档")
        else:
            raise ValueError("不支持的新建文件类型")
        check(not is_test(path), "新建仅限非测试文件")
        for index in range(1, len(path.split("/"))):
            check(
                "/".join(path.split("/")[:index]).casefold() not in existing_cf,
                "新增路径与现有文件冲突",
            )
        parent = path.rpartition("/")[0]
        if parent not in parents:
            check(allow_move, "未授权新建目录")
    return moves, deletes, create


def _open_dir(root, rel, *, create=False):
    parts = [p for p in rel.split("/") if p]
    fd = os.open(root, os.O_RDONLY | os.O_DIRECTORY | os.O_NOFOLLOW)
    try:
        for part in parts:
            try:
                nxt = os.open(part, os.O_RDONLY | os.O_DIRECTORY | os.O_NOFOLLOW, dir_fd=fd)
            except FileNotFoundError:
                if not create:
                    raise
                os.mkdir(part, 0o700, dir_fd=fd)
                nxt = os.open(part, os.O_RDONLY | os.O_DIRECTORY | os.O_NOFOLLOW, dir_fd=fd)
            os.close(fd)
            fd = nxt
        return fd
    except Exception:
        os.close(fd)
        raise


def _read_once(root, path, expected=None):
    parent = _open_dir(root, path.rpartition("/")[0])
    try:
        name = path.rsplit("/", 1)[-1]
        fd = os.open(name, os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK, dir_fd=parent)
        try:
            info = os.fstat(fd)
            check(
                stat.S_ISREG(info.st_mode)
                and info.st_uid == os.getuid()
                and info.st_nlink == 1
                and source_mode_ok(info.st_mode),
                "源文件权限或类型异常",
            )
            with os.fdopen(os.dup(fd), "rb") as stream:
                data = stream.read(131073)
        finally:
            os.close(fd)
        check(0 < len(data) <= 131072 and b"\0" not in data, "源文件内容无效")
        check(expected is None or _sha(data) == expected, "源文件摘要已变化")
        return data, info
    finally:
        os.close(parent)


def create_once(root, allowed, path, content, *, allow_docs=False, allow_new_dirs=False):
    root = Path(root)
    check(root.is_absolute() and root.resolve(strict=True) == root, "工作树根目录异常")
    check(type(path) is str and path in allowed, "新建路径未授权")
    _layout(path)
    check(path.endswith((".py", ".js", ".md", ".txt")), "不支持的新建文件类型")
    if path.endswith((".md", ".txt")):
        check(allow_docs, "未授权新建文档")
    check(type(content) is str and content.strip() and "\0" not in content and "\r" not in content,
          "新建内容无效")
    data = content.encode("utf-8")
    check(len(data) <= 131072, "新建内容过大")
    parent = _open_dir(root, path.rpartition("/")[0], create=allow_new_dirs)
    try:
        name = path.rsplit("/", 1)[-1]
        fd = os.open(name, os.O_WRONLY | os.O_CREAT | os.O_EXCL | os.O_NOFOLLOW,
                     0o600, dir_fd=parent)
        try:
            pending = memoryview(data)
            while pending:
                n = os.write(fd, pending)
                check(n > 0, "写入失败")
                pending = pending[n:]
            os.fsync(fd)
        finally:
            os.close(fd)
        with os.fdopen(os.open(name, os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK, dir_fd=parent),
                       "rb") as stream:
            check(stream.read(len(data) + 1) == data, "新建回读不一致")
        return _sha(data)
    finally:
        os.close(parent)


def move_once(root, allowed, path, before, to, *, allow_new_dirs=False):
    root = Path(root)
    check(root.is_absolute() and root.resolve(strict=True) == root, "工作树根目录异常")
    check(type(path) is str and type(to) is str, "移动路径无效")
    _layout(path)
    _layout(to)
    check(path in allowed and to in allowed, "移动路径未授权")
    check(path != to and Path(path).suffix == Path(to).suffix, "移动目标无效")
    data, _ = _read_once(root, path, before)
    dst_parent = _open_dir(root, to.rpartition("/")[0], create=allow_new_dirs)
    try:
        src_parent = _open_dir(root, path.rpartition("/")[0])
        try:
            src_name = path.rsplit("/", 1)[-1]
            dst_name = to.rsplit("/", 1)[-1]
            try:
                os.stat(dst_name, dir_fd=dst_parent, follow_symlinks=False)
                raise ValueError("目标已存在")
            except FileNotFoundError:
                pass
            os.rename(src_name, dst_name, src_dir_fd=src_parent, dst_dir_fd=dst_parent)
            try:
                with os.fdopen(
                    os.open(dst_name, os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK, dir_fd=dst_parent),
                    "rb",
                ) as stream:
                    check(stream.read(len(data) + 1) == data, "移动回读不一致")
                try:
                    os.stat(src_name, dir_fd=src_parent, follow_symlinks=False)
                    raise ValueError("移动源仍存在")
                except FileNotFoundError:
                    pass
            except Exception:
                try:
                    os.rename(dst_name, src_name, src_dir_fd=dst_parent, dst_dir_fd=src_parent)
                except OSError:
                    pass
                raise
            return _sha(data)
        finally:
            os.close(src_parent)
    finally:
        os.close(dst_parent)


def delete_once(root, allowed, path, before):
    root = Path(root)
    check(root.is_absolute() and root.resolve(strict=True) == root, "工作树根目录异常")
    check(type(path) is str and path in allowed, "删除路径未授权")
    data, _ = _read_once(root, path, before)
    parent = _open_dir(root, path.rpartition("/")[0])
    try:
        name = path.rsplit("/", 1)[-1]
        os.unlink(name, dir_fd=parent)
        try:
            os.stat(name, dir_fd=parent, follow_symlinks=False)
        except FileNotFoundError:
            return None
        # Best-effort rollback if the unlink was not reflected.
        try:
            fd = os.open(name, os.O_WRONLY | os.O_CREAT | os.O_EXCL | os.O_NOFOLLOW,
                         0o600, dir_fd=parent)
            try:
                os.write(fd, data)
            finally:
                os.close(fd)
        except OSError:
            pass
        raise ValueError("删除核对失败")
    finally:
        os.close(parent)
