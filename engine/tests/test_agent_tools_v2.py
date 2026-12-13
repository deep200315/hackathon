"""The memory tools: recall_my_history, why_did_it_change, memory_receipt (and the receipt's ledger position)."""
import hashlib
import json
import unittest

from mira.session import Session
from mira.timeutil import parse_time
from mira.tools import ToolContext, call_tool
from tests.test_engine import BOARD_A, base, build, marshal, note, sheet, ticket_mail

NOTE_TEXT = "Wait by the blue kiosk"


def context(hhmm="08:53") -> ToolContext:
    rows = [sheet("d1", 4, at="2026-12-14T08:20+05:30", gate=4),
            marshal("d2", 4, at="2026-12-14T08:21+05:30", gate=4, access_ends="2026-12-14T08:52+05:30"),
            sheet("d3", 5, at="2026-12-14T08:52+05:30", gate=7),
            marshal("d4", 5, at="2026-12-14T08:53+05:30", gate=7),
            sheet("d6", 8, at="2026-12-14T09:10+05:30", gate=4)]
    store = build(**base(mail=[ticket_mail("m1", BOARD_A)], dispatch=rows,
                         notes=[note("n1", "S1", NOTE_TEXT, "2026-12-14T08:41+05:30")]))
    ctx = ToolContext(Session(store), "TW", "mira@x", parse_time("2026-12-14T" + hhmm + "+05:30"))
    call_tool(ctx, "whoami", {})
    return ctx


class WhyDidItChangeTest(unittest.TestCase):
    def test_returns_the_chain_and_its_story_up_to_now_only(self):
        result = call_tool(context(), "why_did_it_change", {})
        self.assertEqual([c["id"] for c in result["changes"]], ["d1", "d2", "d3", "d4"])
        self.assertEqual(result["story"][2], "Sheet rev 5 (Gate 7) replaced rev 4 (Gate 4) at 08:52.")
        self.assertEqual(result["sources"], ["d1", "d2", "d3", "d4"])
        self.assertNotIn("d6", json.dumps(result))

    def test_it_remembers_the_story_and_the_listed_ids_for_the_verifier(self):
        ctx = context()
        call_tool(ctx, "why_did_it_change", {})
        self.assertEqual((len(ctx.stories), ctx.listed), (5, {"d1", "d2", "d3", "d4"}))
        self.assertLessEqual(ctx.listed, ctx.seen)

    def test_as_of_looks_at_what_was_known_then(self):
        result = call_tool(context(), "why_did_it_change", {"as_of": "2026-12-14T08:30+05:30"})
        self.assertEqual([c["id"] for c in result["changes"]], ["d1", "d2"])

    def test_a_future_as_of_is_refused(self):
        self.assertEqual(call_tool(context(), "why_did_it_change", {"as_of": "2026-12-14T09:30+05:30"}),
                         {"error": "as_of is in the future"})

    def test_without_a_trip_there_is_nothing_to_explain(self):
        ctx = ToolContext(Session(build(**base())), "TW", "mira@x", parse_time("2026-12-14T08:53+05:30"))
        call_tool(ctx, "whoami", {})
        self.assertEqual(call_tool(ctx, "why_did_it_change", {}), {"none": True})

    def test_it_accepts_no_staff_or_trip_argument(self):
        self.assertEqual(call_tool(context(), "why_did_it_change", {"trip": "tripB"}), {"error": "unexpected argument: trip"})


class RecallMyHistoryTest(unittest.TestCase):
    def test_lists_the_riders_episodes_as_claims_and_statuses_only(self):
        ctx = context("08:43")
        episode = ctx.session.memory.record_episode("TW", "S1", ctx.t, ctx.t, "Which gate for my shift bus?", "gate")
        result = call_tool(ctx, "recall_my_history", {})
        self.assertEqual(result, {"episodes": [{
            "id": episode.id, "asked_at": "2026-12-14T08:43+05:30", "as_of": "2026-12-14T08:43+05:30",
            "claim": {"kind": "gate", "gate": 4, "route": "R009"}, "status": "current", "superseded_by": None}]})
        self.assertNotIn("shift bus", json.dumps(result))

    def test_nothing_told_yet_is_an_empty_list(self):
        self.assertEqual(call_tool(context(), "recall_my_history", {}), {"episodes": []})


class MemoryReceiptTest(unittest.TestCase):
    def test_no_receipt_before_any_forget(self):
        self.assertEqual(call_tool(context(), "memory_receipt", {}), {"none": True})

    def test_the_forget_result_and_the_receipt_carry_the_ledger_position(self):
        ctx = context()
        forgot = call_tool(ctx, "forget_my_note", {})
        ledger = ctx.session.memory.ledger
        self.assertEqual((forgot["ledger_seq"], forgot["ledger_head"]), (len(ledger) - 1, ledger.head))
        self.assertEqual(forgot["receipt"], hashlib.sha256(NOTE_TEXT.encode()).hexdigest()[:16])
        self.assertEqual(call_tool(ctx, "memory_receipt", {}), forgot)
        self.assertNotIn("kiosk", json.dumps(forgot))


if __name__ == "__main__":
    unittest.main()
