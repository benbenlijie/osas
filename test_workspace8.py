"""Local integration tests, no live provider, no creation under a user's HOME."""

import json
import shutil
import os
from unittest.mock import patch

import pytest

import agent8
import engines5
import prepare8
import targets6
import tools8
import workspace8
import wt8
from job6 import sha
from project5 import Manager
from test_project5 import ALL, FORM
from test_targets6 import Agent
from test_supervision81 import reply81


class SupervisorDriver(Agent):
    def __call__(self, folder, engine, model, sid, text, timeout, cancel):
        ctx = json.loads(text.splitlines()[1])
        phase = ctx["supervisionPhase"]
        if phase in ("SURVEY", "PLAN"):
            assert folder.name == "supervisor" and sid == self.ids["supervisor"]
            return sid, json.dumps(dict(tag=text.rsplit('"tag":"', 1)[1].split('"')[0], **reply81(ctx)))
        uid, payload = super().__call__(folder, engine, model, sid, text, timeout, cancel)
        if phase == "GOAL":
            payload = json.dumps(json.loads(payload) | dict(card=reply81(ctx)["card"]))
        return uid, payload


SRC = {
    "value.py": "value = 1\n",
    "test_value.py": "import unittest\nimport value\nclass Test(unittest.TestCase):\n    def test_value(self): self.assertEqual(value.value, 2)\n",
    "readme.md": "example\n",
}


@pytest.fixture(autouse=True)
def private_files():
    mask = os.umask(0o077)
    try:
        yield
    finally:
        os.umask(mask)


@pytest.fixture
def tree(tmp_path, monkeypatch):
    source = tmp_path / "source"
    work = tmp_path / "work"
    out = tmp_path / "preset"
    source.mkdir()
    git = targets6.git
    git(source, "init", "--template=", "-q", "-b", "codex/test")
    for k, v in SRC.items():
        p = source / k
        p.write_text(v)
        p.chmod(0o600)
    git(source, "add", "--", ".")
    git(source, "-c", "user.name=Local", "-c", "user.email=test@localhost", "commit", "-qm", "initial")

    # Stub only the Git linkage. The live acceptance tests the actual linked checkout.
    def create(repo, name):
        shutil.copytree(repo, work)
        return work, git(repo, "rev-parse", "HEAD").decode().strip()

    monkeypatch.setattr(wt8, "create", create)
    monkeypatch.setattr(wt8, "verify", lambda repo, name, head: work)
    _, preset = prepare8.prepare(source, out, ["value.py", "test_value.py"], ["test_value.py"])
    state = out / "state"
    state.mkdir(mode=0o700)
    monkeypatch.setattr(workspace8, "preflight", lambda: True)
    monkeypatch.setattr(engines5, "installed", lambda: ALL)
    m = Manager(state, out / "target.json")
    form = FORM | dict(
        target=preset["fingerprint"],
        share=True,
        treeWrite=True,
        main="codex",
        mainModel="example",
        supervisorModel="example",
        criteria="return 2",
    )
    yield source, work, m, form
    m.close()


def test_bound_permissions(tree):
    source, work, m, form = tree
    for wrong in [
        dict(treeWrite=False),
        dict(treeWrite=1),
        dict(share=False),
        dict(main="opencode"),
        dict(supervisor="claude"),
        dict(isolatedTests=True),
    ]:
        with pytest.raises(ValueError):
            m.start(form | wrong, None)
    assert m.active is None
    (work / "readme.md").write_text("modified")
    with pytest.raises(ValueError):
        m.start(form, None)
    assert not targets6.git(source, "status", "--porcelain")


def test_controller_tools_and_retest(tree, monkeypatch):
    source, work, m, form = tree
    driver = SupervisorDriver()
    verified = []

    def run(files, tests):
        verified.append((files["value.py"], tests))
        return "PASS"

    monkeypatch.setattr(workspace8, "run_snapshot", run)

    async def dispatch(cwd, job, target, tag, batch):
        assert cwd == work
        tools = tools8.Workspace(job, target, tag)
        replies = [dict(tool=call["tool"], result=json.loads(tools.call(**call))) for call in batch]
        return list(map(json.loads, tools.log.read_text().splitlines())), replies

    monkeypatch.setattr(agent8, "run_tools", dispatch)

    def turn(folder, engine, model, sid, text, timeout, cancel, **kwargs):
        ctx = json.loads(text.splitlines()[1])
        tag = text.rsplit('"tag":"', 1)[1].split('"')[0]
        role = "main" if folder == work else "supervisor"
        assert kwargs["tree_mode"]
        if ctx["phase"] == "WORK":
            assert role == "main" and "original" not in ctx
            if "toolResults" not in ctx:
                return sid, json.dumps(dict(tag=tag, tools=[dict(tool="read_source", path="value.py")]))
            result = ctx["toolResults"][-1]
            if result["tool"] == "read_source":
                before = result["result"]["sha"]
                assert before == sha(SRC["value.py"].encode())
                return sid, json.dumps(
                    dict(
                        tag=tag,
                        tools=[
                            dict(tool="replace_source", path="value.py", before=before, old="1", new="2"),
                            dict(tool="run_tests"),
                        ],
                    )
                )
            assert result["result"]["status"] == "PASS" and (work / "value.py").read_text() == "value = 2\n"
            return sid, json.dumps(dict(tag=tag, worked=True, disclosure=dict(facts=[], unknowns=[])))
        if ctx["phase"] == "REVIEW":
            assert "+value = 2" in ctx["verifiedDiff"] and ctx["isolatedTests"]["status"] == "PASS"
            return sid, json.dumps(
                dict(
                    tag=tag,
                    checks={"AC01": dict(verdict="PASS", reason="read back", quote="value = 2")},
                    evidence={"value.py": "value = 2"},
                    dispositions={},
                )
            )
        return driver(folder.parent / role, engine, model, sid, text, timeout, cancel)

    monkeypatch.setattr(engines5, "turn", turn)
    m.start(form, None)
    for _ in range(11):
        assert m.step()
    s = m.view()["project"]
    assert s["ticket"]["kind"] == "execute" and s["calls"] == 10
    assert len(verified) == 2 and verified[0] == verified[1] == ("value = 2\n", ["test_value.py"])
    assert not targets6.git(source, "status", "--porcelain")
    (work / "value.py").write_text("value = 3\n")
    s = m.control(s["id"], "execute", s["ticket"]["id"], s["ticket"]["proposal"])["project"]
    assert s["status"] == "RECONCILE" and not (m.folder(s) / "review.patch").exists()


def test_stale_checkout_blocks_dispatch(tree, monkeypatch):
    source, work, m, form = tree
    m.start(form, None)
    (work / "extra.py").write_text("oops")
    with patch("engines5.turn") as turn:
        assert m.step() and m.view()["project"]["status"] == "RECONCILE"
        turn.assert_not_called()


def test_sandbox_temp():
    import macsandbox

    if not (shutil.which("bwrap") or macsandbox.available()):
        pytest.skip("sandbox runtime not installed")
    if not workspace8.preflight():
        pytest.skip("worktree test profile unavailable")
    assert workspace8.run_snapshot(SRC, ["test_value.py"]) == "FAIL"
    assert workspace8.run_snapshot(SRC | {"value.py": "value = 2\n"}, ["test_value.py"]) == "PASS"


@pytest.mark.parametrize(
    "obj",
    [
        dict(tag="other", worked=True),
        dict(tag="r", draft={"value.py": "ignored"}),
        dict(tag="r", tools=[dict(tool="run_tests", command="echo")]),
        dict(tag="r", tools=[dict(tool="replace_source", path="value.py", new="no")]),
        dict(tag="r", tools=[dict(tool="other")]),
        dict(tag="r", tools=[]),
        dict(tag="r", tools=[dict(tool="list_sources")] * 9),
    ],
)
def test_reject_foreign_tools(obj):
    with pytest.raises(ValueError):
        agent8.decode(json.dumps(obj), "r")


def test_cannot_claim_a_text_only_delivery(tree, monkeypatch):
    source, work, m, form = tree
    orig = SupervisorDriver()

    def turn(folder, engine, model, sid, text, timeout, cancel, **kwargs):
        ctx = json.loads(text.splitlines()[1])
        tag = text.rsplit('"tag":"', 1)[1].split('"')[0]
        if ctx["phase"] == "WORK":
            return sid, json.dumps(dict(tag=tag, worked=True, disclosure=dict(facts=[], unknowns=[])))
        return orig(
            folder.parent / ("main" if folder == work else "supervisor"),
            engine,
            model,
            sid,
            text,
            timeout,
            cancel,
        )

    monkeypatch.setattr(engines5, "turn", turn)
    m.start(form, None)
    for _ in range(6):
        assert m.step()
    s = m.view()["project"]
    assert s["status"] == "RECONCILE" and not s["ticket"] and not s["draft"]
    assert not targets6.git(source, "status", "--porcelain")


def test_extended_review_limits_do_not_change_patch7():
    import patch7

    for count in (1, 6, 16, 17, 100):
        old = {f"m{i}.py": "# old\n" for i in range(count)}
        files = {n: sha(v.encode()) for n, v in old.items()}
        new = old | {"m0.py": "# revised\n" + "#" * 25000 + "\n"}
        with pytest.raises(ValueError):
            patch7.build_patch(files, old, new)
        assert patch7.build_patch(files, old, new, worktree=True)["changes"][0]["path"] == "m0.py"
        patch7.check_review(files, old, new, {"m0.py": "# revised"}, worktree=True)
    with pytest.raises(ValueError):
        patch7.validate_manifest({f"f{i}.py": "0" * 64 for i in range(101)}, worktree=True)
