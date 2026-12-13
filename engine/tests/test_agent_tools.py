"""Tools: scoped to the asking rider, time-clamped, parsed fields only."""
import json
import unittest

from mira.session import Session
from mira.timeutil import parse_time
from mira.tools import TOOL_SCHEMAS, ToolContext, call_tool
from tests.fixtures import mail
from tests.test_engine import BOARD_A, base, build, marshal, note, sheet, staff, ticket_mail

NOW = parse_time("2026-12-14T08:52+05:30")
RUMOUR = mail("r1", "mira@x", "2026-12-14T08:40+05:30", "2026-12-14T08:41+05:30",
              "I heard Gate 9.", sender="dispatch-chat@works.example")


def context(login="mira@x", t=NOW, **tables) -> ToolContext:
    return ToolContext(Session(build(**base(**tables))), "TW", login, t)


def run(ctx, name, **args):
    return call_tool(ctx, name, args)


class WhoAmITest(unittest.TestCase):
    def test_trusted_login_resolves_to_staff_and_alias_row(self):
        self.assertEqual(run(context(), "whoami"), {"staff": "S1", "alias": "a1", "sources": ["a1"]})

    def test_unknown_login_is_unknown(self):
        self.assertEqual(run(context(login="nobody@x"), "whoami"), {"unknown": True})

    def test_inactive_staff_is_unknown(self):
        ctx = context()
        ctx.session.store.add("staff", staff("r1", "S1", active=False))
        self.assertEqual(run(ctx, "whoami"), {"unknown": True})

    def test_tools_need_whoami_first(self):
        self.assertEqual(run(context(), "my_ticket"), {"error": "who is asking is not known yet"})


class TicketTest(unittest.TestCase):
    def ctx(self, **tables):
        ctx = context(**tables)
        run(ctx, "whoami")
        return ctx

    def test_ticket_returns_parsed_fields_only(self):
        result = run(self.ctx(mail=[ticket_mail("m1", BOARD_A)]), "my_ticket")
        self.assertEqual(result, {"mail": "m1", "trip": "tripA", "pass_no": 5, "cancelled": False, "sources": ["m1"]})
        self.assertNotIn("shuttle is due", json.dumps(result))

    def test_cancelled_pass_has_no_trip(self):
        result = run(self.ctx(mail=[ticket_mail("m1", "Pass 6 | Cancel | 2026-12-14")]), "my_ticket")
        self.assertEqual((result["trip"], result["cancelled"]), (None, True))

    def test_no_pass_is_none(self):
        self.assertEqual(run(self.ctx(), "my_ticket"), {"none": True})

    def test_a_pass_that_arrives_after_the_question_time_is_not_visible(self):
        late = ticket_mail("m1", BOARD_A, sent="2026-12-14T08:50+05:30", received="2026-12-14T08:53+05:30")
        self.assertEqual(run(self.ctx(mail=[late]), "my_ticket"), {"none": True})


class GateTest(unittest.TestCase):
    def ctx(self, **tables):
        ctx = context(**tables)
        run(ctx, "whoami")
        return ctx

    def test_confirmed_gate_lists_both_sources_and_the_agreed_gate(self):
        ctx = self.ctx(mail=[ticket_mail("m1", BOARD_A)], dispatch=[sheet("d1", 2, gate=7), marshal("d2", 4, gate=7)])
        self.assertEqual(run(ctx, "gate_status"), {
            "state": "confirmed", "route": "R009", "departure": "09:10",
            "sheet": {"id": "d1", "gate": 7, "revision": 2}, "marshal": {"id": "d2", "gate": 7, "revision": 4},
            "agreed_gate": 7, "ignored": [], "sources": ["d1", "d2"]})

    def test_unconfirmed_gate_is_null_and_rumours_and_drafts_are_listed_as_not_trusted(self):
        ctx = self.ctx(mail=[ticket_mail("m1", BOARD_A), RUMOUR],
                       dispatch=[sheet("d1", 2, gate=7), sheet("d3", 9, gate=3, status="draft")])
        result = run(ctx, "gate_status")
        self.assertEqual((result["state"], result["agreed_gate"], result["marshal"]), ("unconfirmed", None, None))
        self.assertEqual(sorted(result["ignored"], key=lambda i: i["id"]), [
            {"id": "d3", "claimed_gate": 3, "why": "draft sheet, not approved"},
            {"id": "r1", "claimed_gate": 9, "why": "forwarded message, not an official source"}])
        self.assertEqual(result["sources"], ["d1"])

    def test_as_of_looks_back_and_a_future_as_of_is_rejected(self):
        ctx = self.ctx(mail=[ticket_mail("m1", BOARD_A)],
                       dispatch=[sheet("d1", 2, gate=7), marshal("d2", 4, at="2026-12-14T08:50+05:30", gate=7)])
        self.assertEqual(run(ctx, "gate_status")["state"], "confirmed")
        self.assertEqual(run(ctx, "gate_status", as_of="2026-12-14T08:45+05:30")["state"], "unconfirmed")
        self.assertEqual(run(ctx, "gate_status", as_of="2026-12-14T08:53+05:30"), {"error": "as_of is in the future"})

    def test_as_of_must_be_a_full_iso_time(self):
        self.assertIn("error", run(self.ctx(), "gate_status", as_of="8:45"))
        self.assertIn("error", run(self.ctx(), "gate_status", as_of=845))

    def test_without_a_trip_the_gate_is_unknown(self):
        result = run(self.ctx(), "gate_status")
        self.assertEqual((result["state"], result["agreed_gate"], result["sources"]), ("unknown", None, []))


class NoteAndForgetTest(unittest.TestCase):
    def ctx(self):
        ctx = context(mail=[ticket_mail("m1", BOARD_A)],
                      notes=[note("n1", "S1", "Meet under the clock", "2026-12-14T08:10+05:30")])
        run(ctx, "whoami")
        return ctx

    def test_note_is_returned_with_its_id(self):
        self.assertEqual(run(self.ctx(), "my_note"), {"id": "n1", "text": "Meet under the clock", "sources": ["n1"]})

    def test_forget_gives_a_receipt_without_the_text_and_the_note_is_gone_afterwards(self):
        ctx = self.ctx()
        receipt = run(ctx, "forget_my_note")
        self.assertEqual(receipt["forgotten"], "n1")
        self.assertNotIn("clock", json.dumps(receipt))
        self.assertEqual(run(ctx, "my_note"), {"none": True})
        self.assertEqual(run(ctx, "my_note", as_of="2026-12-14T08:20+05:30"), {"none": True})

    def test_forgetting_twice_finds_nothing_the_second_time(self):
        ctx = self.ctx()
        run(ctx, "forget_my_note")
        self.assertEqual(run(ctx, "forget_my_note"), {"none": True})


class ScopingTest(unittest.TestCase):
    def setUp(self):
        self.ctx = context(mail=[ticket_mail("m1", BOARD_A)],
                           notes=[note("n1", "S1", "mine", "2026-12-14T08:10+05:30"),
                                  note("n2", "S2", "theirs", "2026-12-14T08:10+05:30")])
        run(self.ctx, "whoami")

    def test_no_tool_accepts_a_staff_org_email_or_trip_argument(self):
        for name in ("my_ticket", "gate_status", "my_note", "forget_my_note", "whoami"):
            for arg in ("staff", "org", "email", "login", "trip"):
                with self.subTest(tool=name, arg=arg):
                    self.assertEqual(call_tool(self.ctx, name, {arg: "S2"}), {"error": "unexpected argument: " + arg})
        self.assertEqual(run(self.ctx, "my_note")["id"], "n1")

    def test_unknown_tool_is_an_error(self):
        self.assertEqual(run(self.ctx, "read_all_mail"), {"error": "unknown tool: read_all_mail"})

    def test_ids_returned_to_the_model_are_remembered_for_the_verifier(self):
        run(self.ctx, "my_ticket")
        run(self.ctx, "my_note")
        self.assertEqual(self.ctx.seen, {"a1", "m1", "n1"})

    def test_schemas_declare_only_as_of_and_nothing_scoped(self):
        for schema in TOOL_SCHEMAS:
            self.assertLessEqual(set(schema["parameters"].get("properties", {})), {"as_of"}, schema["name"])


if __name__ == "__main__":
    unittest.main()
