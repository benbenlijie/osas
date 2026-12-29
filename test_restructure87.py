"""Opt-in docs/move/delete worktree flow and fail-closed structural checks."""

import json
import os
import uuid

import pytest

import agent8
import engines5
import prepare8
import project5
import profile87
import targets6
import workspace8
from test_project5 import ALL, FORM
from test_recovery84 import local_tools
from test_supervision81 import drive, reply81


SRC = {
    "calc.py": "def add(a, b):\n    return a + b\n",
    "test_calc.py": (
        "import unittest\n"
        "from calc import add\n"
        "class TestCalc(unittest.TestCase):\n"
        "    def test_add(self):\n"
        "        self.assertEqual(add(1, 2), 3)\n"
    ),
    "legacy.py": "LEGACY = 1\n",
    "obsolete.py": "OLD = 1\n",
    "README.md": "# Calc\n\nOld docs\n",
    "notes.txt": "old notes\n",
}


@pytest.fixture
def restructure_repo(tmp_path, monkeypatch):
    monkeypatch.setattr(engines5, "installed", lambda: ALL)
    monkeypatch.setattr(engines5, "turn", lambda *a, **kw: pytest.fail("no real models"))
    monkeypatch.setattr(agent8, "run_tools", local_tools)
    old_umask = os.umask(0o077)
    try:
        root = tmp_path / "state"
        root.mkdir(mode=0o700)
        repo = tmp_path / "repo"
        repo.mkdir(mode=0o700)
        for name, body in SRC.items():
            p = repo / name
            p.parent.mkdir(parents=True, exist_ok=True)
            p.write_text(body)
            p.chmod(0o600)
        git = targets6.git
        git(repo, "init", "-q", "--template=", "-b", "codex/fixture")
        git(repo, "add", "--", ".")
        git(repo, "-c", "user.name=T", "-c", "user.email=test@localhost", "commit", "-qm", "initial")
    finally:
        os.umask(old_umask)
    m = project5.Manager(root)
    try:
        yield m, repo
    finally:
        m.close()


class RouteDriver:
    def __init__(self):
        self.sessions = {}
        self.calls = []

    def __call__(self, folder, engine, model, sid, text, timeout, cancel, **kw):
        c = json.loads(text.splitlines()[1])
        phase = c["supervisionPhase"]
        self.calls.append(c)
        role = "main" if phase in ("READY", "ACK", "WORK") else "supervisor"
        assert self.sessions.get(role) == sid
        tag = text.rsplit('"tag":"', 1)[1].split('"')[0]
        if phase == "DISCOVER":
            if not c["seen"]:
                obj = {"inspect": sorted(SRC)}
            else:
                obj = {
                    "scope": {
                        "edits": ["calc.py", "README.md", "notes.txt", "legacy.py", "obsolete.py"],
                        "tests": ["test_calc.py"],
                        "quotes": {
                            "calc.py": "def add",
                            "test_calc.py": "import unittest",
                            "README.md": "# Calc",
                            "notes.txt": "old notes",
                            "legacy.py": "LEGACY",
                            "obsolete.py": "OLD",
                        },
                        "reason": "按文档、源码和废弃文件整理组织结构",
                        "moves": [
                            {"from": "notes.txt", "to": "docs/notes.txt"},
                            {"from": "legacy.py", "to": "src/legacy.py"},
                        ],
                        "deletes": ["obsolete.py"],
                    }
                }
                if "maxItems" in c:
                    obj["criteria"] = ["移动文档和代码并删除废弃文件后测试通过"]
        elif phase == "WORK":
            rows = c.get("toolResults", [])
            if not rows:
                obj = {"tools": [dict(tool="read_source", path=name) for name in sorted(SRC)]}
            elif rows and rows[0]["tool"] == "read_source":
                reads = {row["path"]: row["result"]["sha"] for row in rows}
                obj = {
                    "tools": [
                        dict(tool="replace_source", path="calc.py", before=reads["calc.py"],
                             old="return a + b", new="return a+b"),
                        dict(tool="replace_source", path="README.md", before=reads["README.md"],
                             old="Old docs", new="Updated docs"),
                        dict(tool="move_source", path="notes.txt", before=reads["notes.txt"],
                             to="docs/notes.txt"),
                        dict(tool="move_source", path="legacy.py", before=reads["legacy.py"],
                             to="src/legacy.py"),
                        dict(tool="delete_source", path="obsolete.py", before=reads["obsolete.py"]),
                        dict(tool="run_tests"),
                    ]
                }
            else:
                obj = {"worked": True}
        elif phase == "REVIEW":
            obj = {
                "checks": {"AC01": dict(verdict="PASS", reason="文件结构和测试均通过",
                                         quote="Updated docs")},
                "evidence": {
                    "calc.py": "return a+b",
                    "README.md": "Updated docs",
                    "notes.txt": "old notes",
                    "legacy.py": "LEGACY",
                    "obsolete.py": "OLD",
                    "docs/notes.txt": "old notes",
                    "src/legacy.py": "LEGACY",
                },
            }
        else:
            obj = reply81(c)
        if obj.get("worked") is True:
            obj["disclosure"] = dict(facts=[], unknowns=[])
        if phase == "REVIEW":
            obj["dispositions"] = {}
        return self.sessions.setdefault(role, str(uuid.uuid4())), json.dumps(dict(tag=tag, **obj))


def test_restructure_export_and_merge(restructure_repo):  # noqa: F811
    m, repo = restructure_repo
    info = m.select_repo(str(repo))
    form = FORM | dict(
        name="",
        criteria="",
        strict=True,
        main="codex",
        mainModel="demo",
        supervisorModel="demo",
        goal="整理项目文件组织",
        treeWrite=True,
        share=True,
        continuous=False,
        autoRecover=False,
        allowMerge=True,
        allowDocs=True,
        allowMove=True,
        allowDelete=True,
        maxCalls=26,
        repository=dict(token=info["token"], limit=10),
    )
    m.start(form, None)
    s = drive(m, RouteDriver())
    assert s["status"] == "OWNER" and s["ticket"]["kind"] == "execute", (s["phase"], s["notice"])
    assert s["config"]["target"]["moves"]
    assert s["config"]["target"]["deletes"] == ["obsolete.py"]
    assert "docs/notes.txt" in s["draft"] and s["draft"]["notes.txt"] is None
    assert "src/legacy.py" in s["draft"] and s["draft"]["legacy.py"] is None
    assert s["draft"]["obsolete.py"] is None
    assert [r["tool"] for r in s["workLog"][0]][-6:] == [
        "replace_source", "replace_source", "move_source", "move_source", "delete_source", "run_tests"
    ]
    t = s["ticket"]
    s = m.control(m.active, "execute", t["id"], t["proposal"])["project"]
    assert s["result"]["receipt"]["exported"] and not s["result"]["receipt"]["applied"]
    t = s["ticket"]
    s = m.control(m.active, "merge", t["id"], t["mergeApproval"])["project"]
    assert s["status"] == "DONE", (s["status"], s["notice"])
    assert (repo / "docs/notes.txt").read_text() == "old notes\n"
    assert (repo / "src/legacy.py").read_text() == "LEGACY = 1\n"
    assert not (repo / "notes.txt").exists() and not (repo / "legacy.py").exists()
    assert not (repo / "obsolete.py").exists()
    assert (repo / "README.md").read_text() == "# Calc\n\nUpdated docs\n"
    assert not targets6.git(repo, "status", "--porcelain")


def test_structure_permissions_fail_closed(restructure_repo):  # noqa: F811
    _, repo = restructure_repo
    # Direct file helper checks: failed moves/deletes never mutate the source tree.
    import restructure87
    tree = repo
    before = SRC["notes.txt"].encode()
    with pytest.raises(ValueError):
        restructure87.move_once(tree, {"notes.txt": "old notes\n", "docs/notes.txt": None},
                                "notes.txt", "0" * 64, "docs/notes.txt")
    assert (tree / "notes.txt").read_bytes() == before
    with pytest.raises(ValueError):
        restructure87.delete_once(tree, {"notes.txt": "old notes\n"}, "notes.txt", "0" * 64)
    assert (tree / "notes.txt").read_bytes() == before

    # Test files cannot be moved or deleted by a restructure plan.
    repo_scope = {
        "files": list(SRC),
        "editable": ["calc.py", "test_calc.py", "legacy.py", "obsolete.py", "README.md", "notes.txt"],
        "docs": ["README.md", "notes.txt"],
        "tests": ["test_calc.py"],
        "profiles": {"test_calc.py": "unittest"},
        "limit": 10,
        "allowCreate": False,
        "allowDocs": True,
        "allowMove": True,
        "allowDelete": True,
    }
    base_scope = {
        "edits": ["notes.txt", "test_calc.py"],
        "tests": ["test_calc.py"],
        "quotes": {"notes.txt": "old notes", "test_calc.py": "import unittest"},
        "reason": "无",
    }
    with pytest.raises(ValueError):
        profile87.validate(
            base_scope | dict(moves=[{"from": "notes.txt", "to": "docs/notes.txt"}]),
            repo_scope | dict(allowMove=False),
            SRC,
        )
    with pytest.raises(ValueError):
        profile87.validate(base_scope | dict(moves=[{"from": "test_calc.py", "to": "tests/test_calc.py"}]),
                           repo_scope, SRC)
    with pytest.raises(ValueError):
        profile87.validate(base_scope | dict(deletes=["test_calc.py"]), repo_scope, SRC)
    with pytest.raises(ValueError):
        profile87.validate(
            base_scope | dict(moves=[{"from": "notes.txt", "to": "docs/notes.txt"}]),
            repo_scope | dict(allowDocs=False),
            SRC,
        )
    with pytest.raises(ValueError):
        profile87.validate(
            base_scope | dict(edits=[], create=["docs/guide.md"]),
            repo_scope | dict(allowMove=False),
            SRC,
        )
    doc_scope = {
        "edits": [],
        "tests": ["test_calc.py"],
        "quotes": {"test_calc.py": "import unittest"},
        "reason": "补充说明文档",
        "create": ["guide.md"],
    }
    assert profile87.validate(doc_scope, repo_scope, SRC) == (["guide.md"], ["unittest"])
    assert not restructure87.is_doc("calc.py") and restructure87.is_doc("README.md")


def test_prepare_requires_explicit_structure_permissions(tmp_path, restructure_repo):  # noqa: F811
    _, repo = restructure_repo
    base = dict(edits=["notes.txt"], tests=["test_calc.py"])
    cases = [
        dict(moves=[{"from": "notes.txt", "to": "docs/notes.txt"}]),
        dict(deletes=["obsolete.py"], edits=["obsolete.py"]),
        dict(edits=["README.md"]),
        dict(create=["new.py"]),
    ]
    for index, opts in enumerate(cases, 1):
        with pytest.raises(ValueError):
            prepare8.prepare(
                repo,
                tmp_path / f"prepared-{index}",
                opts.get("edits", base["edits"]),
                base["tests"],
                moves=opts.get("moves", []),
                deletes=opts.get("deletes", []),
                create=opts.get("create", []),
                allowCreate=False,
                allowMove=False,
                allowDelete=False,
                allowDocs=False,
            )
        assert not (tmp_path / f"prepared-{index}").exists()


def test_workspace_config_rejects_unflagged_structure():
    sha = "0" * 64
    base = dict(
        layout="auto86",
        tree="osas8-aaaaaaaaaaaa",
        files={"calc.py": sha, "notes.txt": sha, "docs/notes.txt": None},
        suite="test_calc.py",
        profiles="unittest",
        sourceSha=sha,
        moves=[{"from": "notes.txt", "to": "docs/notes.txt"}],
        allowDocs=True,
        allowMove=True,
    )
    workspace8.validate(base)
    with pytest.raises(ValueError):
        workspace8.validate(base | dict(allowDocs=False))
    with pytest.raises(ValueError):
        workspace8.validate(base | dict(allowMove=False))
    with pytest.raises(ValueError):
        workspace8.validate(
            base
            | dict(
                files={"calc.py": sha, "docs/guide.md": None},
                moves=[],
                allowDocs=False,
            )
        )
