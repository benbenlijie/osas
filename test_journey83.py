"""New run/role identity and archive boundaries. Deterministic; no provider access."""

import json
import threading

import pytest
from playwright.sync_api import expect, sync_playwright

import engines5
import launch
import project5
from test_project5 import ALL, FORM
from test_supervision81 import Fake, drive
from test_continuity82 import create, request, selection
from test_workspace8 import tree  # noqa: F401


@pytest.fixture(autouse=True)
def offline(monkeypatch):
    monkeypatch.setattr(engines5, "installed", lambda: ALL)
    monkeypatch.setattr(engines5, "turn", lambda *a, **kw: pytest.fail("unexpected CLI"))


def timeline(m, pid, target=""):
    return m.memory({"id": pid, "global": False, "target": target, "action": "timeline"})


def form(m, pid, parent="", target="", **patch):
    opt = dict(stamp=timeline(m, pid, target)["stamp"], share=True, parent=parent)
    return (
        FORM
        | dict(
            journey=opt,
            goal="制作交接清单",
            criteria="列出时间",
            source="",
            limits="",
            strict=True,
            target=target,
            main="codex",
            historyPack=json.dumps({"issues": {"AC01": "shift"}}),
            authority="confirm",
            memory=selection(request(m, pid, target=target)),
        )
        | patch
    )


def reply(c, o):
    if "survey" in o:
        refs = c["briefRequired"]
        o["brief"] = {
            k: dict(text=v, refs=refs)
            for k, v in zip(
                ("known", "resolved", "missing", "shortest"),
                ("本次交接", "不重复研究", "待生成清单", "先查时间"),
            )
        }
        o["brief"]["first"] = c["briefFirst"]
        o["memoryUse"] = {k: dict(use="apply", why="按项目约定执行") for k in c["recalled"]}


def test_fresh_state_continuation_and_non_transfer(tmp_path):
    def new(n):
        folder = tmp_path / n
        folder.mkdir(mode=0o700)
        return project5.Manager(folder, memory_dir=tmp_path / "private")

    m = new("before")
    pid = create(m)
    alt = create(m)
    m.start(form(m, alt, goal="另一个项目 786"), None)
    m.control(m.active, "stop")
    old = m.start(form(m, pid, authority="auto", maxCalls=30), m.active)["project"]
    s = drive(m, Fake(reply))
    assert s["ticket"]["kind"] == "final" and s["review"]
    m.control(old["id"], "stop")
    m = new("after")
    (row,) = timeline(m, pid)["runs"]
    assert row["status"] == "STOPPED" and not row["missing"] and row["resumable"]
    assert not {
        "limits",
        "source",
        "authority",
        "desktop",
        "maxCalls",
        "draft",
        "decisions",
        "sessions",
        "ticket",
        "review",
    }.intersection(row)
    sel = form(m, pid, old["id"])
    for change in (
        dict(goal="替换"),
        dict(criteria="换标准"),
        dict(historyPack=""),
        dict(journey=dict(sel["journey"], share=1)),
        dict(journey=dict(sel["journey"], stamp="old")),
        dict(journey=dict(sel["journey"], parent="unknown")),
    ):
        with pytest.raises(ValueError):
            m.start(sel | change, None)
    assert m.active is None
    n = m.start(sel, None)["project"]
    assert n["config"]["authority"] == "confirm" and not n["review"] and n["calls"] == 0
    assert not n["decisions"] and n["id"] != old["id"] and not n["sessions"]
    assert "另一个项目" not in json.dumps(n, ensure_ascii=False)

    def inspect(c, o):
        reply(c, o)
        if "survey" in o:
            assert "H01" in c["briefRequired"] and "未交付" in c["sources"]["H01"]
        if "order" in o:
            assert "H01" not in c["allowedBasis"]

    resumed = drive(m, Fake(inspect))
    assert resumed["ticket"]["kind"] == "dispatch"
    assert set(s["sessions"].values()).isdisjoint(resumed["sessions"].values())
    links = timeline(m, pid)["links"][n["id"]]
    assert links["related"] == [dict(id=old["id"], issues=["shift"], paths=[])]
    m.control(n["id"], "stop")
    with pytest.raises(ValueError):
        m.start(form(m, pid, old["id"]), n["id"])


@pytest.mark.parametrize("bad", ["missing", "fake", "skip", "omit", "echo"])
def test_preflight_blocks_main(tmp_path, bad):
    m = project5.Manager(tmp_path)
    pid = create(m)
    m.start(form(m, pid), None)
    m.control(m.active, "stop")
    m.start(form(m, pid), m.active)

    def invalid(c, o):
        reply(c, o)
        if "brief" not in o:
            return
        b = o["brief"]
        if bad == "missing":
            del o["brief"]
        if bad == "fake":
            b["known"]["refs"] = ["forged"]
        if bad == "skip":
            b["first"] = "AC02"
        if bad == "omit":
            for k in ("known", "resolved", "missing", "shortest"):
                b[k]["refs"] = ["OWNER"]
        if bad == "echo":
            b["known"]["text"] = "已知"

    s = drive(m, Fake(invalid))
    assert s["status"] == "RECONCILE" and "main" not in s["sessions"]
    m.control(m.active, "stop")
    row = timeline(m, pid)["runs"][-1]
    assert row["status"] == "UNKNOWN" and not row["resumable"]


def test_feedback_evidence_is_local_until_explicit_confirmation(tmp_path):
    m = project5.Manager(tmp_path)
    pid = create(m)
    alt = create(m)
    for pick in (False, True, True):
        m.start(form(m, pid), m.active)
        gate = drive(m, Fake(reply))
        assert gate["ticket"]["kind"] == "dispatch"
        for body in ["请先给结论。请先给结论；每次先看证据", "请保存预算。始终使用模板"]:
            m.control(m.active, "feedback", gate["ticket"]["id"], body, learn=pick)
            gate = drive(m, Fake(reply))
            assert gate["ticket"]["kind"] == "dispatch"
        m.control(m.active, "stop")
        if len(timeline(m, pid)["runs"]) < 3:
            assert not timeline(m, pid)["patterns"]
    t = timeline(m, pid)
    assert len(t["patterns"]) == 2 and not timeline(m, alt)["patterns"]
    a, b = t["patterns"]
    assert a["jobs"] == [r["id"] for r in t["runs"][-2:]]
    assert "预算" not in (m.library.root / f"trail-{pid}.json").read_text()
    sel = form(m, pid)
    m.start(sel, m.active)
    assert "请先给结论" not in project5.prompt(m.view()["project"], "SURVEY", "test")
    m.control(m.active, "stop")
    req = {
        "id": pid,
        "target": "",
        "action": "habit",
        "global": False,
        "stamp": t["stamp"],
        "confirm": True,
        "rev": 0,
        "key": a["key"],
    }
    with pytest.raises(ValueError):
        m.memory(req)
    req["stamp"] = timeline(m, pid)["stamp"]
    with pytest.raises(ValueError):
        m.memory(dict(req, confirm=False))
    m.memory(req)
    saved = request(m, pid)["snapshot"]["pool"]
    assert saved["P:" + a["key"]]["text"] == a["text"]
    assert not request(m, alt)["snapshot"]["pool"]
    m.memory(dict(req, action="dismiss", key=b["key"], stamp=timeline(m, pid)["stamp"]))
    request(m, pid, op="forget", rev=1, key=a["key"])
    assert not timeline(m, pid)["patterns"]


def test_real_file_scope_and_history(tmp_path, tree):  # noqa: F811
    _, _, m, opts = tree
    fp = opts["target"]
    pid = create(m, fp)
    sel = form(m, pid, **opts)
    sel["strict"] = True
    s = m.start(sel, None)["project"]
    c = s["config"]
    assert c["journey"]["architecture"]["edges"] == [["test_value.py", "value.py"]]
    assert (
        c["journey"]["required"] == ["OWNER", "ARCH"]
        and "test_value.py -> value.py" in c["oversight"]["sources"]["ARCH"]
    )
    assert not c["journey"]["historical"] and not s["indexError"]
    assert not timeline(m, create(m))["runs"]


def test_opt_out_stale_and_corrupt_history(tmp_path):
    m = project5.Manager(tmp_path)
    pid = create(m)
    no = form(m, pid)
    del no["journey"]
    m.start(no, None)
    m.control(m.active, "stop")
    assert not timeline(m, pid)["runs"]
    f = form(m, pid)
    m.start(f, m.active)
    m.control(m.active, "stop")
    with pytest.raises(ValueError):
        m.start(f, m.active)
    p = m.library.root / f"trail-{pid}.json"
    assert p.stat().st_mode & 0o777 == 0o600
    p.write_text(p.read_text().replace("制作", "提供"))
    with pytest.raises(ValueError):
        timeline(m, pid)
    assert not request(m, pid)["snapshot"]["pool"]


def test_scope_seal_and_corrections(tmp_path):
    m = project5.Manager(tmp_path)
    pid = create(m)
    m.start(form(m, pid), None)
    gate = drive(m, Fake(reply))
    assert gate["brief"]["first"] == "AC01"
    cleared = m.control(m.active, "feedback", gate["ticket"]["id"], "每次说明理由")["project"]
    assert "brief" not in cleared and "route" not in cleared
    gate = drive(m, Fake(reply))
    m.control(m.active, "approve", gate["ticket"]["id"])
    m.projects[m.active]["brief"]["known"]["text"] = "改了结论"
    assert drive(m, Fake(reply))["status"] == "RECONCILE"


def test_browser_continue(tmp_path, monkeypatch):
    m = project5.Manager(tmp_path)
    pid = create(m)
    m.start(form(m, pid, authority="auto"), None)
    m.control(m.active, "stop")
    old = m.active
    monkeypatch.setattr(engines5, "turn", Fake(reply))
    srv = launch.serve(m)
    threading.Thread(target=srv.serve_forever, daemon=True).start()
    m.run()
    try:
        with sync_playwright() as pw:
            b = pw.chromium.launch()
            p = b.new_page(viewport=dict(width=390, height=844))
            p.set_default_timeout(7000)
            errors = []
            p.on("pageerror", lambda exc: errors.append(str(exc)))
            p.goto("http://" + srv.host + "/#" + srv.key)
            expect(p.locator("#health")).to_have_text("本机已连接")
            p.click("#create")
            p.click("#notebook > summary")
            p.select_option("#book", pid)
            p.check("#traceOpt")
            expect(p.locator("#continueJob")).to_be_visible()
            p.fill("#goal", "继续这个项目")
            p.press("#goal", "Tab")
            expect(p.locator("#goal")).to_have_value("制作交接清单")
            expect(p.locator("[name=criteria]")).to_have_value("列出时间")
            expect(p.locator("[name=authority]")).to_have_value("confirm")
            expect(p.locator("#start")).to_be_disabled()
            p.check("#traceShare")
            p.check("#memoryConsent")
            p.check("[name=consent]")
            p.click("#start")
            expect(p.locator("#approve")).to_be_visible(timeout=11000)
            expect(p.locator("#briefGrid")).to_contain_text("先查时间")
            assert m.view()["project"]["config"]["journey"]["parent"] == old
            p.click("#journey summary")
            expect(p.locator("#journeyList")).to_contain_text("H01")
            p.fill("#answer", "请每次说清证据")
            p.check("#learnFeedback")
            with p.expect_response(lambda r: r.url.endswith("/api/control")) as completed:
                p.click("#feedback")
            assert completed.value.json()["project"]["patternInputs"] == [0]
            expect(p.locator("#learnFeedback")).not_to_be_checked()
            assert not errors and p.evaluate("document.documentElement.scrollWidth<=innerWidth")
            b.close()
    finally:
        m.close()
        srv.shutdown()
        srv.server_close()


def test_revised_decisions_and_rolling_window(tmp_path):
    m = project5.Manager(tmp_path)
    pid = create(m)
    request(m, pid, rev=0, key="timing", text="六点复核")
    m.start(form(m, pid), None)
    first = m.active
    gate = drive(m, Fake(reply))
    assert gate["status"] == "OWNER"
    m.control(first, "stop")
    assert timeline(m, pid)["links"][first]["sameDecisions"] == ["P:timing"]
    request(m, pid, rev=1, key="timing", op="replace", text="七点复核")
    assert not timeline(m, pid)["links"][first]["sameDecisions"]
    for n in range(12):
        job = m.start(form(m, pid, goal="任务 " + str(n)), m.active)["project"]
        assert "六点复核" not in project5.prompt(job, "SURVEY", "test")
        m.control(m.active, "stop")
    view = timeline(m, pid)
    assert len(view["runs"]) == 12 and view["older"] == 1 and first not in view["links"]


def test_permission_only_or_unselected_feedback_cannot_become_pattern(tmp_path):
    m = project5.Manager(tmp_path)
    pid = create(m)
    for _ in range(2):
        m.start(form(m, pid), m.active)
        gate = drive(m, Fake(reply))
        with pytest.raises(ValueError):
            m.control(m.active, "approve", gate["ticket"]["id"], learn=True)
        m.control(m.active, "feedback", gate["ticket"]["id"], "请优先完成交付")
        gate = drive(m, Fake(reply))
        m.control(m.active, "approve", gate["ticket"]["id"])
        m.control(m.active, "stop")
    assert not timeline(m, pid)["patterns"]
    assert "请优先完成交付" not in (m.library.root / f"trail-{pid}.json").read_text()


def test_missing_receipt_persists_unknown_not_resumable(tmp_path):
    m = project5.Manager(tmp_path)
    pid = create(m)
    m.start(form(m, pid), None)

    def lost(*a, **kw):
        raise TimeoutError("private")

    s = drive(m, lost)
    assert s["status"] == "RECONCILE" and s["pending"]
    (row,) = timeline(m, pid)["runs"]
    assert row["status"] == "UNKNOWN" and not row["resumable"]
    m.control(m.active, "stop")
    (row,) = timeline(m, pid)["runs"]
    assert row["status"] == "UNKNOWN" and not row["resumable"]


def test_parent_requires_original_scope_and_new_inputs(tmp_path):
    m = project5.Manager(tmp_path)
    pid = create(m)
    s = m.start(form(m, pid, source="上一轮私有材料", limits="上一轮私有限制"), None)["project"]
    m.control(m.active, "stop")
    old = s["id"]
    t = timeline(m, pid)
    assert "上一轮私有" not in json.dumps(t, ensure_ascii=False)
    for patch in (dict(source="新材料"), dict(limits="新限制")):
        with pytest.raises(ValueError):
            m.start(form(m, pid, old, **patch), old)
    s = m.start(form(m, pid, old, source="新材料", limits="只执行当前任务"), old)["project"]
    assert "上一轮私有" not in project5.prompt(s, "SURVEY", "test")
    assert s["config"]["journey"]["parent"] == old


def test_bootstrap_denies_bare_intent_without_selection(tmp_path):
    m = project5.Manager(tmp_path)
    pid = create(m)
    f = form(m, pid)
    for cfg in [
        f | dict(goal="继续这个项目"),
        f | dict(journey={"share": True, "stamp": f["journey"]["stamp"], "parent": "", "runs": []}),
        {k: v for k, v in f.items() if k != "memory"},
    ]:
        with pytest.raises(ValueError):
            m.start(cfg, None)
    assert m.active is None


def test_timeline_without_effective_memory_is_not_model_approval(tmp_path):
    m = project5.Manager(tmp_path)
    pid = create(m)
    m.start(form(m, pid, authority="auto"), None)
    final = drive(m, Fake(reply))
    assert final["ticket"]["kind"] == "final"
    assert timeline(m, pid)["runs"][0]["status"] == "OWNER"
    m.control(m.active, "accept", final["ticket"]["id"])
    (row,) = timeline(m, pid)["runs"]
    assert row["status"] == "DONE" and not row["resumable"]
    with pytest.raises(ValueError):
        m.start(form(m, pid, m.active), m.active)
    s = m.start(form(m, pid, goal="下个交接人"), m.active)["project"]
    assert not s["review"] and not s["decisions"] and not s["ticket"]
    assert s["config"]["journey"]["currentLinks"]["related"][0]["issues"] == ["shift"]


def test_no_multiple_continuations_even_with_two_state_directories(tmp_path):
    shared = tmp_path / "profiles"
    a, b = tmp_path / "a", tmp_path / "b"
    a.mkdir()
    b.mkdir()
    m1 = project5.Manager(a, memory_dir=shared)
    pid = create(m1)
    m1.start(form(m1, pid), None)
    m1.control(m1.active, "stop")
    old = m1.active
    m2 = project5.Manager(b, memory_dir=shared)
    stale = form(m2, pid, old)
    m1.start(form(m1, pid, old), old)
    with pytest.raises(ValueError):
        m2.start(stale, None)
    with pytest.raises(ValueError):
        m2.start(form(m2, pid, old), None)
    assert not list(b.glob("job-*"))
