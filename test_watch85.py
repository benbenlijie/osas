"""OSAS 8.5: test_watch85.py"""

import unittest
from copy import deepcopy
from unittest.mock import patch

import continuity85 as continuity
from watch85 import classify


class ResumeTests(unittest.TestCase):
    def setUp(self):
        self.s = dict(
            id="job", status="RUNNING", phase="PLAN", created=100, deadline=700,
            config=dict(continuous=True, treeWrite=True, authority="auto", minutes=10,
                        main="codex", supervisor="codex", maxCalls=20),
            sessions=dict(main="m", supervisor="s"), routeSeal="scope",
            run85=dict(handoffs=[], stalls={}, revisions={}), receipts=[], review={},
        )
        self.run = self.s["run85"]
        for obj, name, value in ((continuity, "next_order", "next"),
                                 (continuity.sup, "scope", "scope"),
                                 (continuity.sup, "roadmap", {"nextAC": "next"}),
                                 (continuity.recovery84, "planning_ac", None)):
            mock = patch.object(obj, name, return_value=value)
            mock.start()
            self.addCleanup(mock.stop)
        self.handoff("one", 110)

    def handoff(self, order, at):
        s = self.s
        assignment = dict(id=order, order=dict(ac=order))
        draft = {"version": order}
        sha = continuity.digest(draft)
        calls = len(s["receipts"]) + 1
        s.update(assignment=assignment, assignmentSeal=continuity.digest(assignment),
                 ackId=order, calls=calls, draft=draft, reviewSha=sha,
                 testReceipt=dict(status="PASS", draftSha=sha))
        s["receipts"].append(dict(phase="REVIEW", end=at, role="supervisor",
                                  session="s", tag=f"job-{calls}"))
        s["review"][order] = dict(verdict="PASS")
        continuity.on_review(s, False, at)

    def assertRejected(self, now):
        before = deepcopy(self.s)
        self.assertFalse(continuity.can_resume(self.s, now))
        with self.assertRaises(ValueError):
            continuity.record_resume(self.s, now)
        self.assertEqual(self.s, before)

    def test_resume_once_per_order(self):
        self.assertEqual(continuity.summary(self.s)["resumeCount"], 0)
        expected = []
        for order, now in (("one", 110), ("two", 130)):
            if expected:
                self.handoff(order, 120)
            self.assertTrue(continuity.can_resume(self.s, now))
            continuity.record_resume(self.s, now)
            expected.append(dict(order=order, at=now, sha=self.s["reviewSha"]))
            self.assertEqual(self.run["resumeHistory"], expected)
            self.assertEqual(self.run["resumedAt"], now)
            self.assertEqual(continuity.summary(self.s)["resumeCount"], len(expected))
            self.assertRejected(now + 1)
        self.handoff("one", 140)
        self.assertRejected(150)

    def test_invalid_history(self):
        self.run["resumedAt"] = 111
        self.assertRejected(115)
        del self.run["resumedAt"]
        continuity.record_resume(self.s, 111)
        self.handoff("two", 120)
        continuity.record_resume(self.s, 121)
        self.handoff("three", 130)
        self.assertTrue(continuity.can_resume(self.s, 140))
        a, b = self.run["resumeHistory"]
        for history, resumed in (
            (None, None), ({}, None), ([None], 111), ([], 111),
            ([a], None), ([a], 112), ([a, a], 111),
            ([b, dict(a, at=122)], 122), ([dict(a, order="unknown")], 111),
            ([dict(a, sha="wrong")], 111), ([dict(a, at=109)], 109),
            ([dict(a, at=141)], 141), ([dict(a, at="111")], "111"),
            ([dict(a, at=125), b], 121),
        ):
            with self.subTest(history=history, resumed=resumed):
                self.run.update(resumeHistory=history, resumedAt=resumed)
                self.assertRejected(140)

    def test_skipped_handoff_and_safety_gates(self):
        self.handoff("two", 120)
        continuity.record_resume(self.s, 121)
        self.handoff("three", 130)
        self.assertTrue(continuity.can_resume(self.s, 140))
        self.s["pending"] = {"at": 135}
        self.assertRejected(140)
        del self.s["pending"]
        self.s["config"]["maxCalls"] = self.s["calls"] + 7
        self.assertRejected(140)


class SessionTests(unittest.TestCase):
    uuid = "12345678-abcd-4321-9876-abcdef123456"

    def check(self, state, expected):
        from sessions814 import describe

        before = deepcopy(state)
        self.assertEqual(describe(state), expected)
        self.assertEqual(state, before)

    def test_session_projection(self):
        state = dict(
            config=dict(supervisor="codex", main="claude", token="private"),
            sessions=dict(supervisor=self.uuid, main="abcdef12-3456-4789-abcd-123456789abc"),
            receipts=[dict(role="main", session="hidden"), dict(role="supervisor"),
                      dict(role="main"), dict(role="local")],
            pending=dict(role="main", phase="WORK", prompt="private"),
            draft="hidden",
        )
        self.check(state, dict(
            supervisor=dict(engine="codex", bound=True, link=f"codex://threads/{self.uuid}",
                            turns=1, pendingPhase=None),
            main=dict(engine="claude", bound=True, link=None, turns=2, pendingPhase="WORK"),
        ))

    def test_session_binding_and_links(self):
        for value, bound, link in (
            (None, False, None), ("", False, None), (42, False, None),
            (" ", True, None), ("not-a-uuid", True, None),
            ("00000000-0000-0000-0000-000000000000", True, None),
            (self.uuid.upper(), True, None), (f"codex://threads/{self.uuid}", True, None),
            (self.uuid, True, f"codex://threads/{self.uuid}"),
        ):
            with self.subTest(value=value):
                state = dict(config=dict(supervisor="codex", main="codex"),
                             sessions=dict(main=value), receipts=[], pending=None)
                self.check(state, dict(
                    supervisor=dict(engine="codex", bound=False, link=None,
                                    turns=0, pendingPhase=None),
                    main=dict(engine="codex", bound=bound, link=link,
                              turns=0, pendingPhase=None),
                ))


class WatchTests(unittest.TestCase):
    def check(self, expected, *, now=1000, age=0, alive=True, **changes):
        state = {
            "status": "RUNNING",
            "deadline": 2000,
            "calls": 4,
            "config": {"maxCalls": 5},
        }
        state.update(changes)
        args = (state, now, now - age, alive)
        before = deepcopy(args)
        with self.subTest(expected=expected, args=before):
            result = classify(*args)
            self.assertEqual(args, before)
            self.assertIsInstance(result, str)
            self.assertEqual(result, expected)

    def test_non_running_takes_priority(self):
        for status in ("PAUSED", "STOPPED", "DONE"):
            self.check(status, status=status, pending={"at": 700},
                       deadline=900, calls=5, alive=False, age=20)

    def test_pending_cutoffs(self):
        # Deadline first, request timeout first, then simultaneous expiry.
        for deadline, cutoff in ((1100, 1100), (2000, 1240), (1240, 1240)):
            for offset, expected in ((-1, "BUSY"), (0, "OVERDUE"),
                                     (1, "OVERDUE")):
                self.check(expected, now=cutoff + offset, deadline=deadline,
                           pending={"at": 1000}, calls=5, alive=False,
                           age=30, waitingForCheck=True, nextCheck=1500)

    def check_cutoff(self, expected, **state):
        from watch85 import cutoff

        before = deepcopy(state)
        self.assertEqual(cutoff(state), expected)
        self.assertEqual(state, before)
        for offset, status in ((-1, "BUSY"), (0, "OVERDUE"), (1, "OVERDUE")):
            self.check(status, now=expected + offset, calls=5, alive=False, **state)

    def test_agent_cutoffs(self):
        for role in ("main", "supervisor"):
            pending = dict(at=1000, role=role)
            for now in (1181, 1241):
                self.check("BUSY", now=now, pending=pending, deadline=5000)
            for config, deadline, expected in (
                ({}, 5000, 2800),
                ({"requestMinutes": 10}, 5000, 1600),
                ({"requestMinutes": 1}, 5000, 1060),
                ({"requestMinutes": 1440}, 90000, 87400),
                ({"requestMinutes": 10}, 1200, 1200),
            ):
                with self.subTest(role=role, config=config, deadline=deadline):
                    self.check_cutoff(expected, pending=pending, config=config,
                                      deadline=deadline)

    def test_invalid_request_minutes(self):
        from watch85 import cutoff

        for role in ("main", "supervisor"):
            for value in (0, -1, 1441, True, False, 1.0, "30", None):
                with self.subTest(role=role, value=value):
                    state = dict(status="RUNNING", deadline=5000,
                                 pending=dict(at=1000, role=role),
                                 config=dict(requestMinutes=value))
                    before = deepcopy(state)
                    with self.assertRaises(ValueError):
                        cutoff(state)
                    with self.assertRaises(ValueError):
                        classify(state, 1000, 1000, True)
                    self.assertEqual(state, before)

    def test_local_cutoffs(self):
        for pending in (dict(at=1000), dict(at=1000, role="local")):
            for deadline, expected in ((5000, 1240), (1100, 1100)):
                with self.subTest(pending=pending, deadline=deadline):
                    self.check_cutoff(expected, pending=pending, deadline=deadline,
                                      config=dict(requestMinutes=1))

    def test_pending_priority(self):
        for at, expected in ((761, "BUSY"), (760, "OVERDUE")):
            self.check(expected, pending={"at": at})
            self.check(expected, pending={"at": at}, alive=False)
            self.check(expected, pending={"at": at}, calls=5)

    def test_no_pending(self):
        self.check("READY")
        self.check("READY", pending=None)
        self.check("READY", pending={})
        self.check("DOWN", pending={}, alive=False)
        self.check("LIMIT", pending=None, calls=5)

    def test_limits(self):
        self.check("READY", deadline=1001)
        self.check("LIMIT", deadline=1000)
        self.check("LIMIT", deadline=999)
        self.check("READY", calls=4)
        self.check("LIMIT", calls=5)
        self.check("LIMIT", calls=6)
        for limit in ({"deadline": 1000}, {"calls": 5}):
            self.check("LIMIT", **limit, waitingForCheck=True,
                       nextCheck=1001, alive=False, age=20)

    def test_pacing(self):
        self.check("READY", nextCheck=1001)
        self.check("READY", waitingForCheck=False, nextCheck=1001)
        self.check("PACED", waitingForCheck=True, nextCheck=1001)
        self.check("PACED", waitingForCheck=True, nextCheck=1001,
                   alive=False, age=30)
        self.check("READY", waitingForCheck=True, nextCheck=1000)
        self.check("DOWN", waitingForCheck=True, nextCheck=1000, alive=False)
        self.check("IDLE", waitingForCheck=True, nextCheck=999, age=15)

    def test_scheduler_health(self):
        self.check("DOWN", alive=False)
        self.check("DOWN", alive=False, age=15)
        self.check("DOWN", alive=False, age=16)
        self.check("READY", age=14)
        self.check("IDLE", age=15)
        self.check("IDLE", age=16)


class EventWindowTests(unittest.TestCase):
    def test_pagination(self):
        from events815 import window

        events = [dict(at=100 + i, kind="start", text="private") for i in range(78)]
        before = deepcopy(events)
        after = 0
        for args, cursor in (((), 25), ((1,), 26), ((50,), 76), ((25,), 78), ((), 78)):
            with self.subTest(after=after, args=args):
                page = window(events, after, *args)
                items = [dict(seq=i + 1, at=100 + i, kind="start", level="info")
                         for i in range(after, cursor)]
                self.assertEqual(page, dict(items=items, cursor=cursor, total=78,
                                            more=cursor < 78))
                self.assertIs(page["more"], cursor < 78)
                self.assertEqual(events, before)
                after = page["cursor"]
        self.assertEqual(window([], 0), dict(items=[], cursor=0, total=0, more=False))

    def test_levels_and_projection(self):
        from events815 import window

        groups = {
            "critical": ("error",),
            "decision": ("owner",),
            "warning": ("long", "blocked", "rework", "recovery"),
            "info": ("start", "plan", "ack", "check", "request", "review", "draft",
                     "pause", "resume", "stop", "done", "test", "message", "tool",
                     "tree", "wait", "survey", "discovery", "decision"),
        }
        for level, kinds in groups.items():
            for kind in kinds:
                with self.subTest(kind=kind):
                    events = [dict(at="001.50", kind=kind, text="private", token="hidden",
                                   details={"secret": [1]}, seq=99, level="untrusted")]
                    before = deepcopy(events)
                    item = dict(seq=1, at="001.50", kind=kind, level=level)
                    self.assertEqual(window(events, 0), dict(items=[item], cursor=1,
                                                             total=1, more=False))
                    self.assertEqual(events, before)

    def test_unknown_and_missing_kinds(self):
        from events815 import window

        events = [dict(at=0, text="private")]
        for kind in ("unknown", "ERROR", "owner ", "", None, True, 42, [], {"key": 1}):
            events.append(dict(at=len(events), kind=kind, text="private", token="hidden"))
        before = deepcopy(events)
        items = [dict(seq=i + 1, at=i, kind="other", level="info")
                 for i in range(len(events))]
        self.assertEqual(window(events, 0), dict(items=items, cursor=len(events),
                                                 total=len(events), more=False))
        self.assertEqual(events, before)

    def test_invalid_arguments(self):
        from events815 import window

        class Events(list):
            pass

        class Number(int):
            pass

        events = [dict(at=1, kind="error", text="private")]
        invalid = [(value, 0, 1) for value in (None, (), {}, "", Events(events))]
        invalid.extend((events, value, 1) for value in
                       (-1, 2, True, False, 0.0, "0", None, Number(0)))
        invalid.extend((events, 0, value) for value in
                       (-1, 0, 51, True, False, 1.0, "1", None, Number(1)))
        for args in invalid:
            with self.subTest(args=args):
                before = deepcopy(args)
                with self.assertRaises(ValueError):
                    window(*args)
                self.assertEqual(args, before)


if __name__ == "__main__":
    unittest.main()
