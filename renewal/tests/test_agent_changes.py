"""What changed between two moments, field by field, and which record caused it (leave-one-out)."""
import unittest

from renew.changes import Hidden, what_changed
from renew.engine import Question, answer
from renew.scope import open_scope
from tests.agent_support import ARJUN, LEENA, NISHA, ORG, TASK, at, pilot


def diff(since: str, now: str) -> dict:
    return what_changed(open_scope(pilot(), ORG, LEENA, TASK, at(now)), at(since))


def by_field(result: dict) -> dict:
    return {c["field"]: c for c in result["changes"]}


class HiddenSourceTests(unittest.TestCase):
    def test_hiding_the_accepted_handoff_restores_arjun(self):
        q = Question("q", ORG, LEENA, TASK, at("16:24"), "")
        self.assertEqual(answer(pilot().store, q).to_row()["followup"]["owner"], NISHA)
        hidden = Hidden(pilot().store, {"x130512d1091d"})
        self.assertEqual(answer(hidden, q).to_row()["followup"]["owner"], ARJUN)


class LiveTestStops(unittest.TestCase):
    def test_1612_to_1624_the_handoff_is_the_cause(self):
        changes = by_field(diff("16:12", "16:24"))
        self.assertEqual(sorted(changes), ["followup.handoff", "followup.owner", "next.reminder"])
        owner = changes["followup.owner"]
        self.assertEqual((owner["was"], owner["now"]), (ARJUN, NISHA))
        self.assertEqual([c["id"] for c in owner["causes"]], ["x130512d1091d"])
        self.assertEqual(changes["next.reminder"]["now"], "replace")
        self.assertEqual([c["id"] for c in changes["next.reminder"]["causes"]], ["x130512d1091d"])

    def test_1624_to_1636_quote_r3_and_its_letter(self):
        changes = by_field(diff("16:24", "16:36"))
        self.assertEqual(changes["price.quote"]["now"], "x35ec18e5b3f6")
        self.assertEqual(sorted(c["id"] for c in changes["price.annual"]["causes"]),
                         ["x0ad7447ef945", "x35ec18e5b3f6"])
        self.assertEqual((changes["approval.over_limit"]["was"], changes["approval.over_limit"]["now"]), (True, False))

    def test_1636_to_1643_both_signoffs_clear_the_price(self):
        changes = by_field(diff("16:36", "16:43"))
        self.assertEqual(changes["next.action"]["now"], "review_price")
        self.assertEqual(sorted(c["id"] for c in changes["approval.cleared"]["causes"]),
                         ["xdbe476a463e2", "xeec63472343e"])

    def test_1643_to_1648_nishas_hold_closes_it(self):
        changes = by_field(diff("16:43", "16:48"))
        self.assertEqual(changes["followup.receipt"]["now"], "x1621e74b446a")
        self.assertEqual(changes["next.action"]["now"], "closed")
        self.assertEqual(changes["next.reminder"]["now"], "cancel")
        self.assertEqual([c["id"] for c in changes["next.action"]["causes"]], ["x1621e74b446a"])

    def test_1648_to_1701_nothing_changed(self):
        result = diff("16:48", "17:01")
        self.assertEqual(result["changes"], [])
        self.assertIn("Nothing", result["story"][0])

    def test_story_reads_plainly(self):
        story = " ".join(diff("16:12", "16:24")["story"])
        self.assertIn("Nisha Paul", story)
        self.assertIn("x130512d1091d", story)
        self.assertIn("16:20", story)

    def test_clock_only_change_has_no_record_cause(self):
        changes = by_field(diff("15:20", "15:40"))
        state = changes["followup.state"]
        self.assertEqual((state["was"], state["now"]), ("open", "overdue"))
        self.assertEqual(state["causes"], [])
        self.assertEqual(state["by"], "clock")

    def test_since_must_be_earlier(self):
        with self.assertRaises(ValueError):
            diff("16:24", "16:12")


if __name__ == "__main__":
    unittest.main()
