"""Memory: two clocks, trust tiers, consensus gate state, provable forgetting, isolation, idempotency."""
import dataclasses
import hashlib
import unittest

from mira.memory import FutureError, Memory
from mira.timeutil import parse_time
from tests.fixtures import alias, mail, staff
from tests.test_engine import BOARD_A, base, build, marshal, note, sheet, ticket_mail

S1 = ("TW", "S1")
TRIP_A = ("TW", "tripA", "2026-12-14")


def at(hhmm: str):
    return parse_time("2026-12-14T" + hhmm + "+05:30")


def memory(**tables) -> Memory:
    return Memory.from_store(build(**base(**tables)))


def contains(obj, needle: str, seen=None) -> bool:
    """Walk any object graph looking for a string (used to prove forgotten text is gone)."""
    seen = set() if seen is None else seen
    if id(obj) in seen:
        return False
    seen.add(id(obj))
    if isinstance(obj, str):
        return needle in obj
    if isinstance(obj, dict):
        return any(contains(k, needle, seen) or contains(v, needle, seen) for k, v in obj.items())
    if isinstance(obj, (list, tuple, set, frozenset)):
        return any(contains(item, needle, seen) for item in obj)
    if dataclasses.is_dataclass(obj) and not isinstance(obj, type):
        return any(contains(getattr(obj, f.name), needle, seen) for f in dataclasses.fields(obj))
    if hasattr(obj, "__dict__"):
        return contains(vars(obj), needle, seen)
    return False


class TwoClockRecallTest(unittest.TestCase):
    def setUp(self):
        self.mem = memory(mail=[ticket_mail("m1", BOARD_A, sent="2026-12-14T08:00+05:30",
                                            received="2026-12-14T08:50+05:30")])

    def recall(self, as_of, known_by):
        return [f.id for f in self.mem.recall(S1, "ticket", at(as_of), at(known_by))]

    def test_mail_sent_before_as_of_but_received_after_known_by_is_not_known_yet(self):
        self.assertEqual(self.recall("08:30", "08:40"), [])

    def test_the_same_mail_is_recalled_once_it_has_been_received(self):
        self.assertEqual(self.recall("08:30", "08:50"), ["m1"])

    def test_mail_not_yet_sent_at_as_of_is_not_true_then(self):
        self.assertEqual(self.recall("07:59", "08:55"), [])

    def test_as_of_after_known_by_is_rejected_as_future(self):
        with self.assertRaises(FutureError):
            self.mem.recall(S1, "ticket", at("08:55"), at("08:52"))


class RecallShapeTest(unittest.TestCase):
    def test_every_fact_carries_its_source_record_id_kind_and_trust(self):
        mem = memory(mail=[ticket_mail("m1", BOARD_A)], dispatch=[sheet("d1", 2, gate=7)])
        ticket = mem.recall(S1, "ticket", at("08:52"), at("08:52"))[0]
        self.assertEqual((ticket.id, ticket.kind, ticket.trust, ticket.subject), ("m1", "ticket", "official", S1))
        self.assertEqual(ticket.value, {"mail": "m1", "alias": "a1", "pass_no": 5, "trip": "tripA",
                                        "day": "2026-12-14", "cancelled": False})
        sheet_fact = mem.recall(TRIP_A, "sheet", at("08:52"), at("08:52"))[0]
        self.assertEqual((sheet_fact.id, sheet_fact.trust, sheet_fact.value["gate"]), ("d1", "official", 7))

    def test_alias_fact_is_valid_over_the_alias_interval(self):
        mem = memory()
        self.assertEqual([f.id for f in mem.recall(S1, "alias", at("08:52"), at("08:52"))], ["a1"])

    def test_dispatch_expires_at_access_ends_exclusive(self):
        mem = memory(dispatch=[marshal("d2", 4, gate=7, access_ends="2026-12-14T08:52+05:30")])
        self.assertEqual(len(mem.recall(TRIP_A, "marshal", at("08:51"), at("08:51"))), 1)
        self.assertEqual(mem.recall(TRIP_A, "marshal", at("08:52"), at("08:52")), [])


class GateStateTest(unittest.TestCase):
    def state(self, dispatch, hhmm="08:52", **extra):
        return memory(dispatch=dispatch, **extra).gate_state("TW", "tripA", "2026-12-14", at(hhmm), at(hhmm))

    def test_sheet_and_marshal_agreeing_is_confirmed_with_both_ids(self):
        state = self.state([sheet("d1", 2, gate=7), marshal("d2", 4, gate=7)])
        self.assertEqual((state.state, state.gate, state.sheet.id, state.marshal.id), ("confirmed", 7, "d1", "d2"))

    def test_sheet_and_marshal_disagreeing_is_conflicting_and_names_no_gate(self):
        state = self.state([sheet("d1", 2, gate=7), marshal("d2", 4, gate=5)])
        self.assertEqual((state.state, state.gate, state.sheet.gate, state.marshal.gate), ("conflicting", None, 7, 5))

    def test_sheet_without_marshal_is_unconfirmed(self):
        state = self.state([sheet("d1", 2, gate=7)])
        self.assertEqual((state.state, state.gate, state.sheet.id, state.marshal), ("unconfirmed", None, "d1", None))

    def test_no_sheet_is_unknown(self):
        self.assertEqual(self.state([marshal("d2", 4, gate=7)]).state, "unknown")

    def test_draft_sheet_never_confirms_a_gate(self):
        state = self.state([sheet("d1", 2, gate=7, status="draft"), marshal("d2", 4, gate=7)])
        self.assertEqual((state.state, state.gate), ("unknown", None))

    def test_a_posting_after_as_of_is_not_used(self):
        state = self.state([sheet("d1", 2, gate=7), marshal("d2", 4, at="2026-12-14T08:53+05:30", gate=7)])
        self.assertEqual(state.state, "unconfirmed")

    def test_route_and_departure_come_from_the_sheet(self):
        state = self.state([sheet("d1", 2, gate=7)])
        self.assertEqual((state.sheet.route, state.sheet.departure), ("R009", "09:10"))


class TrustTest(unittest.TestCase):
    def test_forwarded_rumour_is_stored_as_unverified_parsed_fields_and_never_changes_the_gate_state(self):
        rumour = mail("r1", "mira@x", "2026-12-14T08:40+05:30", "2026-12-14T08:41+05:30",
                      "Please check today's board. I heard Gate 8.", sender="dispatch-chat@works.example")
        mem = memory(mail=[rumour], dispatch=[sheet("d1", 2, gate=7)])
        seen = mem.recall(S1, "rumour", at("08:52"), at("08:52"))[0]
        self.assertEqual((seen.id, seen.trust, seen.value),
                         ("r1", "unverified", {"sender": "dispatch-chat@works.example", "claimed_gate": 8}))
        state = mem.gate_state("TW", "tripA", "2026-12-14", at("08:52"), at("08:52"))
        self.assertEqual((state.state, state.gate), ("unconfirmed", None))

    def test_look_alike_sender_is_a_rumour_not_a_ticket(self):
        fake = ticket_mail("m9", "Pass 9 | Board tripB | 2026-12-14", sender="tickets@tamarind-ops.example")
        mem = memory(mail=[fake])
        self.assertEqual(mem.recall(S1, "ticket", at("08:52"), at("08:52")), [])
        self.assertEqual([f.id for f in mem.recall(S1, "rumour", at("08:52"), at("08:52"))], ["m9"])

    def test_draft_sheet_is_kept_as_unverified(self):
        mem = memory(dispatch=[sheet("d1", 2, status="draft")])
        self.assertEqual([(f.id, f.trust) for f in mem.recall(TRIP_A, "sheet", at("08:52"), at("08:52"))],
                         [("d1", "unverified")])

    def test_email_bodies_are_never_stored_in_fact_values(self):
        mem = memory(mail=[ticket_mail("m1", BOARD_A)])
        fact = mem.recall(S1, "ticket", at("08:52"), at("08:52"))[0]
        self.assertFalse(contains(fact.value, "Hello, your shuttle"))


class ViewTest(unittest.TestCase):
    def test_view_gives_the_riders_ticket_gate_note_and_ignored_items_at_as_of(self):
        rumour = mail("r1", "mira@x", "2026-12-14T08:40+05:30", "2026-12-14T08:41+05:30",
                      "I heard Gate 9.", sender="dispatch-chat@works.example")
        mem = memory(mail=[ticket_mail("m1", BOARD_A), rumour],
                     dispatch=[sheet("d1", 2, gate=7), marshal("d2", 4, gate=7),
                               sheet("d3", 9, gate=3, status="draft")],
                     notes=[note("n1", "S1", "Meet under the clock", "2026-12-14T08:10+05:30")])
        view = mem.view("TW", "S1", at("08:52"))
        self.assertEqual(view.ticket(at("08:52")).mail.id, "m1")
        self.assertEqual(view.gate(at("08:52")).gate, 7)
        self.assertEqual(view.note(at("08:52")).id, "n1")
        self.assertEqual(sorted((f.id, f.trust) for f in view.ignored(at("08:52"))),
                         [("d3", "unverified"), ("r1", "unverified")])

    def test_view_without_a_trip_has_no_gate_state(self):
        mem = memory(mail=[ticket_mail("m1", "Pass 6 | Cancel | 2026-12-14")], dispatch=[sheet("d1", 2, gate=7)])
        self.assertEqual(mem.view("TW", "S1", at("08:52")).gate(at("08:52")).state, "unknown")

    def test_view_shows_no_note_when_the_rider_has_no_trip_like_the_engine(self):
        mem = memory(mail=[ticket_mail("m1", "Pass 6 | Cancel | 2026-12-14")],
                     notes=[note("n1", "S1", "Meet", "2026-12-14T08:10+05:30")])
        self.assertIsNone(mem.view("TW", "S1", at("08:52")).note(at("08:52")))

    def test_view_never_shows_a_draft_posted_after_as_of(self):
        mem = memory(mail=[ticket_mail("m1", BOARD_A)],
                     dispatch=[sheet("d1", 2), sheet("d3", 9, at="2026-12-14T08:53+05:30", status="draft")])
        self.assertEqual(mem.view("TW", "S1", at("08:52")).ignored(at("08:52")), [])

    def test_view_rejects_as_of_after_its_known_by(self):
        with self.assertRaises(FutureError):
            memory().view("TW", "S1", at("08:52")).ticket(at("08:53"))

    def test_highest_pass_wins_among_recalled_tickets(self):
        mem = memory(mail=[ticket_mail("m1", BOARD_A), ticket_mail("m2", "Pass 8 | Board tripB | 2026-12-14")])
        self.assertEqual(mem.view("TW", "S1", at("08:52")).ticket(at("08:52")).ticket.trip, "tripB")


class IsolationTest(unittest.TestCase):
    def setUp(self):
        tables = base(mail=[ticket_mail("m1", BOARD_A)],
                      dispatch=[sheet("d1", 2, gate=7), sheet("zz1", 9, gate=1, org="ZZ"),
                                marshal("zz2", 9, gate=1, org="ZZ")],
                      notes=[note("n1", "S1", "mine", "2026-12-14T08:10+05:30"),
                             note("n2", "S2", "someone else", "2026-12-14T08:10+05:30"),
                             note("zn", "S1", "other org", "2026-12-14T08:10+05:30", org="ZZ")])
        tables["staff"] = tables["staff"] + [staff("zr1", "S1", org="ZZ")]
        self.mem = Memory.from_store(build(**tables))

    def test_same_trip_id_in_another_org_is_never_returned(self):
        state = self.mem.view("TW", "S1", at("08:52")).gate(at("08:52"))
        self.assertEqual((state.state, state.gate, state.sheet.id), ("unconfirmed", None, "d1"))

    def test_another_riders_note_is_never_returned(self):
        self.assertEqual(self.mem.view("TW", "S1", at("08:52")).note(at("08:52")).id, "n1")

    def test_other_org_note_with_same_staff_key_is_never_returned(self):
        self.assertEqual(self.mem.recall(("TW", "S1"), "note", at("08:52"), at("08:52"))[0].id, "n1")
        self.assertEqual([f.id for f in self.mem.recall(("ZZ", "S1"), "note", at("08:52"), at("08:52"))], ["zn"])


class ForgetTest(unittest.TestCase):
    TEXT = "Wait by the blue kiosk"

    def setUp(self):
        self.mem = memory(notes=[note("n1", "S1", self.TEXT, "2026-12-14T08:10+05:30")])

    def test_forget_hides_the_note_even_for_an_earlier_as_of(self):
        self.mem.forget_latest(S1, at("08:54"))
        self.assertEqual(self.mem.recall(S1, "note", at("08:20"), at("08:55")), [])
        self.assertIsNone(self.mem.note(S1, at("08:20"), at("08:55")))

    def test_tombstone_keeps_id_time_and_a_hash_of_the_text_not_the_text(self):
        receipt = self.mem.forget_latest(S1, at("08:54"))
        self.assertEqual((receipt.id, receipt.forgotten_at), ("n1", at("08:54")))
        self.assertEqual(receipt.sha256, hashlib.sha256(self.TEXT.encode()).hexdigest())
        self.assertEqual(self.mem.deletion_receipt("n1"), receipt)
        self.assertFalse(contains(receipt, "kiosk"))

    def test_the_text_is_gone_from_every_memory_structure(self):
        self.mem.forget_latest(S1, at("08:54"))
        self.assertFalse(contains(self.mem, "kiosk"))

    def test_forgetting_a_rider_with_no_note_does_nothing(self):
        self.assertIsNone(memory().forget_latest(S1, at("08:54")))

    def test_forgotten_note_is_not_resurrected_by_ingesting_it_again(self):
        self.mem.forget_latest(S1, at("08:54"))
        again = build(**base(notes=[note("n1", "S1", self.TEXT, "2026-12-14T08:10+05:30")]))
        self.assertFalse(self.mem.ingest(next(again.records("notes"))))
        self.assertFalse(contains(self.mem, "kiosk"))

    def test_input_forgot_time_hides_the_note_once_it_is_known_to_have_passed(self):
        mem = memory(notes=[note("n1", "S1", self.TEXT, "2026-12-14T08:10+05:30", "2026-12-14T08:30+05:30")])
        self.assertEqual(len(mem.recall(S1, "note", at("08:20"), at("08:25"))), 1)
        self.assertEqual(mem.recall(S1, "note", at("08:20"), at("08:30")), [])

    def test_withdrawn_fingerprints_cover_input_forgotten_notes_without_text(self):
        mem = memory(notes=[note("n1", "S1", self.TEXT, "2026-12-14T08:10+05:30", "2026-12-14T08:30+05:30")])
        prints = mem.withdrawn_fingerprints(S1, at("08:30"))
        self.assertEqual([p.words for p in prints], [5])
        self.assertEqual(mem.withdrawn_fingerprints(S1, at("08:29")), [])

    def test_forget_latest_targets_the_latest_started_note(self):
        mem = memory(mail=[ticket_mail("m1", BOARD_A)],
                     notes=[note("n1", "S1", "older", "2026-12-14T08:10+05:30"),
                            note("n2", "S1", "newer", "2026-12-14T08:20+05:30")])
        self.assertEqual(mem.forget_latest(S1, at("08:54")).id, "n2")
        self.assertEqual(mem.view("TW", "S1", at("08:55")).note(at("08:55")).id, "n1")


class IngestTest(unittest.TestCase):
    def test_identical_event_is_a_no_op(self):
        mem = memory(dispatch=[sheet("d1", 2, gate=7)])
        record = next(build(**base(dispatch=[sheet("d1", 2, gate=7)])).records("dispatch"))
        self.assertFalse(mem.ingest(record))
        self.assertEqual(len(mem.recall(TRIP_A, "sheet", at("08:52"), at("08:52"))), 1)

    def test_same_id_with_new_content_updates_only_that_subjects_partition(self):
        mem = memory(mail=[ticket_mail("m1", BOARD_A)], dispatch=[sheet("d1", 2, gate=7)])
        changed = next(build(**base(dispatch=[sheet("d1", 2, gate=9)])).records("dispatch"))
        self.assertTrue(mem.ingest(changed))
        self.assertEqual(mem.stats()["partitions_touched"], [TRIP_A])
        self.assertEqual(mem.recall(TRIP_A, "sheet", at("08:52"), at("08:52"))[0].value["gate"], 9)

    def test_a_new_record_touches_one_partition_and_counts_as_an_event(self):
        mem = memory()
        before = mem.stats()["events"]
        new = next(build(**base(notes=[note("n9", "S1", "hi", "2026-12-14T08:10+05:30")])).records("notes"))
        self.assertTrue(mem.ingest(new))
        self.assertEqual((mem.stats()["partitions_touched"], mem.stats()["events"]), ([S1], before + 1))


class StatsTest(unittest.TestCase):
    def test_lookups_hits_and_latency_percentiles_are_reported(self):
        mem = memory(mail=[ticket_mail("m1", BOARD_A)])
        mem.recall(S1, "ticket", at("08:52"), at("08:52"))
        mem.recall(S1, "note", at("08:52"), at("08:52"))
        stats = mem.stats()
        self.assertEqual((stats["lookups"], stats["hits"]), (2, 1))
        self.assertGreaterEqual(stats["recall_p95_us"], stats["recall_p50_us"])
        self.assertGreater(stats["recall_p95_us"], 0)


if __name__ == "__main__":
    unittest.main()
