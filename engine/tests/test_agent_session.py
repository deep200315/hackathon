"""Session: the single emit choke point, provable forgetting, and the leak audit."""
import unittest

from mira.session import Session
from mira.timeutil import parse_time
from tests.test_agent_memory import contains
from tests.test_engine import BOARD_A, base, build, note, ticket_mail

TEXT = "Wait by the blue kiosk"


def at(hhmm: str):
    return parse_time("2026-12-14T" + hhmm + "+05:30")


def session(forgot=None) -> Session:
    store = build(**base(mail=[ticket_mail("m1", BOARD_A)],
                         notes=[note("n1", "S1", TEXT, "2026-12-14T08:10+05:30", forgot)]))
    return Session(store)


class EmitTest(unittest.TestCase):
    def test_emit_returns_the_text_unchanged_and_records_it(self):
        s = session()
        self.assertEqual(s.emit("reply", "Gate 7"), "Gate 7")
        self.assertEqual([(e.kind, e.text) for e in s.log], [("reply", "Gate 7")])

    def test_a_clean_session_has_no_leaks(self):
        s = session()
        s.emit("reply", "Your note says: " + TEXT)   # legitimate: the note has not been forgotten
        self.assertEqual(s.audit_leaks(), [])


class ForgetTest(unittest.TestCase):
    def test_forget_returns_a_receipt_and_hides_the_note_from_memory(self):
        s = session()
        receipt = s.forget_note("TW", "S1", at("08:54"))
        self.assertEqual((receipt.id, receipt.forgotten_at), ("n1", at("08:54")))
        self.assertIsNone(s.memory.view("TW", "S1", at("08:55")).note(at("08:55")))

    def test_text_emitted_before_the_forget_is_scrubbed_from_the_log(self):
        s = session()
        s.emit("reply", "Your note says: " + TEXT)
        s.forget_note("TW", "S1", at("08:54"))
        self.assertFalse(contains((s.log, s.memory, s.audit), "blue kiosk"))
        self.assertEqual(s.audit_leaks(), [])

    def test_planted_leak_after_the_forget_is_found_by_the_audit(self):
        s = session()
        s.forget_note("TW", "S1", at("08:54"))
        s.emit("reply", "Gate 7. Also, " + TEXT.lower() + "!")
        self.assertEqual(s.audit_leaks(), [(0, "reply")])

    def test_another_riders_identical_note_text_is_not_a_leak_but_the_forgetters_is(self):
        s = session()
        s.forget_note("TW", "S1", at("08:54"))
        s.emit("reply", TEXT, ("TW", "S2"))
        self.assertEqual(s.audit_leaks(), [])
        s.emit("reply", TEXT, ("TW", "S1"))
        self.assertEqual(s.audit_leaks(), [(1, "reply")])

    def test_forgetting_with_no_note_registers_nothing(self):
        s = Session(build(**base(mail=[ticket_mail("m1", BOARD_A)])))
        self.assertIsNone(s.forget_note("TW", "S1", at("08:54")))

    def test_forget_hooks_receive_the_audit(self):
        s = session()
        seen = []
        s.on_forget.append(lambda audit: seen.append(audit.size))
        s.forget_note("TW", "S1", at("08:54"))
        self.assertEqual(seen, [1])


class GuardTest(unittest.TestCase):
    def test_a_note_the_data_already_forgot_is_guarded_from_that_moment(self):
        s = session(forgot="2026-12-14T08:30+05:30")
        s.guard("TW", "S1", at("08:20"))
        s.emit("reply", TEXT)
        self.assertEqual(s.audit_leaks(), [])
        s.guard("TW", "S1", at("08:30"))
        self.assertEqual(s.audit_leaks(), [])                # the earlier emission was scrubbed
        s.emit("reply", "again: " + TEXT)
        self.assertEqual(s.audit_leaks(), [(1, "reply")])


if __name__ == "__main__":
    unittest.main()
