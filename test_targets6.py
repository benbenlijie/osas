"""Real temporary Git repos, fixed local worker and synthetic agent replies. No paid credentials."""

import json
import os
from pathlib import Path
import tempfile
import threading
import unittest
from unittest.mock import patch
import uuid

from playwright.sync_api import sync_playwright, expect

import launch
import targets6
import trial6
from job6 import sha
from project5 import Manager
from test_project5 import FORM, ALL


class Agent:
    def __init__(self):
        self.fail = None
        self.prompts = []
        self.ids = {}

    def __call__(self, folder, engine, model, sid, prompt, timeout, cancel):
        self.prompts.append(prompt)
        role = folder.name
        assert sid == self.ids.get(role)
        if not sid:
            sid = str(uuid.uuid4()) if engine == "codex" else "ses_" + uuid.uuid4().hex
            self.ids[role] = sid
        c = json.loads(prompt.split("\n")[1])
        tag = prompt.rsplit('"tag":"', 1)[1].split('"')[0]
        phase = c["phase"]
        if "当前的根本目标是什么？" in prompt:
            answer = dict(
                goal=c["goal"],
                verdict="DRIFT" if self.fail == "drift" else "ALIGNED",
                evidence="范围未变",
                action="核对候选",
            )
        elif phase == "READY":
            answer = {"ready": True}
        elif phase == "PLAN":
            answer = dict(acs=[c["nextAC"]], task="按本项校对，保持其他字段不变。")
        elif phase == "ACK":
            answer = {"ack": "wrong" if self.fail == "ack" else c["assignment"]["id"]}
        elif phase == "WORK":
            if c["operation"]["kind"] != "repo":
                draft = "仅核对本批预设，请检查回执。不上传任何文本。"
            elif c["operation"]["file"] == "manifest.json":
                src = json.loads(c["original"])
                # Build the synthetic reply independently of the scorer.
                amounts = {}
                conflicts = set()
                for row in src["records"]:
                    key = row["batch"] + "/" + row["id"]
                    if amounts.setdefault(key, row["cents"]) != row["cents"]:
                        conflicts.add(key)
                good = sorted(k for k in amounts if k not in conflicts)
                obj = dict(src, accepted=good, conflicts=sorted(conflicts))
                if c["nextAC"] == "AC02":
                    obj["totals"] = {
                        k: sum(amounts[a] for a in good if a.startswith(k + "/")) for k in ("AC", "BE", "ZH")
                    }
                if self.fail == "wrong" and obj["totals"]:
                    obj["totals"]["AC"] += 1
                draft = trial6.encode(obj).decode()
            else:
                draft = (
                    "  bad python"
                    if self.fail == "syntax"
                    else '\n# keep leading space\nraise Exception("not to be run")\n'
                )
            answer = dict(draft=draft)
        else:
            assert phase == "REVIEW"
            answer = dict(
                checks={
                    key: dict(verdict="PASS", quote=c["draft"].strip()[:12], reason="已检查候选")
                    for key in c["reviewKeys"]
                }
            )
        return sid, json.dumps(dict(tag=tag, **answer), ensure_ascii=False)


def write(path, value):
    path.write_bytes(value if type(value) is bytes else trial6.encode(value))
    path.chmod(0o600)


def job(root, verify=None):
    output = root / "output"
    output.mkdir(mode=0o700)
    run = root / "run.py"
    audit = root / "verify.py"
    write(
        run,
        b'import os\nassert "HOME" in os.environ and "PRIVATE_TEST" not in os.environ\nopen("result.json","x").write(\'[3, 4, 5]\')',
    )
    write(audit, verify or b'import json\nassert sum(json.load(open("result.json")))==12')
    slot = uuid.uuid4().hex
    recipe = root / "recipe.json"
    write(
        recipe,
        dict(
            slot=slot,
            run=str(run),
            runSha=sha(run.read_bytes()),
            verify=str(audit),
            verifySha=sha(audit.read_bytes()),
            outputRoot=str(output),
            seconds=5,
        ),
    )
    return dict(
        kind="local",
        label="本机模拟任务",
        scope="仅运行单次求和检查，校验失败停止。",
        slot=slot,
        recipe=str(recipe),
        recipeSha=sha(recipe.read_bytes()),
    )


def ssh_target(root, cfg):
    cfg = cfg.copy()
    cfg.pop("recipe")
    cfg.update(kind="ssh", alias="loopback")
    config = root / "ssh_config"
    for name in ("identity", "known_hosts"):
        write(root / name, b"not a key")
    write(
        config,
        (
            f"Host loopback\n HostName 127.0.0.1\n User fixture\n Port 1\n IdentityFile {root}/identity\n UserKnownHostsFile {root}/known_hosts\n"
        ).encode(),
    )
    cfg.update(sshConfig=str(config), sshConfigSha=sha(config.read_bytes()))
    return cfg


class Tests(unittest.TestCase):
    def setUp(self):
        mask = os.umask(0o077)
        self.addCleanup(os.umask, mask)
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name).resolve() / "case"
        trial6.prepare(self.root)
        self.repo = self.root / "repo"
        self.file = self.repo / "manifest.json"
        self.orig = self.file.read_bytes()
        self.state = self.root / "state"
        self.state.mkdir(mode=0o700)
        self.target = self.root / "target.json"
        self.agent = Agent()
        for m in (
            patch("engines5.turn", side_effect=self.agent),
            patch("engines5.installed", return_value=ALL),
        ):
            m.start()
            self.addCleanup(m.stop)
        self.setup_manager()

    def setup_manager(self, cfg=None):
        if cfg:
            write(self.target, cfg)
        self.m = Manager(self.state, self.target)
        self.form = dict(FORM, **trial6.CASE)
        self.form.update(
            share=True, mainModel="fixture", supervisorModel="fixture", target=self.m.target["fingerprint"]
        )

    def start(self, **extra):
        self.m.start(dict(self.form, paced=False) | extra, None)

    def drain(self):
        for i in range(26):
            if not self.m.step():
                return self.m.view()["project"]
        self.fail("unexpected dispatch")

    def execute(self, s):
        return self.m.control(s["id"], "execute", s["ticket"]["id"], s["ticket"]["proposal"])["project"]

    def test_real_file_review_gate_replay_and_confirmation(self):
        self.start()
        s = self.drain()
        self.assertEqual(
            [r["phase"] for r in s["receipts"]], ["GOAL", "READY"] + ["PLAN", "ACK", "WORK", "REVIEW"] * 2
        )
        self.assertIn("+++ b/manifest.json", s["preview"])
        self.assertEqual(self.file.read_bytes(), self.orig)
        for action in ("execute", "accept", "approve"):
            with self.assertRaises(ValueError):
                self.m.control(s["id"], action, s["ticket"]["id"], "wrong")
        self.assertNotIn(str(self.root), str(s) + str(self.agent.prompts))
        f = self.execute(s)
        self.assertEqual(f["ticket"]["kind"], "final")
        self.assertEqual(self.file.read_bytes(), f["draft"].encode())
        self.assertEqual(sha(self.file.read_bytes()), f["result"]["receipt"]["resultSha"])
        self.assertEqual(targets6.git(self.repo, "diff", "--name-only"), b"manifest.json\n")
        self.assertFalse(targets6.git(self.repo, "diff", "--cached", "--name-only"))
        self.m = Manager(self.state, self.target)
        with self.assertRaises(ValueError):
            self.execute(s)
        with self.assertRaises(ValueError):
            self.m.control(s["id"], "feedback", f["ticket"]["id"], "run again")
        self.m.control(s["id"], "accept", f["ticket"]["id"])
        self.assertEqual(self.drain()["status"], "DONE")

    def test_scoped_consent_and_minimum_budget(self):
        for bad in (dict(share=False), dict(target="file"), dict(maxCalls=9), dict(paced=True, maxCalls=10)):
            with self.assertRaises(ValueError):
                self.start(**bad)
        self.assertFalse(self.agent.prompts)
        self.assertFalse(list(self.state.iterdir()))

    def test_unsafe_path_and_wrong_branch(self):
        cfg = trial6.read(self.target)
        for change in (dict(file="../manifest.json"), dict(file=".git/config"), dict(command="no")):
            with self.assertRaises(ValueError):
                self.setup_manager(cfg | change)
        self.setup_manager(cfg | dict(branch="other"))
        with self.assertRaises(ValueError):
            self.start()
        self.target.chmod(0o644)
        with self.assertRaises(ValueError):
            Manager(self.state, self.target)

    def test_no_implicit_target_or_model_widening(self):
        self.start(target="", share=False, command="anything")
        self.m.step()
        self.assertNotIn("original", self.agent.prompts[0])
        self.assertNotIn("operation", self.agent.prompts[0])
        self.assertEqual(self.file.read_bytes(), self.orig)

    def test_git_lock_blocks_start(self):
        write(self.repo / ".git" / "index.lock", b"active")
        with self.assertRaises(ValueError):
            self.start()
        self.assertFalse(self.agent.prompts)

    def test_ssh_host_file_change_blocks_before_send(self):
        cfg = ssh_target(self.root, job(self.root))
        self.setup_manager(cfg)
        self.start(criteria="检查说明")
        s = self.drain()
        write(self.root / "known_hosts", b"changed")
        with patch("targets6.invoke") as call:
            self.assertEqual(self.execute(s)["status"], "RECONCILE")
            call.assert_not_called()

    def test_dirty_repo_blocks_before_cli(self):
        write(self.repo / "untracked.txt", b"test")
        with self.assertRaises(ValueError):
            self.start()
        self.assertFalse(self.agent.prompts)

    def test_file_changed_before_approval(self):
        self.start()
        s = self.drain()
        write(self.file, b"human change")
        self.assertEqual(self.execute(s)["status"], "RECONCILE")
        self.assertEqual(self.file.read_bytes(), b"human change")

    def test_file_changed_after_write(self):
        self.start()
        f = self.execute(self.drain())
        write(self.file, b"human change")
        with self.assertRaises(ValueError):
            self.m.control(f["id"], "accept", f["ticket"]["id"])

    def test_symlink_blocks(self):
        self.start()
        s = self.drain()
        outside = self.root / "outside.json"
        self.file.rename(outside)
        self.file.symlink_to(outside)
        self.assertEqual(self.execute(s)["status"], "RECONCILE")
        self.assertEqual(outside.read_bytes(), self.orig)

    def test_revoke_before_next_turn(self):
        self.start()
        self.m.step()
        self.target.rename(self.root / "revoked")
        self.assertEqual(self.drain()["status"], "RECONCILE")
        self.assertEqual(len(self.agent.prompts), 1)

    def test_wrong_ack(self):
        self.agent.fail = "ack"
        self.start()
        s = self.drain()
        self.assertEqual((s["status"], s["calls"]), ("RECONCILE", 4))

    def renew(self, s):
        t = s["ticket"]
        return self.m.control(s["id"], "recheck", t["id"], t["proposal"])["project"]

    def test_few_seconds_left_no_longer_limits_review(self):
        self.start(interval=1)
        for i in range(9):
            self.m.step()
        due = self.m.view()["project"]["nextCheck"]
        with patch("project5.time.time", return_value=due - 3.119):
            s = self.drain()
        self.assertEqual(s["ticket"]["expiresAt"] - s["ticket"]["issuedAt"], 600)
        with patch("project5.time.time", return_value=due + 300):
            self.m = Manager(self.state, self.target)
            self.assertEqual(self.drain()["ticket"], s["ticket"])
            with self.assertRaises(ValueError):
                self.renew(s)
            self.assertEqual(self.execute(s)["ticket"]["kind"], "final")
            self.assertEqual(self.file.read_text(), s["draft"])
        self.assertEqual(len(self.agent.prompts), 10)

    def test_review_finishes_overdue_requires_goal_before_issuance(self):
        self.start(interval=1)
        for _ in range(9):
            self.m.step()
        due = self.m.view()["project"]["nextCheck"]
        agent = self.agent

        def slow(*args):
            with patch("project5.time.time", return_value=due + 5):
                value = agent(*args)
            clock.return_value = due + 5
            return value

        with patch("project5.time.time", return_value=due - 1) as clock:
            with patch("engines5.turn", side_effect=slow):
                self.m.step()
            p = self.m.view()["project"]
            self.assertEqual((p["phase"], p["status"], p["ticket"]), ("GATE", "RUNNING", None))
            s = self.drain()
        self.assertEqual([r["phase"] for r in s["receipts"][-2:]], ["REVIEW", "GOAL"])
        self.assertEqual(s["ticket"]["issuedAt"], due + 5)

    def test_approval_expiry_requires_explicit_recheck_and_fresh_consent(self):
        self.start(interval=20)
        s = self.drain()
        with patch("project5.time.time", return_value=s["ticket"]["expiresAt"]):
            with self.assertRaises(ValueError):
                self.execute(s)
            self.assertFalse(self.m.step())
            self.assertEqual(len(self.agent.prompts), 10)
            self.assertEqual(self.renew(s)["status"], "RUNNING")
            with self.assertRaises(ValueError):
                self.renew(s)
            f = self.drain()
            self.assertNotEqual(s["ticket"]["id"], f["ticket"]["id"])
            self.assertNotEqual(s["ticket"]["proposal"], f["ticket"]["proposal"])
            self.assertEqual(f["calls"], 11)
            self.assertEqual(f["receipts"][-1]["phase"], "GOAL")
            with self.assertRaises(ValueError):
                self.execute(s)
            self.assertEqual(self.file.read_bytes(), self.orig)
            self.assertEqual(self.execute(f)["ticket"]["kind"], "final")

    def test_approval_capped_by_deadline(self):
        self.start(minutes=2)
        s = self.drain()
        self.assertEqual(s["ticket"]["expiresAt"], s["deadline"])
        with patch("project5.time.time", return_value=s["deadline"]):
            self.assertEqual(self.execute(s)["ticket"]["kind"], "budget")
        self.assertEqual(self.file.read_bytes(), self.orig)

    def test_recheck_no_budget(self):
        self.start(maxCalls=10)
        s = self.drain()
        with patch("project5.time.time", return_value=s["ticket"]["expiresAt"]):
            with self.assertRaises(ValueError):
                self.renew(s)
            self.assertFalse(self.m.step())
        self.assertEqual(len(self.agent.prompts), 10)

    def test_recheck_catches_drift(self):
        self.start()
        s = self.drain()
        self.agent.fail = "drift"
        with patch("project5.time.time", return_value=s["ticket"]["expiresAt"]):
            self.renew(s)
            self.assertEqual(self.drain()["ticket"]["kind"], "drift")
            with self.assertRaises(ValueError):
                self.execute(s)
        self.assertEqual(self.file.read_bytes(), self.orig)

    def test_recheck_revoked_target_blocks_before_cli(self):
        self.start()
        s = self.drain()
        self.target.rename(self.root / "revoked")
        with patch("project5.time.time", return_value=s["ticket"]["expiresAt"]):
            self.renew(s)
            self.assertEqual(self.drain()["status"], "RECONCILE")
        self.assertEqual(len(self.agent.prompts), 10)

    def test_operator_cannot_change_ticket_length_or_issue_time(self):
        self.start(approvalSeconds=50000)
        s = self.drain()
        t = s["ticket"]
        self.assertEqual(s["config"]["approvalSeconds"], 600)
        with patch("project5.time.time", return_value=t["issuedAt"] - 2):
            with self.assertRaisesRegex(ValueError, "时钟"):
                self.execute(s)
        self.m.projects[s["id"]]["ticket"]["expiresAt"] += 60
        with self.assertRaisesRegex(ValueError, "时钟"):
            self.execute(s)
        self.assertEqual(self.file.read_bytes(), self.orig)

    def test_restart_does_not_revive_expired_approval(self):
        self.start()
        s = self.drain()
        with patch("project5.time.time", return_value=s["ticket"]["expiresAt"] + 10):
            self.m = Manager(self.state, self.target)
            for _ in range(3):
                self.assertEqual(self.drain()["ticket"], s["ticket"])
            with self.assertRaisesRegex(ValueError, "已过期"):
                self.execute(s)
            self.assertEqual(self.file.read_bytes(), self.orig)
            self.assertEqual(len(self.agent.prompts), 10)

    def test_recheck_concurrent_clicks_start_one_request(self):
        self.start()
        s = self.drain()
        barrier = threading.Barrier(2)
        results = []

        def submit():
            barrier.wait(timeout=2)
            try:
                results.append(self.renew(s)["status"])
            except ValueError:
                results.append("rejected")

        with patch("project5.time.time", return_value=s["ticket"]["expiresAt"] + 4):
            ts = [threading.Thread(target=submit) for _ in range(2)]
            for t in ts:
                t.start()
            for t in ts:
                t.join(timeout=3)
            self.assertCountEqual(results, ["RUNNING", "rejected"])
            f = self.drain()
            self.assertEqual(f["calls"], 11)
            self.assertEqual(f["ticket"]["kind"], "execute")
        self.assertEqual(self.file.read_bytes(), self.orig)

    def test_expired_local_job_does_not_reserve_or_start(self):
        cfg = job(self.root)
        self.setup_manager(cfg)
        self.start(criteria="复核说明")
        s = self.drain()
        with patch("project5.time.time", return_value=s["ticket"]["expiresAt"] + 1):
            with self.assertRaisesRegex(ValueError, "已过期"):
                self.execute(s)
            self.assertFalse(list(self.state.glob("claim-*")))
            self.assertFalse(list((self.root / "output").iterdir()))

    def test_late_ssh_approval_rechecks_binding(self):
        cfg = ssh_target(self.root, job(self.root))
        self.setup_manager(cfg)
        self.start(criteria="检查说明", interval=1)
        s = self.drain()
        write(self.root / "known_hosts", b"different")
        with (
            patch("project5.time.time", return_value=s["nextCheck"] + 30),
            patch("targets6.invoke") as invoke,
        ):
            self.assertEqual(self.execute(s)["status"], "RECONCILE")
            invoke.assert_not_called()
        self.assertEqual(len(self.agent.prompts), 6)

    def test_browser_ticket_renders_expiry_and_renewal(self):
        self.start(interval=1)
        s = self.drain()
        srv = launch.serve(self.m)
        self.addCleanup(srv.server_close)
        self.addCleanup(srv.shutdown)
        threading.Thread(target=srv.serve_forever, daemon=True).start()
        self.m.run()
        self.addCleanup(self.m.close)
        with sync_playwright() as pw:
            browser = pw.chromium.launch()
            page = browser.new_page(viewport=dict(width=375, height=812))
            page.set_default_timeout(8000)
            with patch("project5.time.time", return_value=s["ticket"]["issuedAt"] + 125) as clock:
                page.goto("http://" + srv.host + "/#" + srv.key)
                expect(page.locator("#remaining")).to_contain_text("审批剩余 7:")
                expect(page.locator("#execute")).to_be_enabled()
                expect(page.locator("#recheck")).to_be_hidden()
                self.assertEqual(page.evaluate("document.documentElement.scrollWidth"), 375)
                clock.return_value = s["ticket"]["expiresAt"] + 3
                expect(page.locator("#remaining")).to_contain_text("已过期")
                expect(page.locator("#execute")).to_be_disabled()
                self.assertEqual(len(self.agent.prompts), 10)
                page.once("dialog", lambda d: d.dismiss())
                page.click("#recheck")
                self.assertEqual(len(self.agent.prompts), 10)
                page.once("dialog", lambda d: d.accept())
                page.click("#recheck")
                expect(page.locator("#remaining")).to_contain_text("审批剩余", timeout=7500)
                expect(page.locator("#execute")).to_be_enabled()
                expect(page.locator("#recheck")).to_be_hidden()
                self.assertEqual(len(self.agent.prompts), 11)
                self.assertEqual(self.file.read_bytes(), self.orig)
            browser.close()

    def test_pause_blocks_timed_check_then_drift_stops(self):
        self.start(paced=True)
        s = self.drain()
        self.m.control(s["id"], "pause")
        with patch("project5.time.time", return_value=s["nextCheck"] + 1):
            self.assertFalse(self.m.step())
            self.m.control(s["id"], "resume")
            self.agent.fail = "drift"
            f = self.drain()
            self.assertEqual((f["ticket"]["kind"], f["calls"]), ("drift", 7))
            self.assertEqual(self.file.read_bytes(), self.orig)

    def test_crash_claim_recovery(self):
        self.start()
        s = self.drain()
        with patch("targets6.execute", side_effect=KeyboardInterrupt):
            with self.assertRaises(KeyboardInterrupt):
                self.execute(s)
        self.m = Manager(self.state, self.target)
        self.assertEqual(self.drain()["status"], "RECONCILE")
        with self.assertRaises(ValueError):
            self.execute(s)

    def test_python_syntax_and_no_execution(self):
        f = self.repo / "sample.py"
        write(f, b"pass\n")
        targets6.git(self.repo, "add", "sample.py")
        targets6.git(
            self.repo,
            "-c",
            "user.name=Fixture",
            "-c",
            "user.email=fixture@example.invalid",
            "commit",
            "-qm",
            "example",
        )
        self.setup_manager(
            trial6.read(self.target)
            | dict(
                file="sample.py",
                fileSha=sha(f.read_bytes()),
                head=targets6.git(self.repo, "rev-parse", "HEAD").decode().strip(),
            )
        )
        self.agent.fail = "syntax"
        self.start(criteria="Python")
        s = self.drain()
        self.assertEqual(s["ticket"]["kind"], "question")
        self.assertEqual(f.read_text(), "pass\n")
        self.agent.fail = None
        self.m.control(s["id"], "feedback", s["ticket"]["id"], "检查缩进")
        result = self.execute(self.drain())
        self.assertEqual(result["ticket"]["kind"], "final")
        self.assertEqual(f.read_text(), result["draft"])
        self.assertTrue(f.read_text().startswith("\n#"))

    def timed_candidate(self):
        self.start(paced=True)
        s = self.drain()
        self.assertEqual(s["calls"], 6)
        self.assertTrue(s["waitingForCheck"])
        with patch("project5.time.time", return_value=s["nextCheck"] + 1):
            return self.drain()

    def test_scored_trial_and_tampered_record(self):
        s = self.timed_candidate()
        self.assertEqual(s["calls"], 11)
        report = trial6.score(self.root)
        self.assertEqual(report, s["assessment"])
        self.assertEqual(
            (report["fixture"], report["payment"], report["unattendedS5"]),
            ("MATCH", "NOT_ASSESSED", "NOT_ASSESSED"),
        )
        f = next(self.state.glob("job-*/turn-04.json"))
        write(f, trial6.read(f) | dict(reply="fake"))
        with self.assertRaises(ValueError):
            trial6.score(self.root)

    def test_trial_late_approval_does_not_buy_more_turns(self):
        s = self.timed_candidate()
        with patch("project5.time.time", return_value=s["ticket"]["expiresAt"]):
            with self.assertRaises(ValueError):
                self.execute(s)
            with self.assertRaises(ValueError):
                self.renew(s)
            self.assertFalse(self.m.step())
        self.assertEqual(len(self.agent.prompts), 11)
        self.assertEqual(self.file.read_bytes(), self.orig)

    def test_trial_approve_within_window_after_goal_cycle(self):
        s = self.timed_candidate()
        with patch("project5.time.time", return_value=s["nextCheck"] + 90):
            self.assertEqual(self.execute(s)["ticket"]["kind"], "final")
        self.assertEqual(len(self.agent.prompts), 11)

    def test_trial_changed_template_before_cli(self):
        with self.assertRaises(ValueError):
            self.start(paced=True, goal="other")
        self.assertFalse(self.agent.prompts)

    def test_tamper_after_scoring_blocks_execution(self):
        s = self.timed_candidate()
        f = next(self.state.glob("job-*/turn-02.json"))
        write(f, trial6.read(f) | dict(reply="changed"))
        with self.assertRaises(ValueError):
            self.execute(s)
        self.assertEqual(self.file.read_bytes(), self.orig)

    def test_false_model_pass_not_a_match(self):
        self.agent.fail = "wrong"
        s = self.timed_candidate()
        self.assertEqual(s["assessment"]["fixture"], "MISMATCH")
        with self.assertRaises(ValueError):
            self.execute(s)
        self.assertEqual(self.file.read_bytes(), self.orig)
        self.assertEqual(trial6.score(self.root)["acceptedMilestonesCorrect"], [True, False])

    def test_intervention_excluded(self):
        self.start(paced=True)
        s = self.drain()
        self.m.control(s["id"], "pause")
        self.m.control(s["id"], "resume")
        with patch("project5.time.time", return_value=s["nextCheck"] + 1):
            self.drain()
        with self.assertRaises(ValueError):
            trial6.score(self.root)

    def test_job_and_repeated_slot(self):
        cfg = job(self.root)
        self.setup_manager(cfg)
        self.start(criteria="检查说明")
        s = self.drain()
        self.assertFalse(list((self.root / "output").iterdir()))
        with patch.dict(os.environ, PRIVATE_TEST="not forwarded"):
            f = self.execute(s)
        result = self.root / "output" / cfg["slot"] / "result.json"
        self.assertEqual(f["result"]["receipt"]["resultSha"], sha(result.read_bytes()))
        self.m.control(s["id"], "accept", f["ticket"]["id"])
        with self.assertRaises(ValueError):
            self.m.start(self.form, s["id"])
        import job6

        with self.assertRaises(FileExistsError):
            job6.run(cfg["recipe"], trial6.read(result.with_name("request.json")))

    def test_job_changed_script(self):
        cfg = job(self.root)
        self.setup_manager(cfg)
        self.start(criteria="检查说明")
        s = self.drain()
        write(self.root / "run.py", b"pass")
        self.assertEqual(self.execute(s)["status"], "RECONCILE")
        self.assertFalse(list((self.root / "output").iterdir()))

    def test_job_failed_verification(self):
        self.setup_manager(job(self.root, b"raise SystemExit(7)"))
        self.start(criteria="检查说明")
        f = self.execute(self.drain())
        self.assertEqual(f["status"], "RECONCILE")
        self.assertFalse(f.get("result"))

    def test_ssh_lost_reply_and_no_text_on_wire(self):
        cfg = ssh_target(self.root, job(self.root))
        self.setup_manager(cfg)
        self.start(criteria="检查说明")
        s = self.drain()
        with patch("targets6.invoke", side_effect=TimeoutError) as proc:
            f = self.execute(s)
            self.assertEqual(f["status"], "RECONCILE")
            argv, cwd, env, body, *_ = proc.call_args.args
            self.assertEqual(argv[-3:], ["--", "loopback", "osas-job6"])
            self.assertEqual(set(json.loads(body)), {"slot", "recipeSha", "ticket", "deadline"})
            self.assertNotIn("ssh_config", str(s))
            self.assertNotIn("loopback", str(self.agent.prompts))
            self.m.control(s["id"], "stop")
            with self.assertRaises(ValueError):
                self.m.start(self.form, s["id"])
            self.assertEqual(proc.call_count, 1)

    def test_ssh_unexpected_receipt(self):
        cfg = ssh_target(self.root, job(self.root))
        self.setup_manager(cfg)
        self.start(criteria="检查说明")

        def wrong(argv, cwd, env, body, *args):
            return trial6.encode(json.loads(body) | dict(verified=True, ticket="0" * 64, resultSha="1" * 64))

        with patch("targets6.invoke", side_effect=wrong):
            self.assertEqual(self.execute(self.drain())["status"], "RECONCILE")

    def test_forbid_ssh_commands(self):
        cfg = ssh_target(self.root, job(self.root))
        path = Path(cfg["sshConfig"])
        write(path, path.read_bytes() + b" ProxyCommand false\n")
        with self.assertRaises(ValueError):
            self.setup_manager(cfg | dict(sshConfigSha=sha(path.read_bytes())))

    def test_browser_repo(self):
        srv = launch.serve(self.m)
        self.addCleanup(srv.server_close)
        self.addCleanup(srv.shutdown)
        threading.Thread(target=srv.serve_forever, daemon=True).start()
        self.m.run()
        self.addCleanup(self.m.close)
        with sync_playwright() as pw:
            b = pw.chromium.launch()
            p = b.new_page(viewport=dict(width=1360, height=965))
            p.set_default_timeout(8000)
            p.goto("http://" + srv.host + "/#" + srv.key)
            expect(p.locator("#health")).to_have_text("本机已连接")
            p.select_option("[name=target]", self.form["target"])
            p.click("#trial")
            p.uncheck("[name=paced]")
            p.uncheck("[name=strict]")  # Legacy protocol remains selectable outside Worktree.
            p.check("[name=consent]")
            expect(p.locator("#start")).to_be_disabled()
            p.check("[name=share]")
            p.check("[name=consent]")
            p.click("#start")
            expect(p.locator("#execute")).to_be_visible(timeout=9000)
            expect(p.locator("#preview")).to_contain_text("+++ b/manifest.json")
            self.assertEqual(self.file.read_bytes(), self.orig)
            p.set_viewport_size(dict(width=375, height=812))
            self.assertEqual(p.evaluate("document.documentElement.scrollWidth"), 375)
            p.once("dialog", lambda d: d.dismiss())
            p.click("#execute")
            self.assertEqual(self.file.read_bytes(), self.orig)
            p.once("dialog", lambda d: d.accept())
            p.click("#execute")
            expect(p.locator("#accept")).to_be_visible()
            expect(p.locator("#feedback")).to_be_hidden()
            p.click("#accept")
            expect(p.locator("#badge")).to_have_text("已交付")
            b.close()
