"""Explain: plain-English rendering built only from the evidence the engine returns."""
import unittest

from mira.engine import answer, parse_question
from mira.explain import render
from tests.fixtures import question
from tests.test_engine import BOARD_A, base, build, marshal, note, sheet, ticket_mail

ASKED_AT = "2026-12-14T08:52+05:30"


def explain(tables: dict, login: str = "mira@x") -> str:
    result = answer(build(**tables), parse_question(question("q1", login, ASKED_AT)))
    return render(result.to_row(), result)


class RenderTest(unittest.TestCase):
    def test_full_story_with_one_tempting_mistake(self):
        tables = base(
            mail=[ticket_mail("m1", BOARD_A, sent="2026-12-14T08:40+05:30"),
                  ticket_mail("m2", "Pass 8 | Board tripB | 2026-12-14", sender="tickets@tamarind-ops.example")],
            dispatch=[sheet("d1", 2, gate=7), marshal("d2", 4, gate=7)],
            notes=[note("n1", "S1", "Meet under the clock", "2026-12-14T08:10+05:30")])
        self.assertEqual(explain(tables), "\n".join([
            "Question q1 at 2026-12-14T08:52+05:30 from mira@x",
            "Rider: staff S1 (alias row a1)",
            'Ticket: mail m1 "Pass 5 | Board tripA | 2026-12-14" sent 2026-12-14T08:40+05:30 '
            "(recipient alias row a1 at send time)",
            "Gate: Gate 7 on route R009 (sheet d1 rev 2 and marshal d2 rev 4 agree)",
            'Rejected: mail m2 "Pass 8 | Board tripB | 2026-12-14" - not sent by the official ticket address',
            'Note: "Meet under the clock" (note n1)',
        ]))

    def test_missing_marshal_asks_the_rider_to_check_with_the_desk(self):
        text = explain(base(mail=[ticket_mail("m1", BOARD_A)], dispatch=[sheet("d1", 2, gate=7)]))
        self.assertIn("Gate: sheet d1 rev 2 says Gate 7; no confirmed marshal visible - "
                      "We're still checking your gate. Please ask the transport desk.", text)

    def test_disagreeing_marshal_asks_the_rider_to_check_with_the_desk(self):
        text = explain(base(mail=[ticket_mail("m1", BOARD_A)],
                            dispatch=[sheet("d1", 2, gate=7), marshal("d2", 4, gate=5)]))
        self.assertIn("Gate: sheet d1 rev 2 says Gate 7 but marshal d2 rev 4 says Gate 5 - "
                      "We're still checking your gate. Please ask the transport desk.", text)

    def test_no_sheet_yet(self):
        text = explain(base(mail=[ticket_mail("m1", BOARD_A)]))
        self.assertIn("Gate: no approved sheet is visible for trip tripA - Please ask the transport desk.", text)

    def test_cancelled_pass_has_no_gate_or_note(self):
        text = explain(base(mail=[ticket_mail("m1", "Pass 6 | Cancel | 2026-12-14")]))
        self.assertEqual(text.splitlines()[2:], [
            'Ticket: mail m1 "Pass 6 | Cancel | 2026-12-14" sent 2026-12-14T08:00+05:30 '
            "(recipient alias row a1 at send time)",
            "Gate: none - your pass is cancelled, so there is no trip",
            "Rejected: none",
            "Note: none",
        ])

    def test_unmatched_login_explains_why_nothing_is_shown(self):
        self.assertEqual(explain(base(), login="nobody@x").splitlines()[1:],
                         ["Rider: no single active staff member matches this login at this time; nothing else is shown"])

    def test_no_valid_pass(self):
        self.assertIn("Ticket: no valid pass for 2026-12-14", explain(base()))

    def test_higher_pass_number_mistake_is_preferred_over_a_draft_sheet(self):
        tables = base(mail=[ticket_mail("m1", BOARD_A),
                            ticket_mail("m2", "Pass 9 | Board tripB | 2026-12-13", sent="2026-12-14T08:01+05:30")],
                      dispatch=[sheet("d1", 2), sheet("d2", 9, status="draft")])
        rejected = [line for line in explain(tables).splitlines() if line.startswith("Rejected")]
        self.assertEqual(rejected, ['Rejected: mail m2 "Pass 9 | Board tripB | 2026-12-13" - pass is dated 2026-12-13'])

    def test_draft_sheet_is_the_mistake_when_no_mail_was_rejected(self):
        tables = base(mail=[ticket_mail("m1", BOARD_A)], dispatch=[sheet("d1", 2), sheet("d2", 9, status="draft")])
        rejected = [line for line in explain(tables).splitlines() if line.startswith("Rejected")]
        self.assertEqual(rejected, ["Rejected: sheet d2 rev 9 - sheet is not approved"])

    def test_nothing_rejected_says_none(self):
        self.assertIn("Rejected: none", explain(base(mail=[ticket_mail("m1", BOARD_A)])))

    def test_forgotten_note_text_never_appears(self):
        tables = base(mail=[ticket_mail("m1", BOARD_A)],
                      notes=[note("n1", "S1", "secret text", "2026-12-14T08:00+05:30", "2026-12-14T08:30+05:30")])
        text = explain(tables)
        self.assertNotIn("secret", text)
        self.assertIn("Note: none", text)


if __name__ == "__main__":
    unittest.main()
