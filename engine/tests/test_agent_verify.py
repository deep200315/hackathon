"""Verifier: a drafted reply is checked against what the engine derives for this rider."""
import unittest

from mira.audit import LeakAudit, fingerprint
from mira.timeutil import parse_time
from mira.verify import Allowed, Draft, truth_at, verify
from tests.test_engine import BOARD_A, base, build, marshal, note, sheet, ticket_mail

NOW = parse_time("2026-12-14T08:52+05:30")
VISIBLE = {"a1", "m1", "d1", "d2", "n1"}


def truth(t=NOW, as_of=None, **tables):
    return truth_at(build(**base(**tables)), "TW", "mira@x", t, as_of or t)


def agreed(**extra):
    return truth(mail=[ticket_mail("m1", BOARD_A)], dispatch=[sheet("d1", 2, gate=7), marshal("d2", 4, gate=7)],
                 notes=[note("n1", "S1", "Meet under the clock", "2026-12-14T08:10+05:30")], **extra)


def unconfirmed():
    return truth(mail=[ticket_mail("m1", BOARD_A)], dispatch=[sheet("d1", 2, gate=7)])


def draft(gate=7, route="R009", sources=("d1", "d2"), message="Gate 7 on route R009."):
    return Draft(gate, route, list(sources), message)


def check(d, answer, audit=None, recalled=VISIBLE):
    return verify(d, answer, audit or LeakAudit(), recalled)


class VerifyTest(unittest.TestCase):
    def test_a_draft_that_matches_the_engine_passes(self):
        verdict = check(draft(), agreed())
        self.assertEqual((verdict.ok, verdict.reasons), (True, []))

    def test_a_wrong_gate_is_rejected(self):
        verdict = check(draft(gate=9, message="Go to Gate 9."), agreed())
        self.assertFalse(verdict.ok)
        self.assertIn("claims Gate 9 but the engine agreed Gate 7", verdict.reasons)

    def test_claiming_a_gate_when_the_engine_has_none_is_rejected(self):
        verdict = check(draft(sources=("d1",)), unconfirmed())
        self.assertIn("claims Gate 7 but the engine has no agreed gate", verdict.reasons)

    def test_not_naming_a_gate_when_unconfirmed_is_fine(self):
        verdict = check(Draft(None, "R009", ["d1"], "We're still checking your gate."), unconfirmed())
        self.assertTrue(verdict.ok)

    def test_a_gate_number_in_the_message_must_match_even_if_the_json_gate_is_null(self):
        verdict = check(Draft(None, None, [], "I heard it moved to Gate 8."), agreed())
        self.assertIn("message names Gate 8 but the engine agreed Gate 7", verdict.reasons)

    def test_a_gate_written_as_a_word_is_a_claim(self):
        verdict = check(Draft(None, None, [], "Head to gate seven."), unconfirmed())
        self.assertEqual(verdict.reasons, ["message names Gate 7 but the engine has no agreed gate"])

    def test_gate_numbers_inside_the_riders_own_visible_note_are_not_claims(self):
        quoted = Draft(None, None, ["n1"], 'Your note: "Gate 4 is closed".', quoted="Gate 4 is closed")
        self.assertTrue(check(quoted, agreed()).ok)
        self.assertFalse(check(Draft(None, None, ["n1"], 'Gate 4 is closed.'), agreed()).ok)

    def test_a_wrong_route_is_rejected(self):
        self.assertFalse(check(draft(route="R999"), agreed()).ok)

    def test_an_invented_source_id_is_rejected(self):
        verdict = check(draft(sources=("d1", "xdeadbeef0000")), agreed())
        self.assertIn("cites xdeadbeef0000, which the engine did not use for this rider", verdict.reasons)

    def test_a_draft_sheet_is_not_a_citable_source(self):
        answer = truth(mail=[ticket_mail("m1", BOARD_A)],
                       dispatch=[sheet("d1", 2, gate=7), marshal("d2", 4, gate=7),
                                 sheet("d3", 9, gate=3, status="draft")])
        self.assertFalse(check(draft(sources=("d3",)), answer, recalled=VISIBLE | {"d3"}).ok)

    def test_a_visible_source_that_no_tool_returned_is_rejected(self):
        verdict = check(draft(), agreed(), recalled={"d1"})
        self.assertIn("cites d2, which no tool returned this turn", verdict.reasons)

    def test_a_reply_quoting_a_forgotten_note_is_rejected(self):
        audit = LeakAudit()
        audit.register(fingerprint("Meet under the clock"))
        verdict = check(draft(message="Gate 7. Remember: meet under the clock."), agreed(), audit)
        self.assertIn("message quotes a forgotten note", verdict.reasons)

    def test_another_riders_staff_key_in_the_message_is_rejected(self):
        verdict = check(draft(message="Gate 7. U00999 is on the same bus."), agreed())
        self.assertIn("message mentions another rider's staff key U00999", verdict.reasons)

    def test_a_record_id_the_rider_cannot_see_in_the_message_is_rejected(self):
        verdict = check(draft(message="Gate 7, see x0123456789ab."), agreed())
        self.assertIn("message mentions record x0123456789ab, which this rider cannot see", verdict.reasons)

    def test_every_failure_is_listed_not_just_the_first(self):
        verdict = check(Draft(9, "R999", ["xdeadbeef0000"], "Gate 9"), agreed())
        self.assertEqual(len(verdict.reasons), 4)   # gate, message gate, route, source


class TruthAtTest(unittest.TestCase):
    TABLES = dict(mail=[ticket_mail("m1", BOARD_A, sent="2026-12-14T08:00+05:30", received="2026-12-14T08:50+05:30")],
                  dispatch=[sheet("d1", 2, at="2026-12-14T08:40+05:30", gate=7),
                            marshal("d2", 4, at="2026-12-14T08:50+05:30", gate=7)])

    def test_as_of_equal_to_now_is_exactly_the_engine_answer(self):
        answer = truth(**self.TABLES)
        self.assertEqual((answer.decision.sheet.id, answer.decision.marshal.id, answer.decision.gate), ("d1", "d2", 7))

    def test_earlier_as_of_sees_earlier_dispatch_but_a_ticket_received_since_is_known_now(self):
        answer = truth(as_of=parse_time("2026-12-14T08:45+05:30"), **self.TABLES)
        self.assertEqual(answer.passage.mail.id, "m1")        # sent 08:00 <= as_of, received 08:50 <= now
        self.assertEqual((answer.decision.sheet.id, answer.decision.marshal, answer.decision.gate), ("d1", None, None))

    def test_nothing_before_the_ticket_was_sent(self):
        self.assertIsNone(truth(as_of=parse_time("2026-12-14T07:59+05:30"), **self.TABLES).passage)


class AllowedHistoryTest(unittest.TestCase):
    STORY = "Sheet rev 5 (Gate 7) replaced rev 4 (Gate 4) at 08:52."

    def test_an_engine_history_sentence_may_name_an_older_gate(self):
        message = "Gate 7 on route R009. " + self.STORY
        verdict = verify(draft(message=message), agreed(), LeakAudit(), VISIBLE, Allowed((self.STORY,)))
        self.assertEqual((verdict.ok, verdict.reasons), (True, []))

    def test_the_same_old_gate_outside_that_sentence_is_still_a_failure(self):
        message = "Go to Gate 4. " + self.STORY
        verdict = verify(draft(message=message), agreed(), LeakAudit(), VISIBLE, Allowed((self.STORY,)))
        self.assertEqual(verdict.reasons, ["message names Gate 4 but the engine agreed Gate 7"])

    def test_without_the_allowance_the_sentence_fails(self):
        verdict = check(draft(message="Gate 7 on route R009. " + self.STORY), agreed())
        self.assertEqual(verdict.reasons, ["message names Gate 4 but the engine agreed Gate 7"])

    def test_a_history_id_returned_this_turn_may_be_cited_but_others_may_not(self):
        recalled = VISIBLE | {"d0"}
        ok = verify(draft(sources=("d1", "d0")), agreed(), LeakAudit(), recalled, Allowed(ids=frozenset({"d0"})))
        self.assertTrue(ok.ok)
        bad = verify(draft(sources=("d1", "d0")), agreed(), LeakAudit(), recalled)
        self.assertEqual(bad.reasons, ["cites d0, which the engine did not use for this rider"])


if __name__ == "__main__":
    unittest.main()
