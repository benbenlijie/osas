"""Offline short-task acceptance with actual Git, test sandboxes and CLI-shaped usage."""
import json

import pytest

import catalog812
import checkup812
import delegate814
import engines5
import project5
import targets6
import workspace8
from test_intake86 import fresh  # noqa: F401
from test_supervision81 import drive, reply81

TEST = "const a=require('node:assert/strict');describe('sum',()=>it('returns 2',()=>a.strictEqual(require('../src/sum.cjs'),2)));"
CASES = {
    "unittest": ("src/value.py", "value = 1\n", "tests/test_value.py",
                 "import unittest\nfrom src.value import value\nclass T(unittest.TestCase):\n def test_value(self): self.assertEqual(value,2)\n"),
    "pytest": ("src/value.py", "value = 1\n", "tests/test_value.py",
               "from src.value import value\ndef test_value(): assert value == 2\n"),
    "quickjs": ("src/sum.cjs", "module.exports = 1;\n", "tests/sum.spec.cjs", TEST),
    "unsupported": ("src/sum.cjs", "module.exports = 1;\n", "tests/sum.test.cjs",
                    "const test=require('node:test');test('actual Node runtime',()=>{});"),
}


@pytest.mark.parametrize("kind,budget", [(k, "short") for k in CASES] + [("quickjs", "standard")])
def test_fixed_admission_and_delivery_set(fresh, monkeypatch, kind, budget):
    m, repo = fresh
    name, original, suite, body = CASES[kind]
    files = {name: original, suite: body}
    for path, text in files.items():
        f = repo / path
        f.parent.mkdir(exist_ok=True)
        f.write_text(text)
    if suite != "tests/test_value.py":
        (repo / "tests/test_value.py").unlink()
    targets6.git(repo, "add", "-A")
    targets6.git(repo, "-c", "user.name=T", "-c", "user.email=test@localhost", "commit", "-qm", "fixture")
    info = m.select_repo(str(repo))
    if kind == "unsupported":
        assert info["blocked"] and info["unsupported"] == [suite] and not m.projects
        return
    assert info["profiles"] == {suite: kind}
    assert workspace8.run_snapshot(files, [suite], profiles=[kind]) == "FAIL"
    monkeypatch.setattr(catalog812, "discover", lambda _: dict(models=["gpt-demo"]))
    d = delegate814.Desk(m)
    d.owner(dict(action="enable"))
    task = dict(request_id="short-demo", budget=budget, goal="return 2", criteria="return 2")
    result = d.execute("osas_prepare_task", task)
    assert (result["max_calls"], result["minutes"], result["request_minutes"]) == (
        (25, 30, 10) if budget == "short" else (80, 60, 15)
    )
    card = d.panel()["patch"]
    d.owner(dict(action="startPatch", id=card["id"], pin=card["pin"]))

    sizes = []
    phases = []

    class Model:
        def __call__(self, folder, engine, model, sid, prompt, timeout, cancel, **kw):
            import uuid

            c = json.loads(prompt.splitlines()[1])
            p = c["supervisionPhase"]
            phases.append(p)
            running = m.projects[m.active]
            config = {k: v for k, v in running["config"].items() if k != "patchPrompt"}
            baseline = project5.prompt(dict(running, config=config, calls=running["calls"] - 1),
                                       p, cancel.tag, available={suite: body})
            sizes.append((len(baseline.encode()), len(prompt.encode())))
            if budget == "standard" or p == "DISCOVER":
                assert prompt == baseline
            if p == "DISCOVER":
                obj = (dict(inspect=[name, suite]) if not c["seen"] else
                       dict(scope=dict(edits=[name], tests=[suite], reason="direct repair",
                                       quotes={name: original.strip(), suite: next(line for line in body.splitlines() if "assert" in line).strip()})))
            elif p == "WORK":
                assert c["editable"] == {name: original} and c["fixedTests"] == {suite: body}
                assert c["assignment"]["id"] and c["operation"]["paths"] == [name]
                obj = dict(candidate=[dict(path=name, old="1", new="2")], disclosure=dict(facts=[], unknowns=[]))
            elif p == "REVIEW":
                assert c["isolatedTests"]["status"] == "PASS" and c["verifiedDiff"] and c["toolReceipts"]
                changed = original.replace("1", "2").strip()
                obj = dict(checks=dict(AC01=dict(verdict="PASS", reason="observed", quote=changed)),
                           evidence={name: changed}, dispositions={})
            else:
                obj = reply81(c)
            uid = sid or str(uuid.uuid4())
            line = json.dumps(dict(tag=cancel.tag, **obj))
            events = [dict(type="thread.started", thread_id=uid), dict(type="turn.started"),
                      dict(type="item.completed", item=dict(type="agent_message", text=line)),
                      dict(type="turn.completed", usage=dict(input_tokens=10, cached_input_tokens=2, output_tokens=3))]
            return engines5.parse(engine, "\n".join(map(json.dumps, events)).encode(), sid, guard=cancel)

    s = drive(m, Model())
    assert s["status"] == "PATCH_READY", (s["notice"], s["events"][-4:])
    original_state = m.projects[m.active]
    assert original_state["config"].get("patchPrompt") == ("compact-v1" if budget == "short" else None)
    assert phases == ["GOAL", "DISCOVER", "DISCOVER", "GOAL", "SURVEY", "READY",
                      "PLAN", "ACK", "WORK", "REVIEW", "GOAL"]
    full, sent = map(sum, zip(*sizes))
    if budget == "short":
        assert sent < full * 0.92
    print(f"{kind}/{budget} prompt bytes: {full} -> {sent}")
    assert checkup812._receipts(original_state, m.folder(s))
    result = d.execute("osas_get_task", dict(request_id=task["request_id"]))
    usage = result["usage"]
    assert not original_state["decisions"] and result["calls"] == 11
    assert usage["cost_usd"] is None and usage["engines"]["codex"] == dict(
        receipts=11, token_reports=11, cost_reports=0, input_tokens=110, output_tokens=33, cached_input_tokens=22)
    assert (repo / name).read_text() == original and (repo / suite).read_text() == body
    patch = (m.root / result["artifact"]).read_bytes()
    targets6.git(repo, "apply", "--check", "-", input_bytes=patch)


@pytest.mark.parametrize("source,code", [
    ("未找到本机 CLI", "missing_cli"), ("模型目录查询超时，可刷新或手填", "catalog_timeout"),
    ("模型目录格式无效，可刷新或手填", "catalog_invalid"), ("raw private detail", "catalog_empty"),
])
def test_preflight_does_not_show_raw_diagnostics(fresh, monkeypatch, source, code):
    m, repo = fresh
    monkeypatch.setattr(catalog812, "discover", lambda _: dict(models=[], source=source))
    d = delegate814.Desk(m)
    d.owner(dict(action="enable"))
    m.select_repo(str(repo))
    out = d.execute("osas_prepare_task", dict(request_id="short-demo", goal="return 2", criteria="return 2"))
    assert out["diagnostic"] == code and not m.projects
    assert source not in str(out)


def test_usage_distinguishes_partial_absent_and_reported_zero():
    s = dict(calls=2, config=dict(main="claude", supervisor="opencode"),
             receipts=[dict(role="main", tag="one"), dict(role="supervisor", tag="two")],
             usageByTurn={"one": engines5.reported_usage("claude", dict(total_cost_usd=0.0,
                          usage=dict(input_tokens=4, output_tokens=6, secret="ignored"))),
                          "two": engines5.reported_usage("opencode", dict(tokens=dict(input=True, output=5), cost=0))})
    usage = project5.usage_summary(s)
    assert usage["cost_usd"] is None
    assert usage["engines"]["claude"]["reported_usd"] == 0
    assert usage["engines"]["opencode"]["token_reports"] == 0
    assert "secret" not in str(usage) and "reported_usd" not in usage["engines"]["opencode"]
    s["receipts"].pop()
    assert project5.usage_summary(s)["cost_usd"] is None
    s["calls"] = 1
    assert project5.usage_summary(s)["cost_usd"] == 0


@pytest.mark.parametrize("body", [
    "describe('x',()=>{})",
    "it('async',async()=>{})",
    "it('network',()=>require('node:net'))",
    "it('skip',()=>{ throw Error('fail'); })",
])
def test_cjs_failure_never_passes(body):
    assert workspace8.run_snapshot({"a.spec.cjs": body, "a.cjs": "module.exports=1;"},
                                   ["a.spec.cjs"], profiles=["quickjs"]) != "PASS"
