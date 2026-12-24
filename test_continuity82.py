"""Offline Owner and agent fixtures only; no provider, real account or production approval."""

import json
import threading
from unittest.mock import patch

import pytest
from playwright.sync_api import expect, sync_playwright

import engines5
import launch
from project5 import Manager
from supervise4 import exclusive
from test_project5 import ALL, FORM
from test_supervision81 import Fake, drive
from test_workspace8 import tree  # noqa: F401


@pytest.fixture(autouse=True)
def offline(monkeypatch):
    monkeypatch.setattr(engines5, "installed", lambda: ALL)
    monkeypatch.setattr(engines5, "turn", lambda *a, **kw: pytest.fail("unexpected provider call"))


def create(m, target=""):
    return m.memory(dict(action="create", target=target, name="同名项目", confirm=True))["id"]


def request(m, pid, include=False, target="", **change):
    data = {"action": "preview", "id": pid, "target": target, "global": include}
    if change:
        c = dict(op="add", confirm=True, key="roi", kind="decision", source="纪要 #4", text="标注后置", rev=0)
        scope = change.pop("scope", pid)
        c.update(change)
        if c["op"] == "forget":
            c = {k: c[k] for k in ("op", "confirm", "rev", "key")}
        data.update(action="change", scope=scope, change=c)
    return m.memory(data)


def selection(preview):
    return {k: preview["snapshot"][k] for k in ("id", "global", "stamp")} | {"share": True}


def start(m, sel, **kw):
    opts = dict(FORM, strict=True, main="codex", memory=sel, criteria="给出交接时间", maxCalls=20)
    return m.start(opts | kw, m.active)["project"]


def answer(ctx, obj):
    if "survey" in obj:
        obj["memoryUse"] = {
            k: dict(
                use={"P:roi": "apply", "P:later": "context", "P:language": "override"}.get(k, "apply"),
                why="与当前目标逐项核对",
            )
            for k in ctx["recalled"]
        }
    if ctx["mandate"]["final"]:
        obj["learn"] = [
            dict(key="shift", text="本批交接在周一下午", ref="MATERIAL", quote="周一下午", kind="fact")
        ]


def test_two_jobs_two_roots_privacy_and_feedback(tmp_path):
    shared = tmp_path / "books"

    def new(n):
        d = tmp_path / n
        d.mkdir(mode=0o700)
        return Manager(d, memory_dir=shared)

    m = new("first")
    a, b = create(m), create(m)
    request(m, b, text="标注强制，另一项目私有-123")
    request(m, a, key="language", kind="preference", text="先用英文")
    request(m, a, key="later", rev=1, kind="open", text="归档以后做")
    request(m, a, rev=2)
    request(m, a, True, key="language", scope="global", kind="preference", text="不可泄露的被遮盖全局值")
    request(m, a, True, key="voice", scope="global", rev=1, kind="preference", text="先给结论")
    pre = request(m, a, True)
    c = pre["snapshot"]
    assert set(c["pool"]) == {"G:voice", "P:language", "P:later", "P:roi"}
    assert "G:voice" not in request(m, a)["snapshot"]["pool"]
    start(m, selection(pre), limits="本轮用中文")

    def capture(ctx, obj):
        encoded = json.dumps(ctx, ensure_ascii=False)
        assert "另一项目私有" not in encoded and "被遮盖全局值" not in encoded
        if ctx["supervisionPhase"] == "PLAN":
            assert "P:roi" in ctx["allowedBasis"] and not {"P:language", "P:later"}.intersection(
                ctx["allowedBasis"]
            )
        if ctx["supervisionPhase"] in ("READY", "ACK", "WORK"):
            assert (
                ctx["applicableMemory"] == {"P:roi": "标注后置", "G:voice": "先给结论"}
                and "先用英文" not in encoded
            )
        answer(ctx, obj)

    s = drive(m, Fake(capture))
    assert s["ticket"]["kind"] == "final" and s["config"]["oversight"]["baseline"] == ""
    assert "P:shift" not in request(m, a)["snapshot"]["pool"]
    promote = dict(
        action="promote", job=s["id"], ticket=s["suggestionTicket"], id=a, key="shift", rev=3, confirm=True
    )
    for no in (dict(id=b), dict(confirm=1), dict(ticket="bad"), dict(rev=0)):
        with pytest.raises(ValueError):
            m.memory(promote | no)
    m.memory(promote)
    with pytest.raises(ValueError):
        m.memory(promote | dict(rev=4))
    assert m.view()["project"]["ticket"] == s["ticket"] and not s["decisions"]
    assert m.library.file.stat().st_mode & 0o777 == 0o600
    m2 = new("second")
    snap = request(m2, a)
    assert snap["snapshot"]["pool"]["P:shift"]["source"] == s["id"] + ":MATERIAL:周一下午"
    new_job = start(m2, selection(snap), authority="confirm", maxCalls=12, minutes=11)
    assert new_job["config"]["authority"] == "confirm" and new_job["config"]["maxCalls"] == 12
    assert not new_job["sessions"] and not new_job["review"] and not new_job["decisions"]
    s2 = drive(m2, Fake(answer))
    assert s2["ticket"]["kind"] == "dispatch" and "P:shift" in s2["survey"]["quotes"]
    assert not set(s["sessions"].values()).intersection(s2["sessions"].values())
    assert list(request(m2, b)["snapshot"]["pool"]) == ["P:roi"]
    assert "P:shift" not in s["config"]["memory"]["pool"]


def test_conflict_stale_start_lock_and_revoke(tmp_path):
    m = Manager(tmp_path)
    pid = create(m)
    old = selection(request(m, pid))
    with pytest.raises(ValueError):
        request(m, pid, confirm=1)
    active = selection(request(m, pid, rev=0))
    with exclusive(m.library.root), pytest.raises(ValueError):
        request(m, pid, rev=1, key="xx")
    for sel in (old, dict(active, share=1), dict(active, pool={}), dict(active, stamp="")):
        with pytest.raises(ValueError):
            start(m, sel)
    with pytest.raises(ValueError):
        start(m, active, strict=False)
    assert not m.active
    start(m, active)
    f = Fake(answer)
    s = drive(m, f, 2)
    assert s["phase"] == "READY"
    request(m, pid, op="replace", rev=1, text="标注必须完成")
    s = drive(m, f)
    assert s["status"] == "RECONCILE" and "main" not in s["sessions"]
    assert s["config"]["memory"]["pool"]["P:roi"]["text"] == "标注后置"
    request(m, pid, op="forget", rev=2)
    assert not request(Manager(tmp_path), pid)["snapshot"]["pool"]
    assert "标注必须完成" not in m.library.file.read_text()


@pytest.mark.parametrize("fault", ["missing", "unknown", "misquote", "only-memory", "ignored", "closed"])
def test_fail_closed_route_and_use(tmp_path, fault):
    m = Manager(tmp_path)
    pid = create(m)
    start(m, selection(request(m, pid, rev=0)))

    def mutate(c, o):
        answer(c, o)
        if "survey" in o:
            if fault == "missing":
                del o["memoryUse"]
            if fault == "unknown":
                o["memoryUse"]["G:secret"] = dict(use="override", why="无")
            if fault == "misquote":
                o["survey"]["quotes"]["P:roi"] = "没有此原文"
            if fault == "ignored":
                o["memoryUse"]["P:roi"]["use"] = "context"
            if fault == "closed":
                o["route"]["steps"][0]["issue"] = "roi"
        if "order" in o:
            if fault == "only-memory":
                o["order"]["basis"] = ["P:roi"]
            if fault == "ignored":
                o["order"]["basis"] = ["OWNER", "P:roi"]

    f = Fake(mutate)
    s = drive(m, f)
    assert s["status"] == "RECONCILE" and "ACK" not in f.phases
    if fault not in ("only-memory", "ignored"):
        assert "main" not in s["sessions"]


def test_reopen_requires_changed_verified_source(tmp_path):
    m = Manager(tmp_path)
    pid = create(m)
    sel = selection(request(m, pid, rev=0))
    h = dict(issues={"AC01": "roi"})
    with pytest.raises(ValueError):
        start(m, sel, historyPack=json.dumps(h))

    def pack(text, status):
        return json.dumps(
            h | dict(records=[dict(id="delta", rank=1, text=text, status=status)], reopen={"roi": "delta"})
        )

    for v, status in [(" 标注后置 ", "verified"), ("标注需交付", "unknown")]:
        with pytest.raises(ValueError):
            start(m, sel, historyPack=pack(v, status))
    start(m, sel, historyPack=pack("标注必须交付", "verified"))

    def reopen(c, o):
        answer(c, o)
        if "survey" in o:
            o["memoryUse"]["P:roi"]["use"] = "override"

    s = drive(m, Fake(reopen))
    assert s["ticket"]["kind"] == "final" and "delta" in s["orders"][0]["order"]["basis"]


def test_corrupt_or_shared_storage_rejected(tmp_path):
    m = Manager(tmp_path)
    a = create(m)
    p = m.library.file
    p.chmod(0o644)
    with pytest.raises(ValueError):
        request(m, a)
    p.chmod(0o600)
    p.write_text(p.read_text().replace("同名项目", "wrong"))
    with pytest.raises(ValueError):
        request(m, a)
    alt = tmp_path / "link"
    alt.symlink_to(p.parent, target_is_directory=True)
    with pytest.raises(ValueError):
        Manager(tmp_path / "other", memory_dir=alt)


def test_repository_binding(tree, tmp_path):  # noqa: F811
    import library82

    source, work, m, form = tree
    fp = form["target"]
    a = create(m, fp)
    text = create(m)
    sel = selection(request(m, a, target=fp, rev=0))
    for target, pid in [("", a), (fp, text), ("another", a)]:
        with pytest.raises(ValueError):
            request(m, pid, target=target)
    with pytest.raises(ValueError):
        Manager(m.root, m.target_path, source / "notes")
    with patch.object(library82, "repo_binding", return_value="a" * 64), pytest.raises(ValueError):
        request(m, a, target=fp)
    s = start(m, sel, **form)
    assert s["config"]["memory"]["id"] == a
    assert not s["ticket"] and not s["review"]


def test_invalid_suggestion_not_saved(tmp_path):
    m = Manager(tmp_path)
    pid = create(m)
    start(m, selection(request(m, pid)))

    def untrusted(c, o):
        answer(c, o)
        if "learn" in o:
            o["learn"][0]["quote"] = "外部捏造的授权"

    s = drive(m, Fake(untrusted))
    assert s["ticket"]["kind"] == "final" and s["suggestions"] == []
    assert not request(m, pid)["snapshot"]["pool"]


def test_browser_notebook(tmp_path, monkeypatch):
    m = Manager(tmp_path)
    srv = launch.serve(m)
    monkeypatch.setattr(engines5, "turn", Fake(answer))
    threading.Thread(target=srv.serve_forever, daemon=True).start()
    m.run()
    try:
        with sync_playwright() as pw:
            browser = pw.chromium.launch()
            p = browser.new_page(viewport={"width": 390, "height": 844})
            p.set_default_timeout(7000)
            errors = []
            p.on("pageerror", lambda exc: errors.append(str(exc)))
            p.on(
                "dialog",
                lambda dialog: dialog.accept("演示项目") if dialog.type == "prompt" else dialog.accept(),
            )
            p.goto("http://" + srv.host + "/#" + srv.key)
            expect(p.locator("#health")).to_have_text("本机已连接")
            p.click("#sample")
            p.click("#notebook > summary")
            p.click("#newBook")
            expect(p.locator("#memoryConsent")).to_be_visible()
            p.click("#editPanel > summary")
            p.fill("#memKey", "voice")
            p.fill("#memText", "<b>先结论</b>")
            p.fill("#memSource", "需求说明")
            p.click("#saveNote")
            expect(p.locator("#bookList")).to_contain_text("<b>先结论</b>")
            assert p.locator("#bookList b").count() == 1
            p.get_by_text("纠正", exact=True).click()
            p.fill("#memText", "先说结果")
            p.click("#saveNote")
            expect(p.locator("#bookList")).to_contain_text("先说结果")
            p.fill("[name=source]", "周一下午")
            p.fill("[name=criteria]", "交接时间")
            p.select_option("[name=authority]", "auto")
            p.check("[name=consent]")
            expect(p.locator("#start")).to_be_disabled()
            p.check("#memoryConsent")
            p.check("[name=consent]")
            p.click("#start")
            expect(p.locator("#accept")).to_be_visible()
            p.click("#recallDetails > summary")
            expect(p.locator("#recallList")).to_contain_text("本轮采用")
            p.click("#proposals button")
            expect(p.locator("#proposals button")).to_have_text("已保存")
            assert m.view()["project"]["status"] == "OWNER"
            p.click("#stop")
            expect(p.locator("#badge")).to_have_text("已结束")
            p.click("#create")
            p.click("#notebook > summary")
            p.select_option("#book", index=1)
            expect(p.locator("#bookList")).to_contain_text("本批交接在周一下午")
            p.get_by_text("遗忘", exact=True).first.click()
            expect(p.locator("#bookLabel")).to_contain_text("本次 1 条")
            assert not errors and p.evaluate("document.documentElement.scrollWidth<=innerWidth")
            browser.close()
    finally:
        m.close()
        srv.shutdown()
        srv.server_close()


def test_open_item_is_candidate_only_and_does_not_expand_next_scope(tmp_path):
    m = Manager(tmp_path)
    pid = create(m)
    old = start(m, selection(request(m, pid)), criteria="执行甲\n执行乙", authority="confirm")
    f = Fake(answer)
    gate = drive(m, f)
    assert gate["ticket"]["kind"] == "dispatch"
    m.control(old["id"], "approve", gate["ticket"]["id"])
    item = drive(m, f)
    assert item["ticket"]["kind"] == "dispatch" and item["assignment"]["acs"] == ["AC02"]
    end = m.control(old["id"], "stop")["project"]
    (candidate,) = end["suggestions"]
    assert (
        candidate["kind"] == "open"
        and candidate["quote"] == "执行乙"
        and not request(m, pid)["snapshot"]["pool"]
    )
    m.memory(
        dict(
            action="promote",
            job=end["id"],
            id=pid,
            key=candidate["key"],
            ticket=end["suggestionTicket"],
            rev=0,
            confirm=True,
        )
    )
    nxt = start(m, selection(request(m, pid)), criteria="只做丙")
    assert (
        nxt["config"]["acs"] == {"AC01": "只做丙"}
        and nxt["config"]["memory"]["pool"]["P:ac02"]["kind"] == "open"
    )
    assert not nxt["decisions"] and not nxt["review"]


def test_only_explicitly_shared_storage_and_restart_guard(tmp_path):
    store = tmp_path / "store"
    other = tmp_path / "else"
    other.mkdir(mode=0o700)
    home = tmp_path / "run"
    home.mkdir(mode=0o700)
    m = Manager(home, memory_dir=store)
    pid = create(m)
    old = start(m, selection(request(m, pid, rev=0)))
    assert not Manager(other).memory(dict(action="list", target=""))["projects"]
    m2 = Manager(home, memory_dir=store)
    assert m2.view()["project"]["status"] == "PAUSED"
    request(m, pid, op="forget", rev=1)
    m2.control(old["id"], "resume")
    m2.step()
    assert m2.view()["project"]["status"] == "RECONCILE" and m2.view()["project"]["calls"] == 0


def test_pre_dispatch_gaps_never_substitute_for_delivery_or_approval(tmp_path):
    import project5

    m = Manager(tmp_path)
    pid = create(m)
    job = start(m, selection(request(m, pid, rev=0)), authority="confirm")
    survey = project5.prompt(job, "SURVEY", "example")
    assert "不属于 gaps" in survey and "在 PLAN 后请求 Owner 批准" in survey

    def pending(c, o):
        answer(c, o)
        if "survey" in o:
            o["survey"]["gaps"] = ["本轮所需的适用范围未知"]

    gate = drive(m, Fake(pending))
    assert gate["ticket"]["kind"] == "question" and "main" not in gate["sessions"]
    assert not gate.get("route") and not gate["review"]
    m.control(gate["id"], "feedback", gate["ticket"]["id"], "仅限周一值班交接。")
    ready = drive(m, Fake(answer))
    assert ready["ticket"]["kind"] == "dispatch" and not ready["review"] and not ready["draft"]
