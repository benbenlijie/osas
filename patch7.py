"""OSAS change review. Single-file primitives extracted from targets6.py (Alpha 6.1)."""

import difflib
import re
import unicodedata

from channel import check
from job6 import sha

FILE_STEM = r"[A-Za-z0-9_][A-Za-z0-9._-]*(/[A-Za-z0-9_][A-Za-z0-9._-]*)*\."
FILE_PATTERN = FILE_STEM + r"(py|md|txt|json|js|ts|css|html)"
WORKTREE_PATTERN = FILE_PATTERN + "|" + FILE_STEM + "cjs"


def text_bytes(text, *, worktree=False):
    check(
        type(text) is str and text.strip() and len(text) <= (96000 if worktree else 24000), "需要完整非空文本"
    )
    check(
        all(c in "\t\n" or unicodedata.category(c) not in ("Cc", "Cf", "Cs", "Zl", "Zp") for c in text),
        "仅支持 UTF-8、LF 文本，不允许隐藏控制符",
    )
    return text.encode()


def file_diff(name, old, new):
    new_lines = [] if new is None else new.splitlines(keepends=True)
    diff = difflib.unified_diff(
        (old or "").splitlines(keepends=True),
        new_lines,
        "/dev/null" if old is None else "a/" + name,
        "/dev/null" if new is None else "b/" + name,
    )
    return "".join(
        line if line.endswith("\n") else line + "\n\\ No newline at end of file\n" for line in diff
    )


def validate_manifest(files, *, worktree=False):
    low, high = (1, 100) if worktree else (2, 4)
    check(type(files) is dict and low <= len(files) <= high, f"文件清单必须是含 {low}–{high} 项的字典")
    seen = set()
    for path, digest in files.items():
        check(type(path) is str and 1 <= len(path) <= 240, "文件路径类型或长度无效")
        check(re.fullmatch(WORKTREE_PATTERN if worktree else FILE_PATTERN, path) is not None, "文件路径无效")
        check(
            (worktree and digest is None) or (type(digest) is str and re.fullmatch(r"[0-9a-f]{64}", digest)),
            "SHA-256 格式无效",
        )
        key = path.casefold()
        check(key not in seen, "文件路径大小写冲突")
        for other in seen:
            check(not key.startswith(other + "/") and not other.startswith(key + "/"), "文件路径存在父子冲突")
        seen.add(key)
    return sorted(files)


def check_snapshot(files, original, *, worktree=False):
    paths = validate_manifest(files, worktree=worktree)
    check(type(original) is dict, "原文必须是字典")
    check(all(type(path) is str for path in original), "原文路径必须是字符串")
    check(original.keys() == files.keys(), "原文路径与清单不一致")
    total = 0
    for path in paths:
        text = original[path]
        if worktree and files[path] is None:
            check(text is None, "新增路径必须无基线")
            continue
        data = text_bytes(text, worktree=worktree)
        total += len(text)
        check(total <= (96000 if worktree else 24000), "原文合计超过字符限制")
        check(sha(data) == files[path], "原文摘要与清单不一致")
    return paths


def build_patch(files, original, draft, *, worktree=False):
    paths = check_snapshot(files, original, worktree=worktree)
    check(type(draft) is dict, "草稿必须是字典")
    check(all(type(path) is str for path in draft), "草稿路径必须是字符串")
    check(draft.keys() == files.keys(), "草稿路径与清单不一致")
    total = 0
    draft_bytes = {}
    for path in paths:
        if original[path] is None and draft[path] is None:
            continue
        if draft[path] is not None:
            draft_bytes[path] = text_bytes(draft[path], worktree=worktree)
            total += len(draft[path])
            check(total <= (96000 if worktree else 24000), "草稿合计超过字符限制")

    parts = []
    changes = []
    for path in paths:
        if original[path] == draft[path]:
            continue
        diff = file_diff(path, original[path], draft[path])
        parts.append(diff)
        body = diff.splitlines()[2:]
        changes.append(
            {
                "path": path,
                "beforeSha": files[path],
                "afterSha": None if draft[path] is None else sha(draft_bytes[path]),
                "additions": sum(line.startswith("+") for line in body),
                "deletions": sum(line.startswith("-") for line in body),
            }
        )
    check(bool(changes), "草稿没有实际变化")
    patch = "".join(parts)
    return {"patch": patch, "patchSha": sha(patch.encode("utf-8")), "changes": changes}


def check_review(files, original, draft, evidence, *, worktree=False) -> None:
    changes = build_patch(files, original, draft, worktree=worktree)["changes"]
    changed = {change["path"] for change in changes}
    check(type(evidence) is dict, "审阅引文必须是字典")
    check(all(type(path) is str for path in evidence), "引文路径必须是字符串")
    check(evidence.keys() == changed, "引文路径与实际变更文件不一致")
    for path, quote in evidence.items():
        check(type(quote) is str and 1 <= len(quote) <= 500, "引文必须是 1–500 个字符的字符串")
        check(bool(quote.strip()), "引文不能是纯空白")
        body = original[path] if draft[path] is None else draft[path]
        check(body is not None and quote in body, "引文未命中对应草稿正文")
    return None
