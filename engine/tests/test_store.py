"""Store: parsing, de-duplication, and index maintenance."""
import json
import tempfile
import unittest
from pathlib import Path

from mira.store import Store, load_store, parse_ticket_line, resolve_unique
from mira.timeutil import parse_time
from tests.fixtures import alias, dispatch, mail, note, staff


class TicketLineTest(unittest.TestCase):
    def test_board_line(self):
        t = parse_ticket_line("Pass 5 | Board tripAAA | 2026-12-14")
        self.assertEqual((t.number, t.trip, t.day), (5, "tripAAA", "2026-12-14"))

    def test_cancel_line_has_no_trip(self):
        t = parse_ticket_line("Pass 12 | Cancel | 2026-12-14")
        self.assertEqual((t.number, t.trip, t.day), (12, None, "2026-12-14"))

    def test_numbers_are_numeric_not_text(self):
        self.assertEqual(parse_ticket_line("Pass 10 | Cancel | 2026-12-14").number, 10)

    def test_trailing_text_is_not_a_pass(self):
        self.assertIsNone(parse_ticket_line("Pass 5 | Board tripAAA | 2026-12-14 please"))

    def test_other_text_is_not_a_pass(self):
        self.assertIsNone(parse_ticket_line("Please check today's board."))


class ResolveUniqueTest(unittest.TestCase):
    def setUp(self):
        self.store = Store()
        self.store.add("aliases", alias("a1", "S1", "e@x", "2026-12-14T08:00+05:30", "2026-12-14T08:50+05:30"))
        self.store.add("aliases", alias("a2", "S2", "e@x", "2026-12-14T08:50+05:30"))

    def rows(self):
        return self.store.aliases_with_email("TW", "e@x")

    def test_start_is_inclusive_end_is_exclusive(self):
        at_handover = parse_time("2026-12-14T08:50+05:30")
        self.assertEqual(resolve_unique(self.rows(), at_handover).id, "a2")
        self.assertEqual(resolve_unique(self.rows(), parse_time("2026-12-14T08:49+05:30")).id, "a1")

    def test_no_row_covering_the_instant_gives_none(self):
        self.assertIsNone(resolve_unique(self.rows(), parse_time("2026-12-14T07:59+05:30")))

    def test_two_covering_rows_give_none(self):
        self.store.add("aliases", alias("a3", "S3", "e@x", "2026-12-14T07:00+05:30"))
        self.assertIsNone(resolve_unique(self.rows(), parse_time("2026-12-14T08:10+05:30")))


class StoreDedupeTest(unittest.TestCase):
    def test_identical_duplicate_is_a_noop(self):
        s = Store()
        self.assertTrue(s.add("notes", note("n1", "S1", "Meet at gate", "2026-12-14T08:00+05:30")))
        self.assertFalse(s.add("notes", note("n1", "S1", "Meet at gate", "2026-12-14T08:00+05:30")))
        self.assertEqual([n.text for n in s.notes_of("TW", "S1")], ["Meet at gate"])
        self.assertEqual((s.duplicates, s.updates), (1, 0))

    def test_same_id_with_new_content_replaces_the_old_record(self):
        s = Store()
        s.add("notes", note("n1", "S1", "Meet at gate", "2026-12-14T08:00+05:30"))
        self.assertTrue(s.add("notes", note("n1", "S1", "Meet at dock", "2026-12-14T08:00+05:30")))
        self.assertEqual([n.text for n in s.notes_of("TW", "S1")], ["Meet at dock"])
        self.assertEqual(s.updates, 1)

    def test_update_that_changes_the_owner_moves_the_note(self):
        s = Store()
        s.add("notes", note("n1", "S1", "Hi", "2026-12-14T08:00+05:30"))
        s.add("notes", note("n1", "S2", "Hi", "2026-12-14T08:00+05:30"))
        self.assertEqual(s.notes_of("TW", "S1"), [])
        self.assertEqual([n.id for n in s.notes_of("TW", "S2")], ["n1"])


class StoreIndexTest(unittest.TestCase):
    def test_email_lookup_is_case_insensitive_and_per_org(self):
        s = Store()
        s.add("aliases", alias("a1", "S1", "Mira.Sen@X", "2026-12-14T00:00+05:30"))
        s.add("aliases", alias("a2", "Z1", "mira.sen@x", "2026-12-14T00:00+05:30", org="ZZ"))
        self.assertEqual([a.id for a in s.aliases_with_email("TW", "MIRA.SEN@x")], ["a1"])
        self.assertEqual([a.id for a in s.aliases_with_email("ZZ", "mira.sen@x")], ["a2"])

    def test_is_active(self):
        s = Store()
        s.add("staff", staff("r1", "S1", True))
        s.add("staff", staff("r2", "S2", False))
        self.assertEqual((s.is_active("TW", "S1"), s.is_active("TW", "S2"), s.is_active("TW", "S9")),
                         (True, False, False))

    def test_dispatch_is_keyed_by_org_trip_and_day(self):
        s = Store()
        s.add("dispatch", dispatch("d1", "tripA", "sheet", "approved", 1, "2026-12-14T08:00+05:30", 3))
        s.add("dispatch", dispatch("d2", "tripA", "sheet", "approved", 1, "2026-12-13T08:00+05:30", 3, day="2026-12-13"))
        s.add("dispatch", dispatch("d3", "tripA", "sheet", "approved", 1, "2026-12-14T08:00+05:30", 3, org="ZZ"))
        self.assertEqual([d.id for d in s.dispatch_for("TW", "tripA", "2026-12-14")], ["d1"])

    def test_mail_is_filed_under_the_staff_owning_the_address_at_sent_time(self):
        s = Store()
        s.add("aliases", alias("a1", "S1", "e@x", "2026-12-14T08:00+05:30", "2026-12-14T08:50+05:30"))
        s.add("aliases", alias("a2", "S2", "e@x", "2026-12-14T08:50+05:30"))
        s.add("mail", mail("m1", "E@X", "2026-12-14T08:40+05:30", "2026-12-14T08:55+05:30",
                           "Pass 1 | Board tripA | 2026-12-14"))
        (found, via), = s.mails_resolved_to("TW", "S1")
        self.assertEqual((found.id, via.id), ("m1", "a1"))
        self.assertEqual(s.mails_resolved_to("TW", "S2"), [])

    def test_ambiguous_recipient_belongs_to_nobody(self):
        s = Store()
        s.add("aliases", alias("a1", "S1", "e@x", "2026-12-14T08:00+05:30"))
        s.add("aliases", alias("a2", "S2", "e@x", "2026-12-14T08:00+05:30"))
        s.add("mail", mail("m1", "e@x", "2026-12-14T08:40+05:30", "2026-12-14T08:41+05:30", "Pass 1 | Cancel | 2026-12-14"))
        self.assertEqual(s.mails_resolved_to("TW", "S1") + s.mails_resolved_to("TW", "S2"), [])

    def test_alias_arriving_after_the_mail_still_claims_it(self):
        s = Store()
        s.add("mail", mail("m1", "e@x", "2026-12-14T08:40+05:30", "2026-12-14T08:41+05:30", "Pass 1 | Cancel | 2026-12-14"))
        self.assertEqual(s.mails_resolved_to("TW", "S1"), [])
        s.add("aliases", alias("a1", "S1", "e@x", "2026-12-14T08:00+05:30"))
        self.assertEqual([m.id for m, _ in s.mails_resolved_to("TW", "S1")], ["m1"])

    def test_alias_update_moves_the_mail_to_the_new_owner(self):
        s = Store()
        s.add("aliases", alias("a1", "S1", "e@x", "2026-12-14T08:00+05:30"))
        s.add("mail", mail("m1", "e@x", "2026-12-14T08:40+05:30", "2026-12-14T08:41+05:30", "Pass 1 | Cancel | 2026-12-14"))
        s.add("aliases", alias("a1", "S2", "e@x", "2026-12-14T08:00+05:30"))
        self.assertEqual(s.mails_resolved_to("TW", "S1"), [])
        self.assertEqual([m.id for m, _ in s.mails_resolved_to("TW", "S2")], ["m1"])


class LoadStoreTest(unittest.TestCase):
    def test_load_reads_every_table_skips_blank_lines_and_counts_duplicates(self):
        with tempfile.TemporaryDirectory() as folder:
            note_line = json.dumps(note("n1", "S1", "Hi", "2026-12-14T08:00+05:30"))
            files = {"notes": note_line + "\n\n" + note_line + "\n",
                     "staff": json.dumps(staff("r1", "S1")) + "\n"}
            for name in ("aliases", "dispatch", "mail", "notes", "staff"):
                (Path(folder) / (name + ".jsonl")).write_text(files.get(name, ""), encoding="utf-8")
            s = load_store(Path(folder))
            self.assertEqual(len(s.notes_of("TW", "S1")), 1)
            self.assertTrue(s.is_active("TW", "S1"))
            self.assertEqual(s.duplicates, 1)


class DispatchDepartureTest(unittest.TestCase):
    def test_departure_time_of_the_trip_is_kept_from_the_raw_row(self):
        store = Store()
        store.add("dispatch", dispatch("d1", "tripA", "sheet", "approved", 2, "2026-12-14T08:00+05:30", 7))
        self.assertEqual(store.dispatch_for("TW", "tripA", "2026-12-14")[0].departure, "09:10")


if __name__ == "__main__":
    unittest.main()
