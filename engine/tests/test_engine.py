"""Engine: identity, passage, decision and note rules on small hand-written fixtures."""
import unittest
from typing import Optional

from mira.engine import answer, parse_question
from mira.store import Store
from tests.fixtures import alias, dispatch, mail, note, question, staff

DAY_START = "2026-12-14T00:00+05:30"
NULL_ROW = {"identity": None, "passage": None, "decision": None, "note": None}


def build(**tables) -> Store:
    store = Store()
    for name in ("staff", "aliases", "mail", "dispatch", "notes"):
        for raw in tables.get(name, []):
            store.add(name, raw)
    return store


def base(**extra) -> dict:
    """One active rider S1 with alias a1 (mira@x) from midnight."""
    tables = {"staff": [staff("r1", "S1")], "aliases": [alias("a1", "S1", "mira@x", DAY_START)]}
    tables.update(extra)
    return tables


def ask(tables: dict, at: str = "2026-12-14T08:52+05:30", login: str = "mira@x", org: str = "TW") -> dict:
    return answer(build(**tables), parse_question(question("q1", login, at, org))).to_row()


def ticket_mail(id: str, line: str, sent: str = "2026-12-14T08:00+05:30",
                received: Optional[str] = None, **kw) -> dict:
    return mail(id, kw.pop("to", "mira@x"), sent, received or sent, line, **kw)


def sheet(id: str, rev: int, at: str = "2026-12-14T08:00+05:30", gate: int = 3, status: str = "approved", **kw) -> dict:
    return dispatch(id, kw.pop("trip", "tripA"), "sheet", status, rev, at, gate, **kw)


def marshal(id: str, rev: int, at: str = "2026-12-14T08:00+05:30", gate: int = 3, **kw) -> dict:
    return dispatch(id, kw.pop("trip", "tripA"), "marshal", "confirmed", rev, at, gate, **kw)


BOARD_A = "Pass 5 | Board tripA | 2026-12-14"


class IdentityTest(unittest.TestCase):
    def test_uppercase_login_matches_lowercase_alias(self):
        self.assertEqual(ask(base(), login="MIRA@X")["identity"], {"staff": "S1", "alias": "a1"})

    def test_unknown_login_nulls_every_group(self):
        self.assertEqual(ask(base(mail=[ticket_mail("m1", BOARD_A)]), login="nobody@x"), NULL_ROW)

    def test_inactive_staff_nulls_every_group(self):
        tables = base(mail=[ticket_mail("m1", BOARD_A)])
        tables["staff"] = [staff("r1", "S1", active=False)]
        self.assertEqual(ask(tables), NULL_ROW)

    def test_two_matching_rows_null_every_group(self):
        tables = base(mail=[ticket_mail("m1", BOARD_A)])
        tables["aliases"].append(alias("a2", "S2", "mira@x", DAY_START))
        tables["staff"].append(staff("r2", "S2"))
        self.assertEqual(ask(tables), NULL_ROW)

    def test_other_organisation_alias_does_not_collide(self):
        tables = base()
        tables["aliases"].append(alias("z1", "Z9", "mira@x", DAY_START, org="ZZ"))
        tables["staff"].append(staff("rz", "Z9", org="ZZ"))
        self.assertEqual(ask(tables)["identity"], {"staff": "S1", "alias": "a1"})

    def test_alias_start_is_inclusive(self):
        self.assertEqual(ask(base(), at="2026-12-14T00:00+05:30")["identity"], {"staff": "S1", "alias": "a1"})

    def test_alias_end_is_exclusive(self):
        tables = base()
        tables["aliases"] = [alias("a1", "S1", "mira@x", DAY_START, "2026-12-14T08:52+05:30")]
        self.assertEqual(ask(tables, at="2026-12-14T08:52+05:30"), NULL_ROW)
        self.assertEqual(ask(tables, at="2026-12-14T08:51+05:30")["identity"], {"staff": "S1", "alias": "a1"})


class PassageTest(unittest.TestCase):
    def passage(self, mails, **kw):
        return ask(base(mail=mails), **kw)["passage"]

    def test_highest_pass_number_wins_numerically(self):
        got = self.passage([ticket_mail("m9", "Pass 9 | Board tripA | 2026-12-14"),
                            ticket_mail("m10", "Pass 10 | Board tripB | 2026-12-14")])
        self.assertEqual(got, {"mail": "m10", "alias": "a1", "trip": "tripB"})

    def test_tied_pass_number_goes_to_latest_sent(self):
        got = self.passage([ticket_mail("m1", "Pass 5 | Board tripA | 2026-12-14", sent="2026-12-14T08:00+05:30"),
                            ticket_mail("m2", "Pass 5 | Board tripB | 2026-12-14", sent="2026-12-14T08:10+05:30")])
        self.assertEqual(got["mail"], "m2")

    def test_lookalike_sender_never_counts(self):
        got = self.passage([ticket_mail("m1", "Pass 3 | Board tripA | 2026-12-14"),
                            ticket_mail("m2", "Pass 8 | Board tripB | 2026-12-14", sender="tickets@tamarind-ops.example")])
        self.assertEqual(got["mail"], "m1")

    def test_rumour_forward_never_counts(self):
        got = self.passage([ticket_mail("m1", "Pass 8 | Board tripB | 2026-12-14", sender="dispatch-chat@works.example")])
        self.assertIsNone(got)

    def test_official_sender_matches_in_any_case(self):
        got = self.passage([ticket_mail("m1", BOARD_A, sender="Tickets@Tamarind.Example")])
        self.assertEqual(got["mail"], "m1")

    def test_pass_dated_for_the_13th_does_not_count(self):
        self.assertIsNone(self.passage([ticket_mail("m1", "Pass 5 | Board tripA | 2026-12-13")]))

    def test_malformed_first_line_does_not_count(self):
        self.assertIsNone(self.passage([ticket_mail("m1", "Hello Pass 5 | Board tripA | 2026-12-14")]))

    def test_mail_received_after_question_time_is_unseen(self):
        late = ticket_mail("m1", BOARD_A, sent="2026-12-14T08:00+05:30", received="2026-12-14T08:53+05:30")
        self.assertIsNone(self.passage([late], at="2026-12-14T08:52+05:30"))

    def test_mail_received_exactly_at_question_time_counts(self):
        edge = ticket_mail("m1", BOARD_A, sent="2026-12-14T08:00+05:30", received="2026-12-14T08:52+05:30")
        self.assertEqual(self.passage([edge], at="2026-12-14T08:52+05:30")["mail"], "m1")

    def test_mail_sent_after_question_time_is_unseen(self):
        future = ticket_mail("m1", BOARD_A, sent="2026-12-14T08:53+05:30", received="2026-12-14T08:53+05:30")
        self.assertIsNone(self.passage([future], at="2026-12-14T08:52+05:30"))

    def test_mail_of_another_organisation_is_ignored(self):
        self.assertIsNone(self.passage([ticket_mail("m1", BOARD_A, org="ZZ")]))

    def test_old_address_still_counts_when_it_belonged_to_the_rider_at_sent_time(self):
        tables = base(mail=[ticket_mail("m1", BOARD_A, to="old@x", sent="2026-12-14T08:00+05:30",
                                        received="2026-12-14T08:40+05:30")])
        tables["aliases"] = [alias("a1", "S1", "mira@x", DAY_START),
                             alias("a0", "S1", "old@x", DAY_START, "2026-12-14T08:30+05:30"),
                             alias("a9", "S2", "old@x", "2026-12-14T08:30+05:30")]
        self.assertEqual(ask(tables)["passage"], {"mail": "m1", "alias": "a0", "trip": "tripA"})

    def test_address_that_belonged_to_someone_else_at_sent_time_does_not_count(self):
        tables = base(mail=[ticket_mail("m1", BOARD_A, to="shared@x", sent="2026-12-14T08:00+05:30")])
        tables["aliases"] = [alias("a1", "S1", "mira@x", DAY_START),
                             alias("a8", "S2", "shared@x", DAY_START, "2026-12-14T08:30+05:30"),
                             alias("a9", "S1", "shared@x", "2026-12-14T08:30+05:30")]
        self.assertIsNone(ask(tables)["passage"])

    def test_cancel_keeps_the_proof_but_has_no_trip_and_nulls_decision_and_note(self):
        tables = base(mail=[ticket_mail("m1", "Pass 5 | Board tripA | 2026-12-14"),
                            ticket_mail("m2", "Pass 6 | Cancel | 2026-12-14")],
                      dispatch=[sheet("d1", 1)],
                      notes=[note("n1", "S1", "Bring badge", "2026-12-14T08:00+05:30")])
        row = ask(tables)
        self.assertEqual(row["passage"], {"mail": "m2", "alias": "a1", "trip": None})
        self.assertEqual((row["decision"], row["note"]), (None, None))

    def test_no_pass_keeps_identity_and_nulls_the_rest(self):
        self.assertEqual(ask(base()),
                         {"identity": {"staff": "S1", "alias": "a1"}, "passage": None, "decision": None, "note": None})


class DecisionTest(unittest.TestCase):
    def decision(self, rows, at="2026-12-14T08:52+05:30"):
        return ask(base(mail=[ticket_mail("m1", BOARD_A)], dispatch=rows), at=at)["decision"]

    def test_sheet_and_agreeing_marshal_give_the_gate(self):
        got = self.decision([sheet("d1", 2, gate=7), marshal("d2", 4, gate=7)])
        self.assertEqual(got, {"route": "R009", "gate": 7, "sheet": "d1", "marshal": "d2"})

    def test_sheet_without_marshal_has_null_gate(self):
        self.assertEqual(self.decision([sheet("d1", 2, gate=7)]),
                         {"route": "R009", "gate": None, "sheet": "d1", "marshal": None})

    def test_disagreeing_marshal_nulls_gate_but_both_ids_are_returned(self):
        got = self.decision([sheet("d1", 2, gate=7), marshal("d2", 4, gate=5)])
        self.assertEqual(got, {"route": "R009", "gate": None, "sheet": "d1", "marshal": "d2"})

    def test_draft_sheet_is_ignored_even_with_higher_revision(self):
        got = self.decision([sheet("d1", 2, gate=7), sheet("d2", 9, gate=1, status="draft")])
        self.assertEqual(got["sheet"], "d1")

    def test_highest_sheet_revision_wins(self):
        got = self.decision([sheet("d1", 2, gate=7, route="R001"), sheet("d2", 3, gate=4, route="R002")])
        self.assertEqual((got["sheet"], got["route"]), ("d2", "R002"))

    def test_tied_revision_goes_to_later_posting(self):
        got = self.decision([sheet("d1", 3, at="2026-12-14T08:10+05:30"), sheet("d2", 3, at="2026-12-14T08:20+05:30")])
        self.assertEqual(got["sheet"], "d2")

    def test_highest_marshal_revision_wins_independently_of_sheet(self):
        got = self.decision([sheet("d1", 1, gate=7), marshal("d2", 2, gate=5), marshal("d3", 3, gate=7)])
        self.assertEqual((got["marshal"], got["gate"]), ("d3", 7))

    def test_marshal_access_end_is_exclusive(self):
        rows = [sheet("d1", 1, gate=7), marshal("d2", 2, gate=7, access_ends="2026-12-14T08:52+05:30")]
        self.assertIsNone(self.decision(rows, at="2026-12-14T08:52+05:30")["marshal"])
        self.assertEqual(self.decision(rows, at="2026-12-14T08:51+05:30")["marshal"], "d2")

    def test_expired_higher_marshal_falls_back_to_older_one(self):
        rows = [sheet("d1", 1, gate=7), marshal("d2", 2, gate=7),
                marshal("d3", 5, gate=1, access_ends="2026-12-14T08:50+05:30")]
        self.assertEqual(self.decision(rows)["marshal"], "d2")

    def test_posting_time_is_inclusive_and_future_postings_are_unseen(self):
        rows = [sheet("d1", 1, at="2026-12-14T08:52+05:30"), sheet("d2", 2, at="2026-12-14T08:53+05:30")]
        self.assertEqual(self.decision(rows)["sheet"], "d1")

    def test_dispatch_of_another_day_is_ignored(self):
        self.assertIsNone(self.decision([sheet("d1", 1, day="2026-12-13")]))

    def test_dispatch_of_another_organisation_is_ignored(self):
        self.assertIsNone(self.decision([sheet("d1", 1, org="ZZ")]))

    def test_dispatch_of_another_trip_is_ignored(self):
        self.assertIsNone(self.decision([sheet("d1", 1, trip="tripB")]))

    def test_no_sheet_means_null_decision_but_note_is_still_answered(self):
        tables = base(mail=[ticket_mail("m1", BOARD_A)], notes=[note("n1", "S1", "Hi", "2026-12-14T08:00+05:30")])
        row = ask(tables)
        self.assertIsNone(row["decision"])
        self.assertEqual(row["note"], {"source": "n1", "text": "Hi"})


class NoteTest(unittest.TestCase):
    def note_for(self, notes, at="2026-12-14T08:52+05:30"):
        return ask(base(mail=[ticket_mail("m1", BOARD_A)], notes=notes), at=at)["note"]

    def test_latest_start_wins(self):
        got = self.note_for([note("n1", "S1", "old", "2026-12-14T08:10+05:30"),
                             note("n2", "S1", "new", "2026-12-14T08:20+05:30")])
        self.assertEqual(got, {"source": "n2", "text": "new"})

    def test_note_forgotten_exactly_at_question_time_is_gone(self):
        self.assertIsNone(self.note_for([note("n1", "S1", "x", "2026-12-14T08:00+05:30", "2026-12-14T08:52+05:30")]))

    def test_note_forgotten_later_is_still_visible(self):
        got = self.note_for([note("n1", "S1", "x", "2026-12-14T08:00+05:30", "2026-12-14T08:53+05:30")])
        self.assertEqual(got["source"], "n1")

    def test_forgotten_newer_note_falls_back_to_older_one(self):
        got = self.note_for([note("n1", "S1", "keep", "2026-12-14T08:10+05:30"),
                             note("n2", "S1", "gone", "2026-12-14T08:20+05:30", "2026-12-14T08:30+05:30")])
        self.assertEqual(got, {"source": "n1", "text": "keep"})

    def test_note_start_is_inclusive_and_future_notes_are_unseen(self):
        self.assertEqual(self.note_for([note("n1", "S1", "x", "2026-12-14T08:52+05:30")])["source"], "n1")
        self.assertIsNone(self.note_for([note("n1", "S1", "x", "2026-12-14T08:53+05:30")]))

    def test_other_riders_and_other_organisations_notes_are_ignored(self):
        self.assertIsNone(self.note_for([note("n1", "S2", "x", "2026-12-14T08:00+05:30"),
                                         note("n2", "S1", "x", "2026-12-14T08:00+05:30", org="ZZ")]))


class EvidenceTest(unittest.TestCase):
    def test_rejected_lookalike_and_draft_sheet_are_reported_with_reasons(self):
        tables = base(
            mail=[ticket_mail("m1", BOARD_A),
                  ticket_mail("m2", "Pass 8 | Board tripB | 2026-12-14", sender="tickets@tamarind-ops.example")],
            dispatch=[sheet("d1", 1), sheet("d2", 9, status="draft")])
        result = answer(build(**tables), parse_question(question("q1", "mira@x", "2026-12-14T08:52+05:30")))
        found = {(r.kind, r.record.id): r.reason for r in result.rejected}
        self.assertEqual(found, {("mail", "m2"): "not sent by the official ticket address",
                                 ("dispatch", "d2"): "sheet is not approved"})

    def test_records_not_yet_visible_are_never_reported_as_rejected(self):
        # Breaks if a rule records future mail or postings as rejections: the explain
        # trace would then reveal events after the question time (GUIDE forbids this).
        tables = base(
            mail=[ticket_mail("m1", BOARD_A),
                  ticket_mail("m_sent_later", "Pass 17 | Board tripB | 2026-12-14", sent="2026-12-14T08:59+05:30"),
                  ticket_mail("m_arrives_later", "Pass 16 | Board tripB | 2026-12-14",
                              sent="2026-12-14T08:10+05:30", received="2026-12-14T08:58+05:30"),
                  ticket_mail("m_lookalike_later", "Pass 15 | Board tripB | 2026-12-14",
                              sent="2026-12-14T08:55+05:30", sender="tickets@tamarind-ops.example")],
            dispatch=[sheet("d1", 1), sheet("d_later", 9, at="2026-12-14T08:53+05:30"),
                      sheet("d_draft_later", 10, at="2026-12-14T08:53+05:30", status="draft")])
        result = answer(build(**tables), parse_question(question("q1", "mira@x", "2026-12-14T08:52+05:30")))
        self.assertEqual([r.record.id for r in result.rejected], [])

    def test_forgotten_notes_leave_no_trace_in_the_evidence(self):
        tables = base(mail=[ticket_mail("m1", BOARD_A)],
                      notes=[note("n1", "S1", "secret", "2026-12-14T08:00+05:30", "2026-12-14T08:30+05:30")])
        result = answer(build(**tables), parse_question(question("q1", "mira@x", "2026-12-14T08:52+05:30")))
        self.assertNotIn("secret", repr(result))


if __name__ == "__main__":
    unittest.main()
