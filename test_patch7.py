"""Alpha 7 tests. Local disposable repositories and synthetic role replies only."""

from copy import deepcopy
import json
import os
from pathlib import Path
import subprocess
import sys
import tempfile
import threading
import unittest
from unittest.mock import patch

from playwright.sync_api import sync_playwright, expect

import launch
from job6 import sha
import patch7
import prepare7
from project5 import Manager
from targets6 import git, load, public
from test_project5 import FORM, ALL
from test_targets6 import Agent, write


ORIGINAL = {
    "notes/guide.md": "# Guide\n旧版\n",
    "src/key.py": "def key():\n    return 1\n",
    "values.json": '{"key":1}\n',
}
DRAFT = {
    **ORIGINAL,
    "src/key.py": "def key():\n    return 2\n",
    "notes/guide.md": "# Guide\n新版 <strong>二</strong>",
}
QUOTES = {"src/key.py": "return 2", "notes/guide.md": "新版"}


def manifest(data):
    return {k: sha(v.encode()) for k, v in data.items()}


class TestPatchModule(unittest.TestCase):
    def test_manifest(self):
        files = manifest(ORIGINAL)
        self.assertEqual(patch7.validate_manifest(files), sorted(ORIGINAL))
        self.assertEqual(patch7.check_snapshot(files, ORIGINAL), sorted(ORIGINAL))
        for bad in (
            None,
            {},
            [],
            {"only.py": "a" * 64},
            dict.fromkeys(["a.py", "b.py", "c.py", "d.py", "e.py"], "0" * 64),
            files | {"SRC/key.py": "0" * 64},
            files | {"src/key.py/sub.txt": "a" * 64},
            files | {"SRC/key.py/f.txt": "0" * 64},
            {"a.txt": "f" * 64, "b.txt": True},
            {"a.txt": "f" * 64, "b.txt": "F" * 64},
        ):
            with self.subTest(bad=bad), self.assertRaises(ValueError):
                patch7.validate_manifest(bad)
        for name in [
            "",
            "A" * 240 + ".py",
            "../x.py",
            "a//x.py",
            "s/../a.py",
            "/tmp/a.md",
            "X:\\a.py",
            ".git/x.py",
            "nested/.env.txt",
            "file",
            "x.bin",
            "-o.py",
            "a.py\n",
            42,
        ]:
            with self.subTest(path=name), self.assertRaises(ValueError):
                patch7.validate_manifest({"safe.py": "0" * 64, name: "0" * 64})

    def test_snapshot_and_candidate(self):
        files = manifest(ORIGINAL)
        for bad in [
            None,
            {},
            [],
            {"src/key.py": "bad"},
            ORIGINAL | {"more.md": "extra"},
            ORIGINAL | {"src/key.py": "changed\n"},
        ]:
            with self.assertRaises(ValueError):
                patch7.check_snapshot(files, bad)
        for bad in [
            None,
            {},
            ORIGINAL,
            {"new.py": "a"},
            DRAFT | {"extra.js": "a"},
            DRAFT | {"src/key.py": True},
            DRAFT | {"src/key.py": "x\r\n"},
            DRAFT | {"src/key.py": "\u202etest"},
            DRAFT | {"src/key.py": "a" * 23999},
        ]:
            with self.assertRaises(ValueError):
                patch7.build_patch(files, ORIGINAL, bad)
        exact = {"a.txt": "字" * 12000, "b.txt": "文" * 12000}
        self.assertEqual(patch7.check_snapshot(manifest(exact), exact), ["a.txt", "b.txt"])
        large = exact | {"a.txt": "字" * 12001}
        with self.assertRaises(ValueError):
            patch7.check_snapshot(manifest(large), large)

    def test_diff_counts_and_no_newline(self):
        old = {"z.txt": "x\n", "a.md": "-- header\nkeep\nlast"}
        new = {"a.md": "++ header\nkeep\nlast2\n", "z.txt": "x\n"}
        before = deepcopy([old, new])
        result = patch7.build_patch(manifest(old), old, new)
        self.assertEqual(set(result), {"patch", "patchSha", "changes"})
        self.assertEqual(result["patchSha"], sha(result["patch"].encode()))
        self.assertEqual(
            result["changes"],
            [
                dict(
                    path="a.md",
                    beforeSha=manifest(old)["a.md"],
                    afterSha=manifest(new)["a.md"],
                    additions=2,
                    deletions=2,
                )
            ],
        )
        self.assertIn("\\ No newline at end of file\n", result["patch"])
        self.assertNotIn("b/z.txt", result["patch"])
        self.assertEqual([old, new], before)
        flipped = {**new, "z.txt": "z"}
        self.assertEqual(
            patch7.build_patch(manifest(old), old, flipped),
            patch7.build_patch(
                manifest(old), dict(reversed(list(old.items()))), dict(reversed(list(flipped.items())))
            ),
        )

    def test_evidence(self):
        args = (manifest(ORIGINAL), ORIGINAL, DRAFT)
        self.assertIsNone(patch7.check_review(*args, QUOTES))
        for bad in [
            None,
            True,
            {},
            QUOTES | {"values.json": "key"},
            QUOTES | {"src/key.py": "新版"},
            QUOTES | {"src/key.py": " return 2 "},
            QUOTES | {"src/key.py": "   "},
            QUOTES | {"src/key.py": "a/src/key.py"},
            QUOTES | {"src/key.py": 2},
        ]:
            with self.assertRaises(ValueError):
                patch7.check_review(*args, bad)
        with self.assertRaises(ValueError):
            patch7.check_review(
                args[0], ORIGINAL, DRAFT | {"src/key.py": "A" * 600}, QUOTES | {"src/key.py": "A" * 501}
            )


class PatchAgent(Agent):
    def __init__(self):
        super().__init__()
        self.draft = DRAFT
        self.evidence = QUOTES
        self.revise = False

    def __call__(self, folder, engine, model, sid, prompt, timeout, cancel):
        c = json.loads(prompt.split("\n")[1])
        phase = c["phase"]
        assert c["operation"]["kind"] == "patch" and c["operation"]["paths"] == sorted(ORIGINAL)
        if phase not in ("WORK", "REVIEW") or "当前的根本目标是什么？" in prompt:
            return super().__call__(folder, engine, model, sid, prompt, timeout, cancel)
        assert sid == self.ids[folder.name]
        self.prompts.append(prompt)
        if phase == "WORK":
            assert c["original"] == ORIGINAL
            answer = {"draft": self.draft}
        else:
            answer = {
                "checks": {
                    k: dict(verdict="REVISE" if self.revise else "PASS", quote="return 2", reason="核对候选")
                    for k in c["reviewKeys"]
                }
            }
            if self.evidence is not None:
                answer["evidence"] = self.evidence
        return sid, json.dumps(dict(tag=prompt.rsplit('"tag":"', 1)[1].split('"')[0], **answer))


class TestPatchProject(unittest.TestCase):
    def setUp(self):
        mask = os.umask(0o077)
        self.addCleanup(os.umask, mask)
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.base = Path(tmp.name).resolve()
        self.repo = self.base / "repo"
        self.repo.mkdir(mode=0o700)
        git(self.repo, "init", "-q", "--template=", "-b", "codex/patch-test")
        for name, body in ORIGINAL.items():
            f = self.repo / name
            f.parent.mkdir(exist_ok=True)
            write(f, body.encode())
        git(self.repo, "add", "--", ".")
        git(
            self.repo,
            "-c",
            "user.name=Test",
            "-c",
            "user.email=test@example.invalid",
            "commit",
            "-qm",
            "initial",
        )
        self.out = self.base / "review"
        self.target = self.out / "target.json"
        self.state = self.out / "state"
        public_target = prepare7.prepare(self.repo, self.out, list(ORIGINAL))
        self.state.mkdir(mode=0o700)
        self.assertEqual(public_target, public(load(self.target, self.state)))
        self.manager = Manager(self.state, self.target)
        self.agent = PatchAgent()
        self.form = FORM | dict(
            name="多文件审阅",
            criteria="更新版本与使用说明",
            target=public_target["fingerprint"],
            share=True,
            interval=1,
        )
        for m in (
            patch("engines5.turn", side_effect=self.agent),
            patch("engines5.installed", return_value=ALL),
        ):
            m.start()
            self.addCleanup(m.stop)

    def start(self, **kwargs):
        self.manager.start(self.form | kwargs, None)
        return self.drain()

    def drain(self):
        for _ in range(32):
            if not self.manager.step():
                return self.manager.view()["project"]
        self.fail("unexpected loop")

    def export(self, s):
        return self.manager.control(s["id"], "execute", s["ticket"]["id"], s["ticket"]["proposal"])["project"]

    def check_files(self):
        self.assertFalse(git(self.repo, "status", "--porcelain"))
        for k, text in ORIGINAL.items():
            self.assertEqual((self.repo / k).read_bytes(), text.encode())

    def test_prepare_refuses_overwrite_and_invalid_paths(self):
        with self.assertRaises(ValueError):
            prepare7.prepare(self.repo, self.out, list(ORIGINAL))
        for out, files in [
            (self.repo / "here", list(ORIGINAL)),
            (self.base / "out", ["../oops.py", "values.json"]),
            (self.base / "out", ["src/key.py", "src/key.py", "values.json"]),
        ]:
            with self.assertRaises(ValueError):
                prepare7.prepare(self.repo, out, files)
            self.assertFalse(out.exists())
        self.check_files()

    def test_prepare_cli(self):
        p = subprocess.run(
            [
                sys.executable,
                "-B",
                str(Path(__file__).with_name("prepare7.py")),
                "--repo",
                str(self.repo),
                "--out",
                str(self.base / "second"),
                *ORIGINAL,
            ],
            capture_output=True,
            check=True,
        )
        self.assertIn(b"launch.py", p.stdout)
        self.assertFalse(self.agent.prompts)
        self.assertEqual((self.base / "second/target.json").read_bytes(), self.target.read_bytes())

    def test_export_replay_and_readback(self):
        s = self.start()
        self.assertEqual(s["ticket"]["kind"], "execute")
        self.assertNotIn(str(self.repo), str(s) + str(self.agent.prompts))
        self.assertEqual(s["evidence"], QUOTES)
        dest = self.manager.folder(s) / "review.patch"
        self.assertFalse(dest.exists())
        with self.assertRaises(ValueError):
            self.manager.control(s["id"], "execute", s["ticket"]["id"], "changed")
        self.assertFalse(dest.exists())
        f = self.export(s)
        self.assertEqual(f["ticket"]["kind"], "final")
        self.check_files()
        self.assertEqual(dest.read_bytes(), s["preview"].encode())
        self.assertEqual(sha(dest.read_bytes()), f["result"]["receipt"]["resultSha"])
        self.assertFalse(f["result"]["receipt"]["applied"])
        self.assertEqual(f["result"]["receipt"]["changedFiles"], 2)
        self.manager = Manager(self.state, self.target)
        with self.assertRaises(ValueError):
            self.export(s)
        self.manager.control(f["id"], "accept", f["ticket"]["id"])
        self.check_files()
        # Only the external test applies a patch, in this separate disposable repo.
        copy = self.base / "witness"
        copy.mkdir()
        git(copy, "init", "-q", "--template=")
        for name, body in ORIGINAL.items():
            path = copy / name
            path.parent.mkdir(exist_ok=True)
            write(path, body.encode())
        git(copy, "apply", "--check", "-", input_bytes=dest.read_bytes())
        git(copy, "apply", "-", input_bytes=dest.read_bytes())
        for name, body in DRAFT.items():
            self.assertEqual((copy / name).read_bytes(), body.encode())

    def test_candidate_extra_path_or_invalid_syntax(self):
        self.agent.draft = DRAFT | {"outside.md": "x"}
        self.assertEqual(self.start()["status"], "RECONCILE")
        self.check_files()

    def test_missing_original(self):
        self.agent.draft = {"src/key.py": DRAFT["src/key.py"]}
        self.assertEqual(self.start()["status"], "RECONCILE")
        self.check_files()

    def test_invalid_syntax(self):
        self.agent.draft = DRAFT | {"src/key.py": "def broken:"}
        self.assertEqual(self.start()["status"], "RECONCILE")

    def test_missing_or_wrong_review(self):
        self.agent.evidence = None
        self.assertEqual(self.start()["status"], "RECONCILE")

    def test_cross_file_quote_rejected(self):
        self.agent.evidence = QUOTES | {"src/key.py": "新版"}
        self.assertEqual(self.start()["status"], "RECONCILE")

    def test_revision_loop(self):
        self.agent.revise = True
        self.agent.evidence = None
        self.manager.start(self.form, None)
        for _ in range(6):
            self.manager.step()
        self.agent.revise = False
        self.agent.evidence = QUOTES
        self.agent.draft = DRAFT | {"src/key.py": "def key():\n    return 2  # v2\n"}
        s = self.drain()
        self.assertEqual(s["calls"], 10)
        self.assertEqual(s["ticket"]["kind"], "execute")
        self.check_files()

    def test_unchanged_context_change_blocks(self):
        s = self.start()
        write(self.repo / "values.json", b"{}")
        f = self.export(s)
        self.assertEqual(f["status"], "RECONCILE")
        self.assertFalse((self.manager.folder(s) / "review.patch").exists())

    def test_receipt_mismatch(self):
        f = self.export(self.start())
        write(self.manager.folder(f) / "review.patch", b"stale")
        with self.assertRaises(ValueError):
            self.manager.control(f["id"], "accept", f["ticket"]["id"])
        self.check_files()

    def test_no_overwrite_existing_patch(self):
        s = self.start()
        dest = self.manager.folder(s) / "review.patch"
        write(dest, b"existing")
        self.assertEqual(self.export(s)["status"], "RECONCILE")
        self.assertEqual(dest.read_bytes(), b"existing")

    def test_patch_scope_rejects_duplicate_keys_before_send(self):
        data = self.target.read_text().replace('"files": {', '"files": {"values.json":"bad",')
        write(self.target, data.encode())
        with self.assertRaises(ValueError):
            self.start()
        self.assertFalse(self.agent.prompts)

    def test_expired_patch_recheck_or_drift_never_exports(self):
        s = self.start()
        t = s["ticket"]
        self.agent.fail = "drift"
        with patch("project5.time.time", return_value=t["expiresAt"] + 1):
            with self.assertRaises(ValueError):
                self.export(s)
            self.manager.control(s["id"], "recheck", t["id"], t["proposal"])
            self.assertEqual(self.drain()["ticket"]["kind"], "drift")
            with self.assertRaises(ValueError):
                self.export(s)
        self.assertFalse((self.manager.folder(s) / "review.patch").exists())
        self.check_files()

    def test_bind_symlink_and_hardlink(self):
        other = self.base / "src_copy.py"
        path = self.repo / "src/key.py"
        os.link(path, other)
        with self.assertRaises(ValueError):
            self.start()
        path.rename(self.base / "original.py")
        path.symlink_to(other)
        with self.assertRaises(ValueError):
            self.start()
        self.assertFalse(self.agent.prompts)

    def test_patch_budget_stops_without_export(self):
        self.agent.revise = True
        self.agent.evidence = None
        s = self.start(maxCalls=6)
        self.assertEqual(s["ticket"]["kind"], "budget")
        self.assertFalse((self.manager.folder(s) / "review.patch").exists())

    def test_git_apply_check_failure(self):
        s = self.start()
        before = self.manager.folder(s) / "review.patch"

        def fail(root, *args, **kwargs):
            if args[0] == "apply":
                self.assertIn("--check", args)
                raise subprocess.CalledProcessError(1, ("git", "apply", "--check"))
            return git(root, *args, **kwargs)

        with patch("targets6.git", side_effect=fail):
            self.assertEqual(self.export(s)["status"], "RECONCILE")
        self.assertFalse(before.exists())
        self.check_files()

    def test_multiple_ac_requires_new_evidence_and_rechecks_all(self):
        self.manager.start(self.form | dict(criteria="代码\n文档"), None)
        self.agent.draft = ORIGINAL | {"src/key.py": DRAFT["src/key.py"]}
        self.agent.evidence = {"src/key.py": "return 2"}
        for _ in range(6):
            self.manager.step()
        self.agent.draft = DRAFT
        f = self.drain()
        self.assertEqual(f["status"], "RECONCILE")
        self.assertFalse(f.get("evidence"))
        self.assertFalse(f.get("ticket"))
        self.check_files()

    def test_browser_export(self):
        srv = launch.serve(self.manager)
        self.addCleanup(srv.server_close)
        self.addCleanup(srv.shutdown)
        threading.Thread(target=srv.serve_forever, daemon=True).start()
        self.manager.run()
        self.addCleanup(self.manager.close)
        with sync_playwright() as pw:
            b = pw.chromium.launch()
            p = b.new_page(viewport=dict(width=1310, height=920))
            p.set_default_timeout(9000)
            p.goto("http://" + srv.host + "/#" + srv.key)
            expect(p.locator("#health")).to_have_text("本机已连接")
            p.select_option("[name=target]", self.form["target"])
            expect(p.locator("#scope")).to_contain_text("values.json")
            p.fill("[name=name]", self.form["name"])
            p.fill("[name=goal]", "更新代码和手册，保留配置。")
            p.fill("[name=criteria]", self.form["criteria"])
            p.select_option("[name=authority]", "auto")
            p.uncheck("[name=strict]")  # Legacy protocol remains selectable outside Worktree.
            p.check("[name=consent]")
            expect(p.locator("#start")).to_be_disabled()
            p.check("[name=share]")
            p.check("[name=consent]")
            p.click("#start")
            expect(p.locator("#execute")).to_have_text("批准并导出补丁", timeout=10000)
            expect(p.locator("#download")).to_be_disabled()
            expect(p.locator("#patchSummary .patchRow")).to_have_count(2)
            expect(p.locator("#preview")).to_contain_text("+++ b/src/key.py")
            p.select_option("#fileSelect", "notes/guide.md")
            expect(p.locator("#draft")).to_contain_text("<strong>二</strong>")
            self.assertEqual(p.locator("#draft strong").count(), 0)
            p.set_viewport_size(dict(width=375, height=812))
            self.assertEqual(p.evaluate("document.documentElement.scrollWidth"), 375)
            p.once("dialog", lambda d: d.accept())
            p.click("#execute")
            expect(p.locator("#download")).to_be_enabled()
            expect(p.locator("#result")).to_contain_text("未应用")
            with p.expect_download() as capture:
                p.click("#download")
            self.assertTrue(capture.value.suggested_filename.endswith(".patch"))
            self.assertEqual(
                capture.value.path().read_bytes(), next(self.state.glob("job-*/review.patch")).read_bytes()
            )
            p.click("#accept")
            expect(p.locator("#badge")).to_have_text("已交付")
            b.close()
        self.check_files()
