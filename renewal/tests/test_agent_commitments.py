"""Prospective memory: who promised what by when, who owned the follow-up when, and minutes left."""
import unittest

from renew.commitments import commitments
from renew.scope import open_scope
from tests.agent_support import ARJUN, LEENA, NISHA, ORG, TASK, at, pilot


def run(clock: str) -> dict:
    return commitments(open_scope(pilot(), ORG, LEENA, TASK, at(clock)))


def promise(result: dict, kind: str) -> dict:
    return next(p for p in result["promises"] if p["kind"] == kind)


class OpeningTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.r = run("16:12")

    def test_arjun_owns_it_and_nishas_offer_is_only_proposed(self):
        self.assertEqual([(s["owner"], s["via"], s["to"]) for s in self.r["timeline"]],
                         [(ARJUN, "task", None)])
        self.assertEqual(self.r["timeline"][0]["from"], "2026-12-11T22:00+05:30")
        self.assertEqual([(p["id"], p["to"], p["status"]) for p in self.r["proposed"]],
                         [("x052b1c580f99", NISHA, "proposed")])

    def test_task_promise_is_overdue_by_42_minutes(self):
        task = promise(self.r, "task")
        self.assertEqual((task["by"], task["due"], task["state"], task["minutes"]),
                         (ARJUN, "2026-12-14T15:30+05:30", "overdue", -42))

    def test_chat_promise_and_supplier_hold(self):
        chat = promise(self.r, "chat")
        self.assertEqual((chat["record_id"], chat["due"], chat["state"]),
                         ("x739c3b5e4ac7", "2026-12-14T15:30+05:30", "broken"))
        hold = promise(self.r, "supplier_hold")
        self.assertEqual((hold["due"], hold["state"], hold["minutes"]), ("2026-12-14T17:00+05:30", "open", 48))
        self.assertIn("x644f190f879f", hold["evidence_ids"])     # "I can keep the 12 buses aside until five"
        self.assertEqual(hold["holds_until"], "2026-12-15T17:00+05:30")

    def test_reminder_row_and_engine_plan(self):
        reminder = promise(self.r, "reminder")
        self.assertEqual((reminder["record_id"], reminder["by"], reminder["due"], reminder["state"], reminder["plan"]),
                         ("x414554e45b39", ARJUN, "2026-12-14T15:15+05:30", "open", "keep"))

    def test_summary_says_minutes_left(self):
        self.assertIn("48 min", self.r["summary"])
        self.assertIn("Arjun Mehta", self.r["summary"])


class LaterTests(unittest.TestCase):
    def test_1624_responsibility_moves_to_nisha(self):
        r = run("16:24")
        self.assertEqual([(s["owner"], s["via"], s["from"], s["to"]) for s in r["timeline"]], [
            (ARJUN, "task", "2026-12-11T22:00+05:30", "2026-12-14T16:20+05:30"),
            (NISHA, "x130512d1091d", "2026-12-14T16:20+05:30", None)])
        self.assertEqual(promise(r, "task")["by"], NISHA)
        self.assertEqual(promise(r, "reminder")["plan"], "replace")
        self.assertIn("Nisha Paul", r["summary"])

    def test_1648_receipt_makes_the_promise_late_and_the_hold_used(self):
        r = run("16:48")
        task = promise(r, "task")
        self.assertEqual((task["state"], task["receipt"]), ("late", "x1621e74b446a"))
        self.assertEqual(promise(r, "supplier_hold")["state"], "used")
        self.assertEqual(promise(r, "chat")["state"], "late")
        self.assertEqual(promise(r, "reminder")["plan"], "cancel")


if __name__ == "__main__":
    unittest.main()
