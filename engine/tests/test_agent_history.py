"""Supersession chains and the plain-English story, derived from the engine's own ranking."""
import unittest

from mira.history import story
from mira.memory import Memory
from mira.timeutil import parse_time
from tests.test_engine import base, build, marshal, sheet

TRIP = ("TW", "tripA", "2026-12-14")


def at(hhmm):
    return parse_time("2026-12-14T" + hhmm + "+05:30")


def mira_trip(**extra) -> Memory:
    """The pilot story in miniature: rev 4 pair, rev 5 sheet at 08:52, rev 5 marshal at 08:53, then later rows."""
    rows = [sheet("d1", 4, at="2026-12-14T08:20+05:30", gate=4),
            marshal("d2", 4, at="2026-12-14T08:21+05:30", gate=4, access_ends="2026-12-14T08:52+05:30"),
            sheet("d3", 5, at="2026-12-14T08:52+05:30", gate=7),
            marshal("d4", 5, at="2026-12-14T08:53+05:30", gate=7),
            sheet("d5", 6, at="2026-12-14T08:54+05:30", gate=4, status="draft"),
            sheet("d6", 8, at="2026-12-14T09:10+05:30", gate=4),
            sheet("dzz", 9, at="2026-12-14T08:30+05:30", gate=1, org="ZZ")]
    return Memory.from_store(build(**base(dispatch=rows, **extra)))


def row(entry, *keys):
    return tuple(entry[k] for k in keys)


class HistoryTest(unittest.TestCase):
    def test_the_chain_at_08_53_lists_both_revisions_the_expired_marshal_and_nothing_later(self):
        entries = mira_trip().history("TW", "tripA", "2026-12-14", at("08:53"))
        self.assertEqual([e["id"] for e in entries], ["d1", "d2", "d3", "d4"])
        self.assertEqual(entries[0], {
            "at": "2026-12-14T08:20+05:30", "kind": "sheet", "id": "d1", "gate": 4, "revision": 4,
            "trust": "official", "valid_from": "2026-12-14T08:20+05:30", "valid_to": None,
            "supersedes": None, "superseded_by": "d3"})
        self.assertEqual(row(entries[1], "kind", "gate", "revision", "trust", "valid_to", "supersedes", "superseded_by"),
                         ("marshal", 4, 4, "confirmation", "2026-12-14T08:52+05:30", None, None))
        self.assertEqual(row(entries[2], "kind", "gate", "revision", "supersedes", "superseded_by"),
                         ("sheet", 7, 5, "d1", None))

    def test_an_expired_marshal_is_not_superseded_by_the_marshal_that_follows_it(self):
        entries = mira_trip().history("TW", "tripA", "2026-12-14", at("08:53"))
        self.assertEqual(row(entries[3], "id", "gate", "revision", "supersedes"), ("d4", 7, 5, None))

    def test_a_marshal_that_replaces_a_live_one_supersedes_it(self):
        rows = [sheet("s1", 1, at="2026-12-14T08:00+05:30", gate=3),
                marshal("m1", 1, at="2026-12-14T08:01+05:30", gate=3),
                marshal("m2", 2, at="2026-12-14T08:05+05:30", gate=5)]
        entries = Memory.from_store(build(**base(dispatch=rows))).history("TW", "tripA", "2026-12-14", at("08:10"))
        self.assertEqual([(e["id"], e["supersedes"], e["superseded_by"]) for e in entries],
                         [("s1", None, None), ("m1", None, "m2"), ("m2", "m1", None)])

    def test_the_future_expiry_of_a_marshal_is_not_revealed_before_it_happens(self):
        entries = mira_trip().history("TW", "tripA", "2026-12-14", at("08:51"))
        self.assertEqual([(e["id"], e["valid_to"], e["superseded_by"]) for e in entries],
                         [("d1", None, None), ("d2", None, None)])

    def test_unapproved_rows_other_orgs_and_future_rows_are_absent(self):
        ids = [e["id"] for e in mira_trip().history("TW", "tripA", "2026-12-14", at("08:59"))]
        self.assertEqual(ids, ["d1", "d2", "d3", "d4"])   # d5 is a draft, d6 posts at 09:10, dzz is org ZZ

    def test_a_late_posted_lower_revision_never_becomes_best_so_it_supersedes_nothing(self):
        rows = [sheet("s5", 5, at="2026-12-14T08:00+05:30", gate=5),
                sheet("s3", 3, at="2026-12-14T08:10+05:30", gate=3)]
        entries = Memory.from_store(build(**base(dispatch=rows))).history("TW", "tripA", "2026-12-14", at("08:30"))
        self.assertEqual([(e["id"], e["supersedes"], e["superseded_by"]) for e in entries],
                         [("s5", None, None), ("s3", None, None)])

    def test_an_unknown_trip_has_an_empty_history(self):
        self.assertEqual(mira_trip().history("TW", "nowhere", "2026-12-14", at("08:53")), [])


class StoryTest(unittest.TestCase):
    def test_the_story_at_08_53_reads_like_the_spec_example(self):
        entries = mira_trip().history("TW", "tripA", "2026-12-14", at("08:53"))
        self.assertEqual(story(entries), [
            "Sheet rev 4 (Gate 4) was posted at 08:20.",
            "Marshal rev 4 confirmed Gate 4 at 08:21.",
            "Sheet rev 5 (Gate 7) replaced rev 4 (Gate 4) at 08:52.",
            "Marshal rev 4 expired at 08:52.",
            "Marshal rev 5 confirmed Gate 7 at 08:53."])

    def test_a_replacing_marshal_says_which_revision_it_replaced(self):
        rows = [sheet("s1", 1, at="2026-12-14T08:00+05:30", gate=3),
                marshal("m1", 1, at="2026-12-14T08:01+05:30", gate=3),
                marshal("m2", 2, at="2026-12-14T08:05+05:30", gate=5)]
        entries = Memory.from_store(build(**base(dispatch=rows))).history("TW", "tripA", "2026-12-14", at("08:10"))
        self.assertEqual(story(entries)[-1], "Marshal rev 2 confirmed Gate 5 at 08:05, replacing rev 1.")

    def test_no_history_has_no_story(self):
        self.assertEqual(story([]), [])


if __name__ == "__main__":
    unittest.main()
