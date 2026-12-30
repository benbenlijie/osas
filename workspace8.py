"""Bind one OSAS worktree to one preset. Never import code from the checkout."""

from pathlib import Path
import re
import tempfile

from channel import check
from job6 import read_file, sha
from supervise4 import digest
import targets6
import wt8


def validate(cfg):
    check(re.fullmatch(r"osas8-[a-f0-9]{12}", cfg["tree"]), "工作树名称无效")
    module, test = r"[A-Za-z_][A-Za-z0-9_]*\.py", r"test_[A-Za-z0-9_]+\.py"
    if cfg.get("layout") == "auto86":
        from profile87 import MODULE, TEST, JS, JSTEST, DOC, is_test

        module, test = f"(?:{MODULE}|{JS}|{DOC})", f"(?:{TEST}|{JSTEST})"
        kinds = cfg["profiles"].split(",")
        names = cfg["suite"].split(",")
        check(
            len(kinds) == len(names)
            and all(
                k in ("unittest", "pytest", "quickjs") and (k == "quickjs") == n.endswith((".js", ".cjs"))
                for k, n in zip(kinds, names)
            ),
            "测试类型不符",
        )
    else:
        check(None not in cfg["files"].values(), "手工预设不支持新增")
    check(all(re.fullmatch(module, n) for n in cfg["files"]), "不是可编辑模块")
    tests = cfg["suite"].split(",")
    check(
        1 <= len(tests) <= 8 and len(set(tests)) == len(tests) and all(re.fullmatch(test, n) for n in tests),
        "测试入口异常",
    )
    if cfg.get("layout") == "auto86":
        for key in ("allowMove", "allowDelete", "allowDocs"):
            if key in cfg:
                check(type(cfg[key]) is bool, "结构授权字段无效")
        moves = cfg.get("moves", [])
        deletes = cfg.get("deletes", [])
        check(type(moves) is list and type(deletes) is list, "移动或删除字段无效")
        check(
            all(
                type(m) is dict
                and set(m) == {"from", "to"}
                and all(type(m[k]) is str for k in ("from", "to"))
                for m in moves
            )
            and all(type(d) is str for d in deletes),
            "移动或删除清单格式无效",
        )
        check(
            not any(n.endswith((".md", ".txt")) for n in cfg["files"]) or cfg.get("allowDocs") is True,
            "文档编辑或新建未授权",
        )
        check(not moves or cfg.get("allowMove") is True, "移动或重命名未授权")
        check(not deletes or cfg.get("allowDelete") is True, "删除文件未授权")
        check(
            not any(m["from"].endswith((".md", ".txt")) for m in moves) or cfg.get("allowDocs") is True,
            "文档移动未授权",
        )
        check(
            not any(is_test(m["from"]) or is_test(m["to"]) for m in moves)
            and not any(is_test(d) for d in deletes),
            "不允许移动或删除测试入口",
        )
        check(
            all(
                m["from"] in cfg["files"]
                and cfg["files"][m["from"]] is not None
                and m["to"] in cfg["files"]
                and cfg["files"][m["to"]] is None
                for m in moves
            ),
            "移动清单与文件清单不一致",
        )
        check(
            all(type(d) is str and d in cfg["files"] and cfg["files"][d] is not None for d in deletes),
            "删除清单与文件清单不一致",
        )
        check(
            len({m["from"] for m in moves}) == len(moves)
            and len({m["to"] for m in moves}) == len(moves)
            and len(set(deletes)) == len(deletes)
            and not set(deletes).intersection(m["from"] for m in moves),
            "移动或删除路径重复",
        )
    check(re.fullmatch("[0-9a-f]{64}", cfg["sourceSha"]), "源码指纹异常")


def sources(root):
    """Small flat, owner-controlled source repositories only; no implicit dependencies."""
    files = {}
    total = 0
    for p in sorted(root.iterdir()):
        if p.name == ".git":
            continue
        check(
            re.fullmatch(r"[a-zA-Z0-9_][a-zA-Z0-9_.-]*\.(py|js|json|md|html|css|txt|ts)", p.name)
            and not p.is_symlink()
            and p.is_file()
            and len(files) < 256,
            "需要独立扁平源码仓库",
        )
        content = read_file(p, 131072, private=False)
        total += len(content)
        check(
            total <= 4_194_304
            and b"\0" not in content
            and targets6.source_mode_ok(p.stat().st_mode),
            "源码范围异常",
        )
        files[p.name] = content.decode("utf-8")
    return files


def baseline(repo, head):
    files = sources(repo)
    entries = targets6.git(repo, "ls-tree", "-rz", head).rstrip(b"\0").split(b"\0")
    check(len(entries) == len(files), "仅支持全部入库的普通源文件")
    for entry in entries:
        meta, name = entry.split(b"\t", 1)
        check(meta.startswith(b"100644 blob ") and name.decode() in files, "提交范围不符")
    return files


def inspect_tree(cfg, state, expected=None):
    """Reject staged, untracked, ignored and out-of-scope edits, including between turns."""
    validate(cfg)
    repo = Path(cfg["root"])
    check(targets6.repo_identity(repo, state) == (cfg["branch"], cfg["head"]), "主仓库变化")
    tree = wt8.verify(repo, cfg["tree"], cfg["head"])
    check(
        tree.resolve(strict=True) == tree
        and not state.is_relative_to(tree)
        and not tree.is_relative_to(state)
        and not Path(__file__).resolve().is_relative_to(tree),
        "工作树与状态或程序重叠",
    )
    check(
        not targets6.git(tree, "diff", "--cached", "--no-ext-diff", "--name-only", cfg["head"], "--"),
        "暂存区变化",
    )
    if cfg.get("layout") == "auto86":
        from repository86 import read_sources

        original = read_sources(repo, cfg["head"])
        current = read_sources(tree)
    else:
        original = baseline(repo, cfg["head"])
        current = sources(tree)
    check(digest(original) == cfg["sourceSha"], "源码快照变化")
    new = {k for k, v in cfg["files"].items() if v is None}
    if new and not any(cfg.get(k) for k in ("allowMove", "allowDelete", "allowDocs")):
        import addition87

        addition87.validate(sorted(new), list(original), sorted(cfg["files"].keys() - new), 100, True)
    check(
        not (current.keys() - original.keys() - new)
        and not (original.keys() - current.keys() - set(cfg["files"]))
        and all(current[n] == original[n] for n in current if n not in cfg["files"]),
        "超出工作树授权",
    )
    check(all(n in original and n in current for n in cfg["suite"].split(",")), "测试入口缺失")
    if expected is not None:
        check({n: current.get(n) for n in cfg["files"]} == expected, "存在非本轮修改")
    return tree, current


def run_snapshot(files, tests, *, diagnose=False, profiles=None):
    from testbox8 import run_suite

    with tempfile.TemporaryDirectory() as tmp:
        root = Path(tmp).resolve()
        check(root.resolve() == root, "临时路径异常")
        for name, content in files.items():
            parts = name.split("/")
            check(
                1 <= len(parts) <= 10 and all(v not in ("", ".", "..", ".git") for v in parts), "非法快照路径"
            )
            (root / name).parent.mkdir(mode=0o700, parents=True, exist_ok=True)
            check((root / name).resolve() == root / name, "快照路径变化")
            with (root / name).open("xb") as f:
                f.write(content.encode())
        if profiles and set(profiles) != {"unittest"}:
            import runner87

            result = runner87.run(root, files, tests, profiles)
            return result if diagnose else result[0]
        if diagnose:
            return run_suite(root, tests, trace_files=files)
        return run_suite(root, tests)


def check_target(path, state, target, expected):
    cfg = targets6.load(path, state)
    check(cfg and targets6.public(cfg) == target, "预设变化")
    tree, files = inspect_tree(cfg, state, expected)
    return cfg, tree, files


def test_candidate(path, state, target, draft, *, diagnose=False):
    cfg, _, files = check_target(path, state, target, draft)
    status = run_fixed(cfg, files, diagnose=diagnose)
    check_target(path, state, target, draft)
    return status


def run_fixed(cfg, files, *, diagnose=False):
    tests = cfg["suite"].split(",")
    kw = {"diagnose": True} if diagnose else {}
    if cfg.get("profiles"):
        kw["profiles"] = cfg["profiles"].split(",")
    return run_snapshot(files, tests, **kw)


def preflight():
    """Probe the same isolated test profile before starting any paid turns."""
    from importlib.util import find_spec
    import macsandbox

    if not find_spec("mcp"):
        return False
    if macsandbox.available():
        test = """import unittest, os, tempfile, socket
class Check(unittest.TestCase):
    def test_layout(self):
        try:
            open(os.path.join(os.getcwd(), 'hack.txt'), 'w').write('x')
        except PermissionError:
            pass
        else:
            self.fail('snapshot is writable')
        try:
            with socket.socket() as sock:
                sock.settimeout(1)
                sock.connect(('1.1.1.1', 443))
        except OSError:
            pass
        else:
            self.fail('network reachable')
        with tempfile.TemporaryDirectory() as tmp:
            self.assertTrue(os.path.isdir(tmp))
"""
    else:
        test = """import unittest, os, tempfile, socket
class Check(unittest.TestCase):
    def test_layout(self):
        self.assertTrue(os.statvfs('/work').f_flag & os.ST_RDONLY)
        self.assertTrue({name for _,name in socket.if_nameindex()} <= {'lo'})
        self.assertFalse(set(os.listdir('/')) & {'home','proc'})
        with tempfile.TemporaryDirectory(dir='/tmp') as tmp:
            self.assertTrue(os.path.isdir(tmp))
"""
    return run_snapshot({"test_env.py": test}, ["test_env.py"]) == "PASS"


def tool_limit(files):
    return max(48, 3 * len(files) + 16)


def verify_chain(cfg, state, initial, records, *, final):
    """Check every mutation against actual file contents. No model-authored snapshot accepted."""
    check(1 <= len(records) <= tool_limit(cfg["files"]), "缺少工具证据或调用过多")
    hashes = {k: sha(v.encode()) if v is not None else None for k, v in initial.items()}
    seen = set()
    tests = None
    move_targets = {m["to"] for m in cfg.get("moves", [])}
    move_pairs = {(m["from"], m["to"]) for m in cfg.get("moves", [])}
    for index, row in enumerate(records):
        name = row.get("path")
        if row["tool"] == "read_source" and name in hashes:
            check(hashes[name] == row["sha"], "读取基线不符")
            seen.add(name)
        if row["tool"] == "create_source":
            check(
                any(x["tool"] == "read_source" for x in records[:index])
                and name in hashes
                and hashes[name] is None
                and cfg["files"][name] is None
                and name not in move_targets
                and row["before"] is None,
                "新建链不符",
            )
            hashes[name] = row["after"]
            tests = None
        if row["tool"] == "replace_source":
            check(name in seen and hashes[name] == row["before"], "修改链不符")
            hashes[name] = row["after"]
            tests = None
        if row["tool"] == "move_source":
            to = row.get("to")
            check(
                name in seen
                and hashes.get(name) == row["before"]
                and (name, to) in move_pairs
                and to in hashes
                and hashes[to] is None
                and cfg["files"].get(to) is None
                and row.get("after") == row["before"],
                "移动链不符",
            )
            hashes[to] = row["after"]
            hashes[name] = None
            seen.add(to)
            tests = None
        if row["tool"] == "delete_source":
            check(
                name in seen
                and hashes.get(name) == row["before"]
                and cfg["files"].get(name) is not None
                and name in cfg.get("deletes", [])
                and row.get("after") is None,
                "删除链不符",
            )
            hashes[name] = None
            tests = None
        if row["tool"] == "run_command":
            request_sha = row.get("requestSha")
            check(
                row.get("status") in ("finished", "failed", "timeout", "unavailable", "denied")
                and type(request_sha) is str
                and re.fullmatch(r"[0-9a-f]{64}", request_sha)
                and row.get("sha") == request_sha,
                "命令记录不符",
            )
        if row["tool"] == "run_tests":
            tests = row
    if final:
        check(
            any(row["tool"] in ("replace_source", "create_source", "move_source", "delete_source")
                for row in records) and tests,
            "必须修改并在最后一次编辑后测试",
        )
    _, files = inspect_tree(cfg, state)
    draft = {n: files.get(n) for n in cfg["files"]}
    check(
        hashes == {n: sha(body.encode()) if body is not None else None for n, body in draft.items()}
        and (not tests or tests["draftSha"] == digest(draft)),
        "工作树回读不符",
    )
    return draft
