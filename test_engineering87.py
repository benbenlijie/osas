"""Independent integration tests for scope, new-file evidence, runners and approval."""

import json
from pathlib import Path
from unittest.mock import patch

import pytest

import agent8
import layout86
import macsandbox
import patch7
import profile87
import runner87
import targets6
import workspace8
from job6 import sha
from test_intake86 import Driver, fresh, options  # noqa: F401
from test_supervision81 import drive


class Creation(Driver):
    def __call__(self, *args, **kwargs):
        sid, response = super().__call__(*args, **kwargs)
        obj = json.loads(response)
        ctx = self.calls[-1]
        if "scope" in obj:
            obj["scope"]["create"] = ["demo/new.py"]
        if "tools" in obj and obj["tools"][0]["tool"] == "replace_source":
            obj["tools"][0]["new"] = "2\nfrom demo.new import inc"
            obj["tools"].insert(
                0, dict(tool="create_source", path="demo/new.py", content="def inc(x): return x+1\n")
            )
        if ctx["supervisionPhase"] == "REVIEW":
            obj["evidence"]["demo/new.py"] = "def inc(x)"
            assert "--- /dev/null" in ctx["verifiedDiff"]
        return sid, json.dumps(obj)


def configured(fixture, allow=True):
    m, repo = fixture
    form = options(m, repo)
    form["repository"]["limit"] = 2
    m.start(form | dict(allowCreate=allow, allowMerge=True), None)
    return m, repo, Creation()


def test_grant_merge_and_readback(fresh):  # noqa: F811
    m, repo, d = configured(fresh)
    s = drive(m, d)
    assert s["status"] == "OWNER" and s["ticket"]["kind"] == "execute", s["notice"]
    assert s["config"]["original"]["demo/new.py"] is None and not (repo / "demo/new.py").exists()
    assert [r["tool"] for r in s["workLog"][0]] == [
        "read_source",
        "create_source",
        "replace_source",
        "run_tests",
    ]
    assert s["workLog"][0][1]["before"] is None and s["workLog"][0][1]["after"] == sha(
        s["draft"]["demo/new.py"].encode()
    )
    assert s["config"]["target"]["profiles"] == "unittest"
    t = s["ticket"]
    s = m.control(m.active, "execute", t["id"], t["proposal"])["project"]
    assert (m.folder(s) / "review.patch").read_text() == s["preview"] and not (repo / "demo/new.py").exists()
    t = s["ticket"]
    s = m.control(m.active, "merge", t["id"], t["mergeApproval"])["project"]
    assert s["status"] == "DONE" and (repo / "demo/new.py").read_text() == s["draft"]["demo/new.py"]
    assert not targets6.git(repo, "status", "--porcelain")


@pytest.mark.parametrize(
    "case", ["not-authorized", "external", "unexpected", "stale", "duplicate", "missing-log", "unknown"]
)
def test_creation_refused(fresh, case):  # noqa: F811
    m, repo, d = configured(fresh, case != "not-authorized")
    s = drive(m, d, steps=9)
    if case == "not-authorized":
        assert s["status"] == "RECONCILE" and not s.get("treeLocation")
        return
    tree = Path(s["treeLocation"])
    p = tree / "demo/new.py"
    if case in ("external", "unexpected"):
        path = p if case == "external" else tree / "demo/extra.py"
        path.write_text("manual\n")
        path.chmod(0o600)
        assert drive(m, d)["status"] == "RECONCILE" and path.read_text() == "manual\n"
        return
    if case == "unknown":
        with pytest.raises(ValueError):
            agent8.decode(
                json.dumps(
                    dict(tag="x", tools=[dict(tool="create_source", path="new.py", content="x", extra="cmd")])
                ),
                "x",
            )
        return
    s = drive(m, d)
    assert s["ticket"]["kind"] == "execute"
    cfg = targets6.load(m.target_for(s), m.root)
    log = s["workLog"][0]
    if case == "duplicate":
        log.insert(2, log[1])
    elif case == "missing-log":
        log.pop(1)
    else:
        log[1]["after"] = "0" * 64
    with pytest.raises(ValueError):
        workspace8.verify_chain(cfg, m.root, s["config"]["original"], log, final=True)
    assert not (repo / "demo/new.py").exists()


def test_created_diff_and_empty_contract():
    with pytest.raises(ValueError):
        patch7.validate_manifest({"a.py": None, "b.py": None})
    with pytest.raises(ValueError):
        patch7.build_patch({"x.py": None}, {"x.py": None}, {"x.py": None}, worktree=True)
    diff = patch7.build_patch({"x.py": None}, {"x.py": None}, {"x.py": "a=1"}, worktree=True)
    assert diff["patch"].startswith("--- /dev/null\n+++ b/x.py\n") and diff["changes"][0]["beforeSha"] is None


def test_advanced_layout():
    layout86.validate(
        ["packages/app-ui/src/modules/lib/utils/common/example.tsx", "ci/steps.yaml"], project=True
    )
    for name in (
        "a/" * 10 + "value.py",
        "src/../value.py",
        "web-ui/.env",
        "lib/credentials.toml",
        "app/node_modules/v.js",
    ):
        with pytest.raises(ValueError):
            layout86.validate([name], project=True)


def test_profiles_are_frozen():
    files = {
        "src/a.py": "x = 1",
        "tests/test_a.py": "def test_example(): pass",
        "web-ui/a.js": "module.exports=1;",
        "web-ui/a.test.js": "test('a',()=>assert(1))",
        "node.test.js": "const test=require('node:test');test('n',()=>{})",
    }
    editable, profiles, unavailable = profile87.candidates(files, dict(invalid=[], tests=[]))
    assert unavailable == ["node.test.js"] and profiles == {
        "tests/test_a.py": "pytest",
        "web-ui/a.test.js": "quickjs",
    }
    repo = dict(
        files=list(files),
        limit=4,
        allowCreate=True,
        editable=editable,
        profiles=profiles,
        tests=list(profiles),
    )
    plan = dict(
        edits=["src/a.py", "web-ui/a.js"],
        tests=list(profiles),
        quotes={k: v for k, v in files.items() if k in editable},
        reason="both",
    )
    assert profile87.validate(plan, repo, files) == ([], ["pytest", "quickjs"])
    for change in (
        dict(command="cmd"),
        dict(create=["test_e.py"]),
        dict(create=["src/a.py"]),
        dict(create=["src/b.js"] * 2),
        dict(tests=["node.test.js"]),
    ):
        with pytest.raises(ValueError):
            profile87.validate(plan | change, repo, files)
    plan["tests"].pop()
    plan["quotes"].pop("web-ui/a.test.js")
    with pytest.raises(ValueError):
        profile87.validate(plan, repo, files)


def require(profile):
    if not runner87.probe(profile):
        pytest.skip("Missing optional trusted test profile: " + profile)


def test_pytest_profile(monkeypatch):
    require("pytest")
    monkeypatch.setenv("OSAS_TEST_CANARY", "private")
    if macsandbox.available():
        sandbox_checks = """with pytest.raises(PermissionError):
        open('hack.txt', 'w').write('x')"""
    else:
        sandbox_checks = """assert not os.path.exists('/home')
    assert os.statvfs('/work').f_flag & os.ST_RDONLY
    assert {i[1] for i in socket.if_nameindex()} <= {'lo'}"""
    f = {
        "src/pkg/app.py": "value=3\n",
        "tests/test_example.py": f"""import os,pytest,socket
from pkg.app import value
@pytest.mark.parametrize('x',[3,3])
def test_ok(x,tmp_path):
    assert not os.environ.get('OSAS_TEST_CANARY')
    {sandbox_checks}
    assert x==value
""",
    }
    tests = ["tests/test_example.py"]

    def run():
        return workspace8.run_snapshot(f, tests, profiles=["pytest"], diagnose=True)

    assert run() == ("PASS", [])
    f["src/pkg/app.py"] = "value=10\n"
    status, rows = run()
    assert status == "FAIL" and rows[0]["path"] == tests[0]
    for text in (
        "def test_x():\n import pytest;pytest.skip()",
        "def helper():pass",
        "import sys;sys.exit(0)",
    ):
        f[tests[0]] = text
        assert run()[0] != "PASS"


def test_js_and_mixed():
    require("pytest")
    require("quickjs")
    files = {
        "web-ui/value.js": "module.exports=7;",
        "web-ui/tests/v.spec.js": "test('v',()=>assert.strictEqual(require('../value'),7));",
        "test_foo.py": "def test_m(): assert True\n",
    }
    names = ["test_foo.py", "web-ui/tests/v.spec.js"]

    def run(**change):
        return workspace8.run_snapshot(files | change, names, profiles=["pytest", "quickjs"])

    assert run() == "PASS"
    for src in [
        "test('x',()=>assert(false))",
        "// empty",
        "test('x',async()=>{})",
        "require('fs')",
        "test('x',()=>assert(process.env))",
    ]:
        assert run(**{names[1]: src}) != "PASS"
    assert run(**{names[0]: "def test_foo(): assert False"}) == "FAIL"
    assert run(**{"web-ui/value.js": "module.exports=8;"}) == "FAIL"


def test_missing_dependency_never_runs_unsandboxed():
    with (
        patch.object(runner87.importlib.util, "find_spec", return_value=None),
        patch.object(runner87.subprocess, "run") as run,
    ):
        assert not runner87.probe("pytest") and not runner87.probe("quickjs")
        run.assert_not_called()


def test_unavailable_profiles_before_metered_calls(fresh):  # noqa: F811
    m, repo = fresh
    f = repo / "tests/test_value.py"
    f.write_text("def test_initial():assert 1\n")
    targets6.git(
        repo,
        "-c",
        "user.name=Fixture",
        "-c",
        "user.email=test@localhost",
        "commit",
        "-qam",
        "pytest-only repo",
    )
    with patch("runner87.probe", return_value=False):
        info = m.select_repo(str(repo))
        assert info["blocked"] and info["disabled"] == {"tests/test_value.py": "pytest"}
        assert not info["tests"] and not m.selected_repo and not m.active


def test_interrupted_prompt_shape(fresh):  # noqa: F811
    import project5

    m, repo, d = configured(fresh)
    s = drive(m, d, steps=5)
    assert s["phase"] == "SURVEY" and not s["pending"]
    raw = project5.prompt(s, "SURVEY", "offline")
    ctx = json.loads(raw.splitlines()[1])
    assert ctx["operation"]["newPaths"] == ["demo/new.py"]
    assert "demo/new.py" not in ctx["sources"] and "create_source" in raw


def test_create_only_existing_test_can_be_read_only():
    repo = {
        "files": ["src/old.py", "test_sum.py"],
        "editable": ["src/old.py"],
        "tests": ["test_sum.py"],
        "limit": 1,
        "allowCreate": True,
        "profiles": {"test_sum.py": "pytest"},
    }
    plan = dict(
        edits=[],
        create=["src/summary.py"],
        tests=["test_sum.py"],
        quotes={"test_sum.py": "assert"},
        reason="summary",
    )
    assert profile87.validate(plan, repo, {"test_sum.py": "assert"}) == (["src/summary.py"], ["pytest"])
    with pytest.raises(ValueError):
        profile87.validate(plan | dict(create=[]), repo, {"test_sum.py": "assert"})
    with pytest.raises(ValueError):
        profile87.validate(
            plan | dict(quotes={"src/summary.py": "NEW", "test_sum.py": "assert"}),
            repo,
            {"test_sum.py": "assert"},
        )
