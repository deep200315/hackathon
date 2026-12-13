"""Trajectory: ordered, timed, JSON-safe steps that all pass through the session's audited emit path."""
import json
import unittest

from mira.session import SCRUBBED, Session
from mira.timeutil import parse_time
from mira.trajectory import KINDS, Trajectory
from tests.test_engine import BOARD_A, base, build, note, ticket_mail


def session() -> Session:
    return Session(build(**base(mail=[ticket_mail("m1", BOARD_A)],
                                notes=[note("n1", "S1", "Wait by the blue kiosk", "2026-12-14T08:10+05:30")])))


class TrajectoryTest(unittest.TestCase):
    def test_steps_are_numbered_in_order_with_nonnegative_times_and_json_safe_details(self):
        s = session()
        traj = Trajectory(s)
        traj.mark("identity", "Who is asking", {"staff": "S1", "ids": ("a1",)})
        traj.mark("model_call", "Model call 1", {"messages": 1}, tokens=(80, 5), cached=False)
        steps = traj.steps
        self.assertEqual([(x["n"], x["kind"], x["title"]) for x in steps], [(1, "identity", "Who is asking"),
                                                                           (2, "model_call", "Model call 1")])
        self.assertEqual(steps[0]["detail"], {"staff": "S1", "ids": ["a1"]})
        self.assertNotIn("tokens", steps[0])
        self.assertEqual((steps[1]["tokens"], steps[1]["cached"]), ({"in": 80, "out": 5}, False))
        for step in steps:
            self.assertGreaterEqual(step["duration_ms"], 0)
            self.assertGreaterEqual(step["started_ms"], 0)
        self.assertGreaterEqual(steps[1]["started_ms"], steps[0]["started_ms"])
        json.dumps(steps)

    def test_every_step_is_emitted_through_the_session(self):
        s = session()
        traj = Trajectory(s)
        traj.mark("route", "Route", {"path": "rule"})
        self.assertEqual([(e.kind, json.loads(e.text)["kind"]) for e in s.log], [("trajectory", "route")])

    def test_text_that_quotes_a_forgotten_note_is_scrubbed_before_it_is_kept(self):
        s = session()
        s.forget_note("TW", "S1", parse_time("2026-12-14T08:54+05:30"))
        traj = Trajectory(s)
        traj.rider = ("TW", "S1")
        traj.mark("model_draft", "Draft", {"message": "Your note: wait by the blue kiosk", "ok": "Gate 7"})
        self.assertEqual(traj.steps[0]["detail"], {"message": SCRUBBED, "ok": "Gate 7"})
        self.assertEqual(s.audit_leaks(), [])

    def test_an_unknown_kind_is_refused(self):
        with self.assertRaises(ValueError):
            Trajectory(session()).mark("thinking", "x", {})

    def test_the_kinds_are_the_twelve_the_spec_names(self):
        self.assertEqual(KINDS, ("identity", "route", "memory_pack", "correction_check", "tool_call", "tool_result",
                                 "model_call", "model_draft", "verify", "fallback", "ledger", "final"))


if __name__ == "__main__":
    unittest.main()
