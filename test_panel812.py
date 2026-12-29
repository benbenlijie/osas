"""Local UI, synthetic agents, fixed CLI output, a real isolated checkout. No paid models."""

import json
from pathlib import Path
import threading

import pytest
from playwright.sync_api import sync_playwright, expect

import catalog812
import engines5
import launch
import project5
from test_intake86 import fresh, options, Driver  # noqa: F401
from test_project5 import FORM, Agents, ALL
from test_takeover89 import local, controller, UID  # noqa: F401
from test_supervision81 import drive

NONCE = "a" * 32


def test_catalog_modes_and_filter():
    data = {
        "models": [
            {"slug": "allowed", "visibility": "list"},
            {"slug": "hidden", "visibility": "hide"},
            {"slug": "blocked", "visibility": "list", "supported_in_api": False},
            {"slug": "ignored"},
            {"slug": "allowed", "visibility": "list"},
            {"slug": "<script>", "visibility": "list"},
        ]
    }
    assert catalog812.parse("codex", json.dumps(data).encode()) == ["allowed"]
    assert catalog812.parse("opencode", b"a/model\nwarning\na/model\nb/custom:2\n") == [
        "a/model",
        "b/custom:2",
    ]
    assert catalog812.parse(
        "claude", b"--model <model> alias like 'opus', or 'sonnet'\n --other <option> 'no'"
    ) == ["opus", "sonnet"]


def test_catalog_timeout_cache_and_fixed_arguments(monkeypatch):
    c = catalog812.Catalog()
    calls = []
    monkeypatch.setattr(catalog812.shutil, "which", lambda e: "/fake/" + e)

    def invoke(argv, cwd, env, body, *args, consume):
        calls.append(argv)
        assert callable(consume)
        assert cwd.is_dir() and cwd != Path.cwd() and body == b"" and "CODEX_THREAD_ID" not in env
        raise TimeoutError("private path not for page")

    monkeypatch.setattr(engines5, "invoke", invoke)
    for e in ["other", "codex --help", None, {}]:
        with pytest.raises(ValueError):
            c.get(e)
    for _ in range(2):
        data = c.get("codex")
        assert not data["models"] and "private" not in repr(data)
    assert calls == [["/fake/codex", "debug", "models"]]
    with pytest.raises(ValueError):
        c.get("codex", 1)
    c.get("opencode")
    assert calls[-1] == ["/fake/opencode", "models", "--standalone"]


@pytest.fixture
def textjob(tmp_path, monkeypatch):
    monkeypatch.setattr(engines5, "installed", lambda: ALL)
    monkeypatch.setattr(engines5, "turn", lambda *a, **kw: pytest.fail("unexpected CLI"))
    m = project5.Manager(tmp_path)
    m.start(FORM, None)
    yield m
    m.close()


class Talk:
    def __init__(self, m):
        self.m = m
        self.base = Agents()
        self.msg = []

    def __call__(self, folder, engine, model, sid, prompt, *args, **opts):
        ctx = json.loads(prompt.splitlines()[1])
        phase = ctx.get("supervisionPhase")
        if phase == "MESSAGE":
            assert folder.name == "supervisor" and sid == self.base.ids["supervisor"]
            self.msg.append(ctx["question"])
            return sid, json.dumps(dict(tag=ctx["tag"], answer="已收到 <b>不是 HTML</b>"))
        assert "private note" not in prompt
        return self.base(folder, engine, model, sid, prompt, *args, **opts)


def test_message_single_turn_pause_and_dedupe(textjob):
    m = textjob
    d = Talk(m)
    job = m.active
    before = m.control(job, "pause")["project"]
    for text in ["", " ", None, "x" * 1201, "\x00"]:
        with pytest.raises(ValueError):
            m.message(job, NONCE, text)
    m.message(job, NONCE, "private note")
    m.message(job, NONCE, "private note")
    for args in [(job, NONCE, "other"), ("other", NONCE, "private note"), (job, "c" * 32, "second")]:
        with pytest.raises(ValueError):
            m.message(*args)
    assert not m.step() and not d.msg
    m.control(job, "resume")
    s = drive(m, d, steps=2)
    assert s["status"] == "RUNNING" and s["calls"] == 2 and d.msg == ["private note"]
    assert s["config"] == before["config"] and s["deadline"] == before["deadline"] and not s["decisions"]
    assert s["inbox"][0]["answer"].startswith("已收到") and s["receipts"][1]["phase"] == "MESSAGE"
    assert m.message(job, NONCE, "private note")["project"]["rev"] == s["rev"]
    m.control(job, "pause")
    reopened = project5.Manager(m.root)
    try:
        assert reopened.view()["project"]["inbox"] == s["inbox"]
        reopened.control(job, "resume")
        z = drive(reopened, d)
        assert z["ticket"]["kind"] == "final" and len(d.msg) == 1
        with pytest.raises(ValueError):
            reopened.message(job, "b" * 32, "continue")
    finally:
        reopened.close()


def test_inflight_message_and_bad_reply(textjob):
    m = textjob
    d = Talk(m)

    def turn(*args, **kw):
        if not d.base.calls:
            m.message(m.active, NONCE, "private note")
            assert not m.step()
        uid, r = d(*args, **kw)
        return uid, '{"tag":"wrong","answer":"stale"}' if d.msg else r

    s = drive(m, turn)
    assert s["status"] == "RECONCILE" and not m.step() and "answer" not in s["inbox"][0]
    assert len(d.msg) == 1 and s["calls"] == 2
    with pytest.raises(ValueError):
        m.message(m.active, "b" * 32, "again")


def test_adopted_session_message(local, controller):  # noqa: F811
    m = controller
    form = local.form(m)
    m.start(form, None)
    m.message(m.active, NONCE, "private note")

    def turn(folder, engine, model, sid, body, *args, **kw):
        ctx = json.loads(body.splitlines()[1])
        phase = ctx["supervisionPhase"]
        if phase == "MESSAGE":
            assert sid == UID and folder == local.root and kw["tree_mode"]
            raw = json.dumps(dict(tag=ctx["tag"], answer="ok"))
            local.turn(body, raw)
            return UID, raw
        assert "private note" not in body
        return local(folder, engine, model, sid, body, *args, **kw)

    s = drive(m, turn)
    assert s["ticket"]["kind"] == "final" and s["cursor89"]["count"] == 8 and s["inbox"][0]["answer"] == "ok"
    assert [r["phase"] for r in s["receipts"][:3]] == ["ADOPT", "GOAL", "MESSAGE"]
    assert s["calls"] == 10 and s["sessions"]["supervisor"] == UID


def test_inspect_timeout_no_retry_or_write(fresh):  # noqa: F811
    m, repo = fresh
    form = options(m, repo)
    m.start(form, None)
    d = Driver()
    with pytest.raises(ValueError):
        m.inspect_job(m.active)

    def interrupt(*args, **kwargs):
        ctx = json.loads(args[4].splitlines()[1])
        if ctx["supervisionPhase"] == "WORK" and ctx.get("toolResults"):
            raise TimeoutError("secret_cli_output")
        return d(*args, **kwargs)

    s = drive(m, interrupt)
    assert s["status"] == "RECONCILE" and not m.step()
    job = m.folder(s)
    prior = (job / "state.json").read_bytes()
    report = m.inspect_job(m.active)
    assert (
        not report["recoverable"]
        and "与原始基线相同" in str(report)
        and "读取 1 次，写入 0 次" in str(report)
    )
    assert "secret_cli_output" not in str(report) and "不符或无法读取" not in str(report)
    assert (job / "state.json").read_bytes() == prior and not m.step()
    (Path(s["treeLocation"]) / "demo/value.py").write_text("value = 3\n")
    assert "与登记现场不符" in str(m.inspect_job(m.active))
    with pytest.raises(ValueError):
        m.inspect_job("bad")
    with pytest.raises(ValueError):
        m.control(m.active, "resume")
    with pytest.raises(ValueError):
        m.message(m.active, NONCE, "again")
    assert (job / "state.json").read_bytes() == prior


def test_browser_picker_and_board(fresh, monkeypatch):  # noqa: F811
    m, repo = fresh
    d = Talk(m)
    monkeypatch.setattr(engines5, "turn", d)

    def models(engine):
        return dict(
            models=["gpt-example", "gpt-test"] if engine == "codex" else ["demo/model"], source="fixture"
        )

    monkeypatch.setattr(catalog812, "discover", models)
    server = launch.serve(m)
    threading.Thread(target=server.serve_forever, daemon=True).start()
    try:
        with sync_playwright() as pw:
            b = pw.chromium.launch()
            p = b.new_page(viewport={"width": 390, "height": 830})
            p.set_default_timeout(8000)
            errors = []
            p.on("pageerror", lambda e: errors.append(str(e)))
            p.goto("http://" + server.host + "/#" + server.key)
            expect(p.locator("#health")).to_have_text("本机已连接")
            p.fill("[name=supervisorModel]", "ExAm")
            expect(p.locator("#supervisorChoices option")).to_have_count(2)
            p.select_option("#supervisorChoices", "gpt-example")
            assert p.input_value("[name=supervisorModel]") == "gpt-example"
            p.check("[name=consent]")
            p.select_option("[name=main]", "opencode")
            assert not p.is_checked("[name=consent]")
            p.select_option("#mainChoices", "demo/model")
            p.fill("[name=mainModel]", "demo/custom")
            p.click("#mainRefresh")
            assert (
                p.input_value("[name=mainModel]") == "demo/custom"
                and p.input_value("[name=supervisorModel]") == "gpt-example"
            )
            p.click("#sample")
            p.uncheck("[name=strict]")
            p.check("[name=consent]")
            p.click("#start")
            expect(p.locator("#chat812")).to_be_visible()
            p.on("dialog", lambda v: v.accept())
            p.fill("#owner812", "private note")
            p.click("#send812")
            expect(p.locator("#messages812")).to_contain_text("已排队")
            assert not d.msg
            drive(m, d, steps=2)
            expect(p.locator("#messages812")).to_contain_text("已收到")
            assert not p.locator("#messages812 b b").count()
            d.base.fault = "timeout"
            drive(m, d)
            expect(p.locator("#inspect812")).to_be_visible()
            p.click("#inspect812")
            expect(p.locator("#findings812")).to_contain_text("本次不能直接恢复")
            expect(p.locator("#send812")).to_be_disabled()
            assert not errors and p.evaluate("document.documentElement.scrollWidth<=innerWidth")
            b.close()
    finally:
        server.shutdown()
        server.server_close()


@pytest.mark.parametrize("budget", [13, 26])
def test_question_does_not_displace_work_or_approval(fresh, budget):  # noqa: F811
    m, repo = fresh
    m.start(dict(options(m, repo), maxCalls=budget), None)
    d = Driver()
    sent = []
    if budget == 13:
        m.message(m.active, NONCE, "private note")

    def turn(folder, engine, model, sid, text, *args, **kw):
        ctx = json.loads(text.splitlines()[1])
        if ctx["supervisionPhase"] == "MESSAGE":
            assert sid == d.sessions["supervisor"]
            sent.append(ctx["question"])
            return sid, json.dumps(dict(tag=ctx["tag"], answer="ok"))
        if budget == 26 and ctx["supervisionPhase"] == "WORK" and not ctx.get("toolResults"):
            m.message(m.active, NONCE, "private note")
        assert "private note" not in text
        return d(folder, engine, model, sid, text, *args, **kw)

    s = drive(m, turn)
    assert s["status"] == "OWNER" and s["ticket"]["kind"] == "execute", s["notice"]
    assert sent == ([] if budget == 13 else ["private note"])
    assert s["receipts"][-1]["phase"] == "GOAL" and s["calls"] == len(s["receipts"]) == 13 + len(sent)
    assert not s.get("result") and (repo / "demo/value.py").read_text() == "value = 1\n"
    if sent:
        phases = [r["phase"] for r in s["receipts"]]
        i = phases.index("MESSAGE")
        assert phases[i - 1 : i + 2] == ["WORK", "MESSAGE", "WORK"]


def test_message_timeout_never_retries(textjob):
    m = textjob
    d = Talk(m)
    m.message(m.active, NONCE, "private note")

    def interrupt(*args, **kw):
        result = d(*args, **kw)
        if d.msg:
            raise TimeoutError()
        return result

    s = drive(m, interrupt)
    assert s["status"] == "RECONCILE" and s["pending"]["phase"] == "MESSAGE"
    report = m.inspect_job(m.active)
    assert not report["recoverable"] and "原问题" in str(report) and not m.step()
    assert d.msg == ["private note"] and "answer" not in s["inbox"][0]


def test_previous_opt_in_summary_and_tamper(fresh):  # noqa: F811
    import checkup812
    from supervise4 import digest

    m, repo = fresh
    m.start(options(m, repo), None)
    d = Driver()

    def interrupt(*args, **kw):
        if json.loads(args[4].splitlines()[1])["supervisionPhase"] == "WORK":
            raise TimeoutError()
        return d(*args, **kw)

    s = drive(m, interrupt)
    assert s["status"] == "RECONCILE"
    root = Path.home() / ".local/state/osas810"
    old = root / m.folder(s).name
    old.mkdir(parents=True, mode=0o700)
    root.chmod(0o700)
    raw = json.loads((m.folder(s) / "state.json").read_bytes())
    raw["state"]["version"] = "8.10"
    raw["digest"] = digest(raw["state"])
    file = old / "state.json"
    file.write_text(json.dumps(raw))
    file.chmod(0o600)
    before = file.read_bytes()
    with pytest.raises(ValueError):
        checkup812.previous("../8.10")
    result = checkup812.previous("8.10")
    assert not result["recoverable"] and "原版看板" in str(result) and "缺失或与归档不一致" in str(result)
    assert file.read_bytes() == before and not list(old.glob("turn-*")) and "id" not in result
    raw["state"]["calls"] += 1
    file.write_text(json.dumps(raw))
    with pytest.raises(ValueError, match="摘要"):
        checkup812.previous("8.10")

    root814 = Path.home() / ".local/state/osas814"
    old814 = root814 / m.folder(s).name
    old814.mkdir(parents=True, mode=0o700)
    root814.chmod(0o700)
    fresh_raw = json.loads((m.folder(s) / "state.json").read_bytes())
    fresh_raw["state"]["version"] = "8.14"
    fresh_raw["digest"] = digest(fresh_raw["state"])
    file814 = old814 / "state.json"
    file814.write_text(json.dumps(fresh_raw))
    file814.chmod(0o600)
    before814 = file814.read_bytes()
    with pytest.raises(ValueError):
        checkup812.previous("../8.14")
    result814 = checkup812.previous("8.14")
    assert "这是 8.14 的只读报告" in str(result814)
    assert file814.read_bytes() == before814 and "id" not in result814


def test_large_catalog_streams_past_both_old_caps(tmp_path):
    import sys
    import time
    import tracemalloc

    script = """
import sys
write = sys.stdout.buffer.write
write(b'{"models":[{"slug":"first","visibility":"list","metadata":"')
for _ in range(512):
    write(b'x' * 65536)
write(b'"},{"slug":"last","visibility":"list"}]}')
"""
    tracing = tracemalloc.is_tracing()
    if not tracing:
        tracemalloc.start()
    try:
        result = engines5.invoke(
            [sys.executable, "-IBc", script], tmp_path, {}, b"", time.monotonic() + 10,
            lambda: False, consume=lambda chunks: catalog812.read_models("codex", chunks),
        )
        assert result == ["first", "last"]
        if not tracing:
            assert tracemalloc.get_traced_memory()[1] < 4_000_000
    finally:
        if not tracing:
            tracemalloc.stop()


def test_catalog_unicode_escapes_and_nested_fields_across_chunks():
    data = {"metadata": {"models": [{"slug": "nested", "visibility": "list"}]}, "models": [
        {"description": '中\\"}\n', "nested": {"slug": "wrong"}, "slug": "gpt-demo", "visibility": "list"},
        {"slug": "no", "supported_in_api": False, "visibility": "list"},
        {"slug": "no", "visibility": "hidden"},
        {"slug": "gpt-demo", "visibility": "list"}, None, 3.5e-20]}
    raw = json.dumps(data, ensure_ascii=False).encode().replace(b"gpt-", b"gpt\\u002d")
    for n in (1, 2, 3, 11, 128):
        assert catalog812.read_models("codex", (raw[i:i+n] for i in range(0, len(raw), n))) == ["gpt-demo"]
    assert catalog812.read_models("opencode", [b"x" * 65536, b"x\np/m\r", b"\np/m\nq/f"]) == ["p/m", "q/f"]
    assert catalog812.read_models("claude", [b"--model <mo", b"del>\n 'sonnet'\n--other 'bad'"]) == ["sonnet"]


@pytest.mark.parametrize("suffix", [b"", b"]}garbage", b',{"bad":"\\q"}]}', b",]}", b"]}", b"]}{}"])
def test_catalog_never_returns_partial_results(suffix):
    raw = b'{"models":[{"slug":"ok","visibility":"list"}'
    if suffix == b"]}":
        assert catalog812.parse("codex", raw + suffix) == ["ok"]
    else:
        with pytest.raises(ValueError):
            catalog812.parse("codex", raw + suffix)


def test_discovery_rejects_nonzero_exit_and_truncation(tmp_path, monkeypatch):
    import sys

    monkeypatch.setattr(catalog812.shutil, "which", lambda _: sys.executable)
    script = """import sys
sys.stdout.write('{"models":[{"slug":"ok","visibility":"list","info":"')
for _ in range(160):
    sys.stdout.write('x' * 65536)
"""
    monkeypatch.setitem(catalog812.COMMANDS, "codex", ["-IBc", script])
    assert "格式无效" in catalog812.discover("codex")["source"]
    script += """sys.stdout.write('"}]}')"""
    monkeypatch.setitem(catalog812.COMMANDS, "codex", ["-IBc", script])
    assert catalog812.discover("codex")["models"] == ["ok"]
    monkeypatch.setitem(catalog812.COMMANDS, "codex", ["-IBc", script + ";sys.exit(2)"])
    failed = catalog812.discover("codex")
    assert not failed["models"] and "退出异常" in failed["source"]
