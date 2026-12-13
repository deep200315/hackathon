"""Store: typed records, indexes, duplicate and replace semantics."""
import unittest

from renew.timeutil import parse_time
from tests import fixtures as fx


class StoreTests(unittest.TestCase):
    def test_lookups_stay_inside_the_organisation(self):
        tables = fx.scenario()
        tables["tasks"].append(fx.task("T", org="ZZ", owner="X"))
        store = fx.build(tables)
        self.assertEqual(store.task("TW", "T").owner, "B")
        self.assertEqual(store.task("ZZ", "T").owner, "X")
        self.assertIsNone(store.task("TW", "nope"))

    def test_email_lookup_is_case_insensitive_and_org_scoped(self):
        store = fx.build()
        self.assertEqual(store.staff_by_email("TW", "ARJUN@Tamarind.example").id, "B")
        self.assertIsNone(store.staff_by_email("ZZ", "arjun@tamarind.example"))
        self.assertEqual([s.id for s in store.leads("TW")], ["L"])

    def test_staff_are_found_by_id_with_their_name(self):
        self.assertEqual(fx.build().staff_by_id("TW", "B").name, "Name B")

    def test_times_are_parsed_with_offsets(self):
        store = fx.build()
        self.assertEqual(store.task("TW", "T").due, parse_time("2026-12-14T10:00+00:00"))

    def test_identical_duplicate_is_ignored(self):
        store = fx.build()
        self.assertFalse(store.add("tasks", fx.task()))
        self.assertEqual((store.duplicates, store.updates), (1, 0))

    def test_same_id_new_content_replaces_and_reindexes(self):
        store = fx.build()
        self.assertTrue(store.add("tasks", fx.task(owner="N")))
        self.assertEqual(store.task("TW", "T").owner, "N")
        self.assertEqual(store.updates, 1)
        store.add("staff", fx.staff("B", "arjun.new@tamarind.example", "buyer"))
        self.assertIsNone(store.staff_by_email("TW", "arjun@tamarind.example"))
        self.assertEqual(store.staff_by_email("TW", "arjun.new@tamarind.example").id, "B")

    def test_room_buckets_list_each_record_once(self):
        store = fx.build()
        store.add("mail", fx.mail("M2", "2026-12-14T12:55+05:30", body="changed", files=["Q2"]))
        self.assertEqual(sorted(m.id for m in store.mails_in("TW", "roomA")), ["M1", "M2"])


if __name__ == "__main__":
    unittest.main()
