"""Controller-only capabilities. Web repository selections are bound by the local controller, not by agents."""

import fcntl
import json
import os
from pathlib import Path
import re
import secrets
import stat
import subprocess
import sys
import time

import patch7
from patch7 import text_bytes

from channel import check
from engines5 import invoke
from job6 import freeze, read_file, sha
from supervise4 import digest, unique_fields, sync_directory


def source_mode_ok(st_mode):
    """Accept executable bits forced by mounts, but no shared writes or special bits."""
    mode = stat.S_IMODE(st_mode)
    return (mode & 0o600) == 0o600 and not mode & 0o7022


def git(root, *args, input_bytes=None):
    result = subprocess.run(
        [
            "/usr/bin/git",
            "--no-optional-locks",
            "-c",
            "core.fsmonitor=false",
            "-c",
            "core.hooksPath=/dev/null",
            *args,
        ],
        cwd=root,
        input=input_bytes,
        capture_output=True,
        timeout=6,
        env={
            "PATH": "/usr/bin:/bin",
            "GIT_CONFIG_NOSYSTEM": "1",
            "GIT_CONFIG_GLOBAL": "/dev/null",
            "GIT_TERMINAL_PROMPT": "0",
            "GIT_ALLOW_PROTOCOL": "",
            "GIT_NO_REPLACE_OBJECTS": "1",
            "LC_ALL": "C",
        },
    )
    if args[0] == "config" and result.returncode == 1:
        return b""
    result.check_returncode()
    return result.stdout


def repo_identity(root, state):
    check(
        root.is_absolute()
        and root.resolve(strict=True) == root
        and (root / ".git").is_dir()
        and not (root / ".git").is_symlink()
        and not state.is_relative_to(root)
        and not root.is_relative_to(state),
        "须为独立普通 Git 根目录",
    )
    check(
        not any(
            os.path.lexists(root / ".git" / n)
            for n in (
                "index.lock",
                "HEAD.lock",
                "MERGE_HEAD",
                "CHERRY_PICK_HEAD",
                "REVERT_HEAD",
                "rebase-apply",
                "rebase-merge",
            )
        ),
        "仓库正被占用",
    )
    check(not git(root, "config", "--name-only", "--get-regexp", r"^filter\."), "仓库包含外部过滤器")
    check(git(root, "rev-parse", "--show-toplevel").rstrip(b"\n") == os.fsencode(root), "仓库根目录不符")
    ref = git(root, "symbolic-ref", "HEAD").decode().strip()
    check(ref.startswith("refs/heads/"), "须为本地分支")
    branch = ref.removeprefix("refs/heads/")
    head = git(root, "rev-parse", "HEAD").decode().strip()
    check(
        not git(root, "status", "--porcelain=v1", "--untracked-files=normal", "--ignore-submodules=all"),
        "仓库非干净状态，请保留现场并核对",
    )
    return branch, head


def tracked_text(root, head, name, *, worktree=False):
    path = root / name
    data = read_file(path, 131072 if worktree else 96000, private=False)
    check(
        source_mode_ok(path.stat().st_mode)
        and git(root, "cat-file", "blob", head + ":" + name) == data
        and git(root, "ls-tree", head, "--", name).startswith(b"100644 blob "),
        "文件必须与冻结摘要和已提交的普通文件一致",
    )
    text = data.decode("utf-8")
    text_bytes(text, worktree=worktree)
    return text


def baseline(cfg, state):
    root = Path(cfg["root"])
    identity = cfg["branch"], cfg["head"]
    check(repo_identity(root, state) == identity, "仓库或分支基线不符")
    if cfg["kind"] == "patch":
        names = patch7.validate_manifest(cfg["files"], worktree="tree" in cfg)
        original = {}
        for name in names:
            if cfg["files"][name] is None:
                check(cfg.get("layout") == "auto86" and not os.path.lexists(root / name), "新增路径已被占用")
                original[name] = None
            else:
                original[name] = tracked_text(root, cfg["head"], name, worktree="tree" in cfg)
        patch7.check_snapshot(cfg["files"], original, worktree="tree" in cfg)
        check(repo_identity(root, state) == identity, "读取期间仓库发生变化")
        return original
    text = tracked_text(root, cfg["head"], cfg["file"])
    check(sha(text.encode()) == cfg["fileSha"], "文件与冻结摘要不一致")
    return text


def ssh_config(cfg):
    # No includes, Match exec, proxy, local commands or user-supplied SSH options.
    data = read_file(cfg["sshConfig"])
    check(sha(data) == cfg["sshConfigSha"], "SSH 配置变化")
    lines = [line.split() for line in data.decode("ascii").splitlines() if line.strip()]
    check(
        lines and lines[0] == ["Host", cfg["alias"]] and all(len(row) == 2 for row in lines),
        "专用 Host 不匹配",
    )
    fields = unique_fields(lines[1:])
    check(
        fields.keys() == {"HostName", "User", "Port", "IdentityFile", "UserKnownHostsFile"}
        and re.fullmatch(r"[a-zA-Z0-9][a-zA-Z0-9_.-]*", fields["HostName"])
        and re.fullmatch(r"[a-zA-Z0-9_][a-zA-Z0-9_.-]*", fields["User"])
        and fields["Port"].isdigit()
        and 1 <= int(fields["Port"]) <= 65535,
        "专用 SSH 配置无效",
    )
    for key in ("IdentityFile", "UserKnownHostsFile"):
        path = Path(fields[key])
        check(
            re.fullmatch(r"/[a-zA-Z0-9_./-]+", fields[key])
            and path.resolve(strict=True) == path
            and path.is_file()
            and path.stat().st_uid == os.getuid()
            and not path.stat().st_mode & 0o077,
            "SSH 文件权限或路径异常",
        )
    return fields


def testable_paths(files):
    return all(re.fullmatch(r"[A-Za-z_][A-Za-z0-9_]*\.py", p) for p in files) and any(
        p.startswith("test_") for p in files
    )


def load(path, state):
    if path is None:
        return None
    internal = path.is_relative_to(state)
    check(
        not internal
        or re.fullmatch(r"job-[a-f0-9]{24}/prepared/target.json", path.relative_to(state).as_posix()),
        "预设须与运行状态分开",
    )
    cfg = json.loads(read_file(path, 65536 if internal else 32768), object_pairs_hook=unique_fields)
    common = {"kind", "label", "scope"}
    kind = cfg["kind"]
    if internal:
        check(kind == "patch" and "tree" in cfg and cfg.get("layout") == "auto86", "内部预设仅限自动工作树")
    check(
        kind in ("repo", "patch", "local", "ssh")
        and all(
            type(cfg[k]) is str
            for k in cfg
            if k not in ("files", "moves", "deletes", "allowMove", "allowDelete", "allowDocs")
        ),
        "预设类型无效",
    )
    for k, n in [("label", 60), ("scope", 500)]:
        check(cfg[k].strip() and cfg[k].isprintable() and len(cfg[k]) <= n, "预设说明无效")
    if kind in ("repo", "patch"):
        extra = {"files"} if kind == "patch" else {"file", "fileSha"}
        if kind == "patch" and "tree" in cfg:
            extra.update({"tree", "suite", "sourceSha"})
            if cfg.get("layout") == "auto86":
                extra.update({"layout", "profiles"})
                for key in ("allowMove", "allowDelete", "allowDocs", "moves", "deletes"):
                    if key in cfg:
                        extra.add(key)
        elif kind == "patch" and cfg.get("testMode") == "unittest71":
            extra.add("testMode")
        root = Path(cfg["root"])
        check(
            set(cfg) == common | {"root", "branch", "head"} | extra
            and root.is_absolute()
            and root.resolve(strict=True) == root
            and not path.is_relative_to(root)
            and not state.is_relative_to(root)
            and not root.is_relative_to(state)
            and not Path(__file__).resolve().is_relative_to(root)
            and re.fullmatch(r"[A-Za-z0-9_][A-Za-z0-9._/-]*", cfg["branch"])
            and re.fullmatch("[a-f0-9]{40}|[a-f0-9]{64}", cfg["head"]),
            "仓库预设不完整或路径不安全",
        )
        if kind == "patch":
            patch7.validate_manifest(cfg["files"], worktree="tree" in cfg)
            if "tree" in cfg:
                import workspace8

                workspace8.validate(cfg)
                check(
                    internal or (path == state.parent / "target.json" and state.name == "state"),
                    "工作树绑定目录不符",
                )
            if "testMode" in cfg:
                check(testable_paths(cfg["files"]), "隔离测试预设需要根目录 Python 模块和 test_*.py")
        else:
            check(
                re.fullmatch(patch7.FILE_PATTERN, cfg["file"])
                and re.fullmatch("[a-f0-9]{64}", cfg["fileSha"]),
                "单文件路径或摘要无效",
            )
    else:
        keys = {"recipe"} if kind == "local" else {"alias", "sshConfig", "sshConfigSha"}
        check(
            set(cfg) == common | keys | {"slot", "recipeSha"}
            and re.fullmatch("[a-f0-9]{32}", cfg["slot"])
            and re.fullmatch("[a-f0-9]{64}", cfg["recipeSha"]),
            "需要冻结作业与一次性槽位",
        )
        if kind == "local":
            root, _, _ = freeze(cfg["recipe"], cfg["slot"], cfg["recipeSha"])
            check(not root.is_relative_to(state) and not state.is_relative_to(root), "作业与状态目录须分开")
        else:
            check(
                re.fullmatch(r"[a-zA-Z0-9][a-zA-Z0-9_-]{0,62}", cfg["alias"]),
                "SSH 专用配置不匹配",
            )
            fields = ssh_config(cfg)
            cfg["hostFileSha"] = sha(read_file(fields["UserKnownHostsFile"]))
    return cfg


def public(cfg):
    if not cfg:
        return None
    return dict(
        {
            k: cfg[k]
            for k in cfg.keys() - {"root", "recipe", "alias", "sshConfig", "sshConfigSha", "hostFileSha"}
        },
        fingerprint=digest(cfg),
    )


def bind(path, state, target):
    cfg = load(path, state)
    check(cfg and public(cfg) == target, "预设已撤回或变化")
    if cfg["kind"] in ("repo", "patch"):
        return baseline(cfg, state)
    check(not os.path.lexists(state / ("claim-" + cfg["slot"])), "此槽位已有操作记录")
    if cfg["kind"] == "local":
        root, _, _ = freeze(cfg["recipe"], cfg["slot"], cfg["recipeSha"])
        check(not os.path.lexists(root / cfg["slot"]), "本地槽位已占用，禁止重发")
    return ""


def check_syntax(name, draft):
    if draft is None:
        return
    if name.endswith(".json"):
        parsed = json.loads(draft, object_pairs_hook=unique_fields)
        json.dumps(parsed, allow_nan=False, ensure_ascii=False).encode()
    elif name.endswith(".py"):
        # Syntax check in a disposable interpreter. Never import or run the draft.
        try:
            subprocess.run(
                [
                    sys.executable,
                    "-I",
                    "-B",
                    "-c",
                    "import sys; compile(sys.stdin.buffer.read(), '<candidate>', 'exec')",
                ],
                input=draft.encode(),
                capture_output=True,
                timeout=4,
                check=True,
            )
        except (OSError, subprocess.SubprocessError):
            raise ValueError("候选语法检查失败") from None


def preview(s):
    target = s["config"]["target"]
    draft = s["draft"]
    if target["kind"] == "patch":
        result = patch7.build_patch(
            target["files"], s["config"]["original"], draft, worktree="tree" in target
        )
        check(result["changes"] == s["changes"], "变更摘要不匹配")
        patch7.check_review(
            target["files"], s["config"]["original"], draft, s["evidence"], worktree="tree" in target
        )
        return result["patch"]
    if target["kind"] == "repo":
        old = s["config"]["original"]
        check(text_bytes(draft) != old.encode(), "没有修改")
        name = target["file"]
        check_syntax(name, draft)
        return patch7.file_diff(name, old, draft)
    return (
        "固定作业："
        + target["label"]
        + "\n"
        + target["scope"]
        + "\n槽位："
        + target["slot"]
        + "\n配方 SHA-256："
        + target["recipeSha"]
    )


def proposal(s):
    items = [s["id"], s["seal"], s["draft"], s["review"], s["sessions"], s["calls"], s["check"]]
    if s["config"].get("oversight"):
        import supervision81 as sup

        check(
            s.get("routeSeal") == sup.scope(s)
            and s.get("reviewSha") == digest(s["draft"])
            and not sup.remaining(s)
            and s["checkpoints"][-1]["verdict"] == "ALIGNED"
            and not s["checkpoints"][-1]["card"]["remaining"],
            "最终监督状态失配",
        )
        check(s["finalSeal"] == sup.final_seal(s), "最终监督记录不符")
        items.extend([s["routeSeal"], s["orders"], s["checkpoints"]])
    if s["config"]["target"]["kind"] == "patch":
        items.extend([s["evidence"], s["changes"], sha(s["preview"].encode())])
        if s["config"].get("treeWrite"):
            check(s.get("workLog") and s["config"].get("isolatedTests"), "缺少直接开发证据")
            items.append(s["workLog"])
        if s["config"].get("isolatedTests"):
            receipt = s.get("testReceipt") or {}
            check(
                receipt.get("status") == "PASS" and receipt.get("draftSha") == digest(s["draft"]),
                "缺少当前候选的隔离测试通过记录",
            )
            items.append(receipt)
    return digest(items)


def replace(cfg, state, draft, deadline, cancelled):
    path = Path(cfg["root"]) / cfg["file"]
    check(path.resolve(strict=True) == path, "目录变化")
    data = text_bytes(draft)
    fd = os.open(path.parent, os.O_RDONLY | os.O_NOFOLLOW | os.O_DIRECTORY)
    try:
        fcntl.flock(fd, fcntl.LOCK_EX | fcntl.LOCK_NB)
        baseline(cfg, state)
        before = os.stat(path.name, dir_fd=fd, follow_symlinks=False)
        check(os.path.samestat(os.fstat(fd), path.parent.stat()) and stat.S_ISREG(before.st_mode), "目录冲突")
        tmp = ".osas-" + secrets.token_hex(12)
        with os.fdopen(
            os.open(tmp, os.O_CREAT | os.O_EXCL | os.O_WRONLY | os.O_NOFOLLOW, 0o600, dir_fd=fd), "wb"
        ) as f:
            f.write(data)
            f.flush()
            os.fchmod(f.fileno(), stat.S_IMODE(before.st_mode))
            os.fsync(f.fileno())
        check(
            path.resolve(strict=True) == path
            and os.path.samestat(os.fstat(fd), path.parent.stat())
            and sha(read_file(path, 96000, private=False)) == cfg["fileSha"]
            and before == os.stat(path.name, dir_fd=fd, follow_symlinks=False)
            and not cancelled()
            and time.time() < deadline,
            "写入前文件变化或超时，保留现场",
        )
        os.replace(tmp, path.name, src_dir_fd=fd, dst_dir_fd=fd)
        os.fsync(fd)
        check(read_file(path, 96000, private=False) == data, "独立回读失败")
        return dict(beforeSha=cfg["fileSha"], resultSha=sha(data), readback=True)
    finally:
        os.close(fd)


def patch_file(state, s):
    folder = state / ("job-" + s["id"])
    check(folder.parent == state and folder.resolve(strict=True) == folder, "项目目录异常")
    return folder / "review.patch"


def export_patch(cfg, state, s, deadline, cancelled):
    check(baseline(cfg, state) == s["config"]["original"], "仓库基线变化")
    if cfg.get("tree"):
        import workspace8

        workspace8.inspect_tree(cfg, state, s["draft"])
    data = s["preview"].encode()
    git(Path(cfg["root"]), "apply", "--check", "--whitespace=nowarn", "-", input_bytes=data)
    dest = patch_file(state, s)
    check(not cancelled() and time.time() < deadline, "已过期")
    with dest.open("xb") as out:
        os.fchmod(out.fileno(), 0o600)
        out.write(data)
        out.flush()
        os.fsync(out.fileno())
    sync_directory(dest.parent)
    check(read_file(dest, 2_097_152) == data, "补丁回读失败")
    return dict(
        resultSha=sha(data), exported=True, applied=False, changedFiles=len(s["changes"]), head=cfg["head"]
    )


def execute(path, state, s, req, cancelled):
    target = s["config"]["target"]
    check(
        req["proposal"] == proposal(s) and not s.get("result") and preview(s) == s["preview"],
        "审批内容不一致",
    )
    cfg = load(path, state)
    check(cfg and public(cfg) == target, "预设不一致")
    deadline = min(s["deadline"], req["at"] + 150)
    check(not cancelled() and deadline > time.time(), "已过期")
    if cfg["kind"] == "patch":
        return export_patch(cfg, state, s, deadline, cancelled)
    if cfg["kind"] == "repo":
        return replace(cfg, state, s["draft"], deadline, cancelled)
    payload = dict(slot=cfg["slot"], recipeSha=cfg["recipeSha"], ticket=req["tag"], deadline=deadline)
    if cfg["kind"] == "local":
        argv = [sys.executable, "-I", "-B", str(Path(__file__).resolve().with_name("job6.py")), cfg["recipe"]]
    else:
        argv = [
            "/usr/bin/ssh",
            "-F",
            "/dev/null",
            *("-o" + k + "=" + v for k, v in ssh_config(cfg).items()),
            "-T",
            "-oBatchMode=yes",
            "-oIdentitiesOnly=yes",
            "-oIdentityAgent=none",
            "-oGlobalKnownHostsFile=/dev/null",
            "-oStrictHostKeyChecking=yes",
            "-oForwardAgent=no",
            "-oForwardX11=no",
            "-oClearAllForwardings=yes",
            "-oPermitLocalCommand=no",
            "-oControlMaster=no",
            "-oControlPath=none",
            "-oUpdateHostKeys=no",
            "-oConnectTimeout=8",
            "--",
            cfg["alias"],
            "osas-job6",
        ]
    with (state / ("claim-" + cfg["slot"])).open("x") as stream:
        json.dump(payload, stream)
        stream.flush()
        os.fsync(stream.fileno())
    sync_directory(state)
    raw = invoke(
        argv,
        state,
        {"PATH": "/usr/bin:/bin", "LANG": "C.UTF-8"},
        json.dumps(payload).encode(),
        time.monotonic() + (deadline - time.time()),
        cancelled,
    )
    check(len(raw) <= 2048, "回执过长")
    result = json.loads(raw, object_pairs_hook=unique_fields)
    check(
        result == dict(**payload, verified=True, resultSha=result["resultSha"])
        and result["verified"] is True
        and re.fullmatch("[0-9a-f]{64}", result["resultSha"])
        and time.time() <= deadline,
        "回执不匹配",
    )
    return result


def confirm(path, state, s):
    cfg = load(path, state)
    check(cfg and public(cfg) == s["config"]["target"], "预设不匹配")
    if cfg.get("tree"):
        import workspace8

        workspace8.inspect_tree(cfg, state, s["draft"])
    receipt = s["result"]["receipt"]
    if cfg["kind"] == "patch":
        check(
            sha(read_file(patch_file(state, s), 2_097_152))
            == receipt["resultSha"]
            == sha(preview(s).encode())
            and baseline(cfg, state) == s["config"]["original"],
            "补丁或仓库基线变化",
        )
    elif cfg["kind"] == "repo":
        root = Path(cfg["root"])
        check(
            root.resolve(strict=True) == root
            and git(root, "rev-parse", "HEAD").strip() == cfg["head"].encode()
            and git(root, "symbolic-ref", "HEAD").strip() == ("refs/heads/" + cfg["branch"]).encode()
            and sha(read_file(root / cfg["file"], 96000, private=False)) == receipt["resultSha"],
            "内容变化",
        )
    elif cfg["kind"] == "local":
        root, _, _ = freeze(cfg["recipe"], cfg["slot"], cfg["recipeSha"])
        check(sha(read_file(root / cfg["slot"] / "result.json", 1048576)) == receipt["resultSha"], "产物变化")
