"""Ledger: an append-only hash chain; any edit, reorder or removal breaks verification at the right seq."""
import hashlib
import json
import unittest

from mira.ledger import GENESIS, Entry, Ledger, verify_chain


def entry_hash(prev: str, body: dict) -> str:
    canonical = json.dumps(body, sort_keys=True, separators=(",", ":"))
    return hashlib.sha256((prev + canonical).encode("utf-8")).hexdigest()


def filled() -> Ledger:
    ledger = Ledger()
    for ref in ("a1", "m1", "d1", "d2"):
        ledger.append("ingest", ref, "2026-12-14T08:00:00+05:30")
    return ledger


class AppendTest(unittest.TestCase):
    def test_the_first_entry_chains_from_the_genesis_hash(self):
        ledger = Ledger()
        first = ledger.append("ingest", "a1", "2026-12-14T08:00:00+05:30")
        body = {"seq": 0, "kind": "ingest", "ref_id": "a1", "at": "2026-12-14T08:00:00+05:30"}
        self.assertEqual((first.seq, first.prev_hash, first.hash), (0, GENESIS, entry_hash(GENESIS, body)))
        self.assertEqual(GENESIS, "0" * 64)

    def test_each_entry_chains_from_the_hash_before_it(self):
        ledger = filled()
        entries = ledger.entries()
        self.assertEqual([e.seq for e in entries], [0, 1, 2, 3])
        for before, after in zip(entries, entries[1:]):
            self.assertEqual(after.prev_hash, before.hash)
        self.assertEqual((ledger.head, len(ledger)), (entries[-1].hash, 4))

    def test_an_empty_ledger_has_the_genesis_head(self):
        self.assertEqual((Ledger().head, len(Ledger())), (GENESIS, 0))


class VerifyTest(unittest.TestCase):
    def test_an_untouched_chain_verifies(self):
        ledger = filled()
        self.assertEqual(ledger.verify(), {"ok": True, "length": 4, "head": ledger.head, "broken_at": None})

    def test_editing_an_entry_breaks_the_chain_at_that_seq(self):
        entries = list(filled().entries())
        entries[2] = entries[2]._replace(ref_id="x-forged")
        self.assertEqual(verify_chain(entries)["broken_at"], 2)
        self.assertFalse(verify_chain(entries)["ok"])

    def test_rehashing_the_edited_entry_is_caught_by_the_next_one(self):
        entries = list(filled().entries())
        forged = entries[1]._replace(ref_id="x-forged")
        body = {"seq": 1, "kind": forged.kind, "ref_id": forged.ref_id, "at": forged.at}
        entries[1] = forged._replace(hash=entry_hash(forged.prev_hash, body))
        self.assertEqual(verify_chain(entries)["broken_at"], 2)

    def test_removing_an_entry_is_detected(self):
        entries = list(filled().entries())
        del entries[1]
        self.assertEqual(verify_chain(entries)["broken_at"], 1)

    def test_swapping_two_entries_is_detected(self):
        entries = list(filled().entries())
        entries[1], entries[2] = entries[2], entries[1]
        self.assertEqual(verify_chain(entries)["broken_at"], 1)

    def test_a_copy_extends_independently_of_the_original(self):
        ledger = filled()
        branch = ledger.copy()
        branch.append("episode", "e1", "2026-12-14T08:43:00+05:30")
        self.assertEqual((len(ledger), len(branch)), (4, 5))
        self.assertTrue(ledger.verify()["ok"] and branch.verify()["ok"])

    def test_entries_hold_only_ids_and_times(self):
        self.assertEqual(Entry._fields, ("seq", "kind", "ref_id", "at", "prev_hash", "hash"))


if __name__ == "__main__":
    unittest.main()
