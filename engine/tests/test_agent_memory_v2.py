"""Memory v2: episodes, self-correction, forking, the ledger of writes, context packing and the snapshot."""
import hashlib
import json
import unittest

from mira.episodes import Claim
from mira.ledger import verify_chain
from mira.memory import Memory
from mira.router import INTENT_RULES
from mira.timeutil import parse_time
from tests.test_agent_memory import contains
from tests.test_engine import BOARD_A, base, build, marshal, note, sheet, ticket_mail

NOTE_TEXT = "Wait by the blue kiosk"
QUESTION = "Which gate for my shift bus?"
QUESTION_HASH = hashlib.sha256(b"which gate for my shift bus").hexdigest()


def at(hhmm):
    return parse_time("2026-12-14T" + hhmm + "+05:30")


def rows(*, lapse_only=False):
    """Mira's trip: rev 4 pair (marshal ends 08:52), rev 5 sheet 08:52, rev 5 marshal 08:53, later and foreign rows."""
    found = [sheet("d1", 4, at="2026-12-14T08:20+05:30", gate=4),
             marshal("d2", 4, at="2026-12-14T08:21+05:30", gate=4, access_ends="2026-12-14T08:52+05:30")]
    if not lapse_only:
        found += [sheet("d3", 5, at="2026-12-14T08:52+05:30", gate=7),
                  marshal("d4", 5, at="2026-12-14T08:53+05:30", gate=7),
                  sheet("d6", 8, at="2026-12-14T09:10+05:30", gate=4),
                  sheet("dzz", 9, at="2026-12-14T08:30+05:30", gate=1, org="ZZ")]
    return found


def pilot(notes=None, **kw) -> Memory:
    tables = base(mail=[ticket_mail("m1", BOARD_A)], dispatch=rows(**kw),
                  notes=notes if notes is not None else [note("n1", "S1", NOTE_TEXT, "2026-12-14T08:41+05:30")])
    return Memory.from_store(build(**tables))


def told(mem, hhmm, kind, as_of=None, text=QUESTION):
    return mem.record_episode("TW", "S1", at(hhmm), at(as_of or hhmm), text, kind)


class EpisodeTest(unittest.TestCase):
    def test_an_episode_holds_the_claim_the_records_it_rests_on_and_only_a_hash_of_the_question(self):
        mem = pilot()
        episode = told(mem, "08:43", "gate")
        seed = "TW|S1|0|2026-12-14T08:43:00+05:30"
        self.assertEqual(episode.id, "e" + hashlib.sha256(seed.encode()).hexdigest()[:11])
        self.assertEqual(episode.claim, Claim("gate", 4, "R009"))
        self.assertEqual((episode.depends_on, episode.status, episode.superseded_by), (("m1", "d1", "d2"), "current", None))
        self.assertEqual(episode.to_json(), {
            "id": episode.id, "org": "TW", "staff": "S1", "asked_at": "2026-12-14T08:43+05:30",
            "as_of": "2026-12-14T08:43+05:30", "question_text_hash": QUESTION_HASH,
            "claim": {"kind": "gate", "gate": 4, "route": "R009"}, "depends_on": ["m1", "d1", "d2"],
            "status": "current", "superseded_by": None})
        self.assertFalse(contains(mem.episodes("TW", "S1"), "shift bus"))

    def test_a_no_gate_claim_rests_on_the_ticket_and_the_unconfirmed_sheet(self):
        episode = told(pilot(), "08:52", "no_gate")
        self.assertEqual((episode.claim, episode.depends_on), (Claim("no_gate"), ("m1", "d3")))

    def test_a_note_claim_rests_on_the_note_id(self):
        episode = told(pilot(), "08:50", "note", text="what is my note?")
        self.assertEqual((episode.claim, episode.depends_on), (Claim("note"), ("n1",)))

    def test_only_the_riders_own_episodes_are_reachable(self):
        mem = pilot()
        told(mem, "08:43", "gate")
        self.assertEqual(mem.episodes("TW", "S2"), [])
        self.assertEqual(mem.episodes("ZZ", "S1"), [])


class CorrectionTest(unittest.TestCase):
    def test_gate_4_at_08_43_is_corrected_at_08_52_citing_the_new_sheet(self):
        mem = pilot()
        first = told(mem, "08:43", "gate")
        notices = mem.review("TW", "S1", at("08:52"))
        self.assertEqual([n.to_json() for n in notices], [{
            "kind": "correction", "episode_id": first.id, "was": "Gate 4 at 08:43", "now": "not confirmed",
            "because": "sheet rev 5 posted 08:52", "fact_id": "d3",
            "text": "Heads up: at 08:43 I told you Gate 4. That changed at 08:52 (new transport sheet)."}])
        stale = mem.episodes("TW", "S1")[0]
        self.assertEqual((stale.status, stale.superseded_by), ("stale", "d3"))

    def test_once_shown_the_episode_is_corrected_and_the_notice_is_not_repeated(self):
        mem = pilot()
        told(mem, "08:43", "gate")
        mem.review("TW", "S1", at("08:52"))
        mem.mark_corrected("TW", "S1", at("08:52"))
        told(mem, "08:52", "no_gate")
        self.assertEqual([e.status for e in mem.episodes("TW", "S1")], ["corrected", "current"])
        self.assertEqual(mem.review("TW", "S1", at("08:52")), [])

    def test_not_confirmed_at_08_52_becomes_an_update_to_gate_7_at_08_53(self):
        mem = pilot()
        told(mem, "08:52", "no_gate")
        notices = mem.review("TW", "S1", at("08:53"))
        self.assertEqual([(n.kind, n.was, n.now, n.because, n.fact_id, n.text) for n in notices], [(
            "update", "not confirmed at 08:52", "Gate 7", "marshal rev 5 posted 08:53", "d4",
            "Update: Gate 7 is now confirmed.")])

    def test_moving_the_clock_back_never_corrects_an_answer_given_later(self):
        mem = pilot()
        told(mem, "08:53", "gate")
        self.assertEqual(mem.review("TW", "S1", at("08:43")), [])
        self.assertEqual(mem.episodes("TW", "S1")[0].status, "current")

    def test_a_still_true_claim_gets_no_notice(self):
        mem = pilot()
        told(mem, "08:43", "gate")
        self.assertEqual(mem.review("TW", "S1", at("08:51")), [])
        self.assertEqual(mem.episodes("TW", "S1")[0].status, "current")

    def test_a_marshal_that_merely_expires_is_named_as_the_cause(self):
        mem = pilot(lapse_only=True)
        told(mem, "08:43", "gate")
        notice = mem.review("TW", "S1", at("08:52"))[0]
        self.assertEqual((notice.fact_id, notice.because, notice.now), ("d2", "marshal rev 4 expired 08:52", "not confirmed"))
        self.assertEqual(notice.text, "Heads up: at 08:43 I told you Gate 4. That changed at 08:52 "
                                      "(marshal confirmation ended).")

    def test_one_gate_replaced_by_another_is_a_correction_naming_the_newest_record(self):
        rows_ = [sheet("d1", 4, at="2026-12-14T08:20+05:30", gate=4), marshal("d2", 4, at="2026-12-14T08:21+05:30", gate=4),
                 sheet("d3", 5, at="2026-12-14T08:52+05:30", gate=7), marshal("d4", 5, at="2026-12-14T08:53+05:30", gate=7)]
        mem = Memory.from_store(build(**base(mail=[ticket_mail("m1", BOARD_A)], dispatch=rows_)))
        told(mem, "08:43", "gate")
        notice = mem.review("TW", "S1", at("08:53"))[0]
        self.assertEqual((notice.kind, notice.now, notice.fact_id, notice.text), (
            "correction", "Gate 7", "d4", "Heads up: at 08:43 I told you Gate 4. That changed at 08:53 (marshal confirmation)."))

    def test_two_unchanged_episodes_about_the_same_thing_give_one_notice(self):
        mem = pilot()
        told(mem, "08:43", "gate")
        told(mem, "08:45", "gate")
        self.assertEqual(len(mem.review("TW", "S1", at("08:52"))), 1)
        self.assertEqual([e.status for e in mem.episodes("TW", "S1")], ["stale", "stale"])
        mem.mark_corrected("TW", "S1", at("08:52"))
        self.assertEqual([e.status for e in mem.episodes("TW", "S1")], ["corrected", "corrected"])

    def test_answers_about_the_past_are_history_and_never_go_stale(self):
        mem = pilot()
        told(mem, "08:53", "gate", as_of="08:43")
        self.assertEqual(mem.review("TW", "S1", at("08:54")), [])
        self.assertEqual(mem.episodes("TW", "S1")[0].status, "current")

    def test_a_note_that_the_data_forgets_is_corrected_without_its_text(self):
        mem = pilot(notes=[note("n1", "S1", NOTE_TEXT, "2026-12-14T08:41+05:30", "2026-12-14T08:50+05:30")])
        told(mem, "08:43", "note", text="what is my note?")
        notice = mem.review("TW", "S1", at("08:52"))[0]
        self.assertEqual((notice.kind, notice.was, notice.now, notice.because, notice.fact_id), (
            "correction", "your note at 08:43", "no note", "note withdrawn 08:50", "n1"))
        self.assertEqual(notice.text, "Heads up: at 08:43 I showed you your note. That changed at 08:50 (note withdrawn).")
        self.assertNotIn("kiosk", json.dumps(notice.to_json()))

    def test_a_new_note_after_none_is_an_update(self):
        mem = pilot(notes=[note("n1", "S1", NOTE_TEXT, "2026-12-14T08:50+05:30")])
        told(mem, "08:43", "no_note", text="what is my note?")
        self.assertEqual([(n.kind, n.text, n.fact_id) for n in mem.review("TW", "S1", at("08:52"))],
                         [("update", "Update: you have a note now.", "n1")])

    def test_forgetting_a_note_makes_its_episodes_stale_with_no_notice_ever(self):
        mem = pilot()
        told(mem, "08:50", "note", text="what is my note?")
        mem.forget_latest(("TW", "S1"), at("08:54"))
        episode = mem.episodes("TW", "S1")[0]
        self.assertEqual((episode.status, episode.superseded_by, episode.notice), ("stale", None, None))
        self.assertEqual(mem.review("TW", "S1", at("08:55")), [])
        mem.mark_corrected("TW", "S1", at("08:55"))
        self.assertEqual(mem.episodes("TW", "S1")[0].status, "stale")
        self.assertFalse(contains(mem, "kiosk"))


class LedgerOfWritesTest(unittest.TestCase):
    def test_every_ingest_episode_correction_and_forget_is_logged_and_the_chain_verifies(self):
        mem = pilot()   # 1 alias + 1 ticket + 6 dispatch rows + 1 note
        self.assertEqual([e.kind for e in mem.ledger.entries()], ["ingest"] * 9)
        told(mem, "08:43", "gate")
        mem.review("TW", "S1", at("08:52"))
        mem.mark_corrected("TW", "S1", at("08:52"))
        receipt = mem.forget_latest(("TW", "S1"), at("08:54"))
        kinds = [e.kind for e in mem.ledger.entries()][9:]
        self.assertEqual(kinds, ["episode", "correction", "corrected", "forget"])
        self.assertTrue(mem.ledger.verify()["ok"])
        self.assertEqual((receipt.ledger_seq, receipt.ledger_head), (12, mem.ledger.head))

    def test_a_repeated_identical_ingest_is_not_logged_twice(self):
        mem = pilot()
        before = len(mem.ledger)
        self.assertFalse(mem.ingest(next(build(**base(dispatch=rows())).records("dispatch"))))
        self.assertEqual(len(mem.ledger), before)

    def test_tampering_with_one_logged_write_breaks_verification_at_that_seq(self):
        mem = pilot()
        told(mem, "08:43", "gate")
        entries = list(mem.ledger.entries())
        self.assertTrue(verify_chain(entries)["ok"])
        entries[4] = entries[4]._replace(ref_id="d-forged")
        broken = verify_chain(entries)
        self.assertEqual((broken["ok"], broken["broken_at"]), (False, 4))

    def test_ledger_entries_never_hold_note_text(self):
        mem = pilot()
        mem.forget_latest(("TW", "S1"), at("08:54"))
        self.assertNotIn("kiosk", json.dumps([list(e) for e in mem.ledger.entries()]))


class ForkTest(unittest.TestCase):
    def test_a_fork_forgets_and_answers_without_touching_the_original(self):
        original = pilot()
        fork = original.fork()
        told(fork, "08:43", "gate")
        fork.forget_latest(("TW", "S1"), at("08:54"))
        self.assertEqual(original.episodes("TW", "S1"), [])
        self.assertEqual(original.view("TW", "S1", at("08:55")).note(at("08:55")).id, "n1")
        self.assertIsNone(fork.view("TW", "S1", at("08:55")).note(at("08:55")))
        self.assertEqual((len(original.ledger), len(fork.ledger)), (9, 11))

    def test_writing_to_the_original_after_the_fork_does_not_reach_the_fork(self):
        original = pilot()
        fork = original.fork()
        original.forget_latest(("TW", "S1"), at("08:54"))
        self.assertEqual(fork.view("TW", "S1", at("08:55")).note(at("08:55")).id, "n1")
        self.assertTrue(contains(fork, "kiosk"))
        self.assertFalse(contains(original, "kiosk"))


class PackTest(unittest.TestCase):
    def pack(self, hhmm="08:53", budget=600, mem=None):
        return (mem or pilot()).pack_context(("TW", "S1"), at(hhmm), budget)

    def test_priority_order_is_identity_ticket_gate_history_latest_first_then_note(self):
        packed = self.pack()
        self.assertEqual([i["id"] for i in packed["packed"]],
                         ["S1", "m1", "gate_state", "d4", "d3", "d2", "d1", "n1"])
        self.assertEqual((packed["dropped"], packed["budget"]), ([], 600))

    def test_gate_state_and_history_items_carry_only_parsed_fields(self):
        items = {i["id"]: i for i in self.pack()["packed"]}
        self.assertEqual(items["gate_state"], {"id": "gate_state", "kind": "gate", "state": "confirmed",
                                               "agreed_gate": 7, "route": "R009", "sheet": "d3", "marshal": "d4"})
        self.assertEqual(items["d3"], {"id": "d3", "kind": "history", "what": "sheet", "revision": 5, "gate": 7,
                                       "at": "2026-12-14T08:52+05:30", "superseded_by": None})

    def test_used_is_the_sum_of_estimated_tokens_and_never_exceeds_the_budget(self):
        packed = self.pack(budget=80)
        self.assertLessEqual(packed["used"], 80)
        self.assertEqual(packed["used"], sum(-(-len(json.dumps(i, sort_keys=True, separators=(",", ":"))) // 4)
                                             for i in packed["packed"]))

    def test_identity_costs_14_tokens_and_the_ticket_18(self):
        # {"id":"S1","kind":"identity","org":"TW","staff":"S1"} is 53 characters -> 14; the ticket item is 72 -> 18
        self.assertEqual(self.pack(budget=14)["used"], 14)
        packed = self.pack(budget=32)
        self.assertEqual(([i["id"] for i in packed["packed"]], packed["used"]), (["S1", "m1"], 32))
        self.assertEqual(packed["dropped"], ["gate_state", "d4", "d3", "d2", "d1", "n1"])

    def test_the_first_item_that_does_not_fit_ends_packing_so_nothing_lower_jumps_ahead(self):
        packed = self.pack(budget=31)   # identity (14) fits, the ticket (18) does not
        self.assertEqual([i["id"] for i in packed["packed"]], ["S1"])
        self.assertEqual(packed["dropped"][0], "m1")
        self.assertIn("n1", packed["dropped"])

    def test_open_corrections_come_after_history_and_before_the_note(self):
        mem = pilot()
        first = told(mem, "08:43", "gate")
        mem.review("TW", "S1", at("08:52"))
        ids = [i["id"] for i in self.pack("08:52", mem=mem)["packed"]]
        self.assertEqual(ids, ["S1", "m1", "gate_state", "d3", "d2", "d1", "correction:" + first.id, "n1", first.id])

    def test_recent_episodes_close_the_pack_newest_first(self):
        mem = pilot()
        a = told(mem, "08:43", "gate")
        b = told(mem, "08:44", "gate")
        ids = [i["id"] for i in self.pack("08:44", mem=mem)["packed"]]
        self.assertEqual(ids[-2:], [b.id, a.id])

    def test_a_forgotten_note_is_not_packed(self):
        mem = pilot()
        mem.forget_latest(("TW", "S1"), at("08:54"))
        packed = self.pack("08:55", mem=mem)
        self.assertNotIn("n1", [i["id"] for i in packed["packed"]])
        self.assertFalse(contains(packed, "kiosk"))

    def test_a_rider_without_a_pass_packs_only_the_identity(self):
        mem = Memory.from_store(build(**base()))
        self.assertEqual([i["id"] for i in mem.pack_context(("TW", "S1"), at("08:53"))["packed"]], ["S1"])


class SnapshotTest(unittest.TestCase):
    def test_the_snapshot_lists_the_facts_chain_episodes_and_a_verified_ledger_without_future_or_foreign_ids(self):
        mem = pilot()
        told(mem, "08:43", "gate")
        snap = mem.snapshot("TW", "S1", at("08:53"))
        self.assertEqual([f["id"] for f in snap["facts"]], ["a1", "m1", "n1", "d1", "d2", "d3", "d4"])
        by_id = {f["id"]: f for f in snap["facts"]}
        self.assertEqual(by_id["d3"], {"id": "d3", "kind": "sheet", "trust": "official", "label": "sheet rev 5, Gate 7",
                                       "valid_from": "2026-12-14T08:52+05:30", "valid_to": None,
                                       "known_at": "2026-12-14T08:52+05:30", "supersedes": "d1"})
        self.assertEqual(by_id["d2"]["valid_to"], "2026-12-14T08:52+05:30")
        self.assertEqual([e["id"] for e in snap["history"]], ["d1", "d2", "d3", "d4"])
        self.assertEqual(len(snap["episodes"]), 1)
        self.assertEqual(snap["ledger"], {"length": 10, "head": mem.ledger.head, "ok": True})
        text = json.dumps(snap)
        self.assertNotIn('"d6"', text)     # posts at 09:10, after the question
        self.assertNotIn('"dzz"', text)    # another organisation
        self.assertNotIn("kiosk", text)

    def test_after_a_forget_the_tombstone_shows_a_receipt_and_ledger_position_but_no_text(self):
        mem = pilot()
        mem.forget_latest(("TW", "S1"), at("08:54"))
        snap = mem.snapshot("TW", "S1", at("08:55"))
        self.assertNotIn("n1", [f["id"] for f in snap["facts"]])
        self.assertEqual(snap["tombstones"], [{
            "id": "n1", "forgotten_at": "2026-12-14T08:54+05:30",
            "receipt": hashlib.sha256(NOTE_TEXT.encode()).hexdigest()[:16], "ledger_seq": 9,
            "ledger_head": mem.ledger.head}])
        self.assertNotIn("kiosk", json.dumps(snap))

    def test_procedures_name_every_router_intent(self):
        names = {p["name"] for p in pilot().procedures()}
        self.assertTrue({"route:" + intent for intent, _ in INTENT_RULES} <= names)


if __name__ == "__main__":
    unittest.main()
