import unittest

from tracks import memory


def fact(fid, field, value, owner=None, start="08:40", end=None, forgot=None, revoked=None,
         org="TW", route="R017"):
    return {"id": fid, "org": org, "route": route, "owner": owner, "field": field, "value": value,
            "start": start, "end": end, "forgot_at": forgot, "revoked_at": revoked}


def query(at="08:58", as_of=None, viewer="U1", org="TW", route="R017"):
    return {"q": "q", "org": org, "route": route, "viewer": viewer, "at": at, "as_of": as_of}


def both(test, facts, q):
    """Answer through the index and through the full-scan baseline; they must agree."""
    indexed = memory.answer(memory.build_index(facts), q)
    test.assertEqual(indexed, memory.baseline_answer(facts, q))
    return indexed


class WindowTest(unittest.TestCase):
    GATES = [fact("g4", "gate", 4, start="08:00", end="08:50"),
             fact("g7", "gate", 7, start="08:50")]

    def test_start_is_inclusive_and_end_exclusive(self):
        self.assertEqual(both(self, self.GATES, query(at="08:50"))["gate"], 7)
        self.assertEqual(both(self, self.GATES, query(at="08:49"))["gate"], 4)
        self.assertEqual(both(self, self.GATES, query(at="08:00"))["gate"], 4)
        self.assertIsNone(both(self, self.GATES, query(at="07:59"))["gate"])

    def test_open_ended_fact_still_applies_late(self):
        self.assertEqual(both(self, self.GATES, query(at="23:59"))["sources"], ["g7"])

    def test_as_of_selects_historical_plan_but_request_time_is_at(self):
        a = both(self, self.GATES, query(at="08:58", as_of="08:43"))
        self.assertEqual(a, {"q": "q", "gate": 4, "note": None, "sources": ["g4"]})


class ClockFormatTest(unittest.TestCase):
    # Breaks if times are compared as text: "10:00" sorts before "9:30" as a string,
    # so a swapped dataset without zero padding would apply future facts.
    def test_unpadded_hour_is_compared_as_a_time(self):
        facts = [fact("g4", "gate", 4, start="08:00"), fact("g7", "gate", 7, start="10:00")]
        self.assertEqual(both(self, facts, query(at="9:30"))["sources"], ["g4"])

    def test_forget_later_in_the_day_has_not_arrived_yet(self):
        facts = [fact("n", "note", "Wait by the blue kiosk", owner="U1", forgot="10:00")]
        self.assertEqual(both(self, facts, query(at="9:30"))["note"], "Wait by the blue kiosk")


class VisibilityTest(unittest.TestCase):
    def test_owner_and_org_isolation(self):
        facts = [fact("g", "gate", 7),
                 fact("mine", "note", "Wait by the blue kiosk", owner="U1"),
                 fact("theirs", "note", "Secret", owner="U2"),
                 fact("zz", "gate", 99, org="ZZ"),
                 fact("far", "gate", 5, route="R018")]
        a = both(self, facts, query())
        self.assertEqual((a["gate"], a["note"], sorted(a["sources"])), (7, "Wait by the blue kiosk", ["g", "mine"]))
        self.assertEqual(both(self, facts, query(viewer="U3"))["note"], None)
        self.assertEqual(both(self, facts, query(org="ZZ"))["gate"], 99)

    def test_no_facts_gives_null_gate_and_empty_sources(self):
        self.assertEqual(both(self, [], query()), {"q": "q", "gate": None, "note": None, "sources": []})


class SuppressionTest(unittest.TestCase):
    NOTE = lambda self, **kw: [fact("g", "gate", 4), fact("n", "note", "kiosk", owner="U1", **kw)]

    def test_forgotten_note_hidden_from_its_own_minute_inclusive(self):
        facts = self.NOTE(forgot="08:54")
        self.assertEqual(both(self, facts, query(at="08:53"))["note"], "kiosk")
        self.assertIsNone(both(self, facts, query(at="08:54"))["note"])
        self.assertEqual(both(self, facts, query(at="08:54"))["sources"], ["g"])

    def test_revoked_fact_hidden_from_its_own_minute_inclusive(self):
        facts = self.NOTE(revoked="08:50")
        self.assertEqual(both(self, facts, query(at="08:49"))["note"], "kiosk")
        self.assertIsNone(both(self, facts, query(at="08:50"))["note"])

    def test_historical_request_does_not_restore_forgotten_note(self):
        facts = self.NOTE(forgot="08:54")
        a = both(self, facts, query(at="08:58", as_of="08:43"))
        self.assertEqual((a["gate"], a["note"], a["sources"]), (4, None, ["g"]))

    def test_future_forget_has_no_effect_on_earlier_request(self):
        facts = self.NOTE(forgot="09:30")
        self.assertEqual(both(self, facts, query(at="08:58", as_of="08:43"))["note"], "kiosk")

    def test_revoked_shared_gate_is_suppressed(self):
        facts = [fact("g", "gate", 4, revoked="08:45")]
        self.assertIsNone(both(self, facts, query(at="08:45"))["gate"])


class CacheTest(unittest.TestCase):
    FACTS = [fact("g", "gate", 4, end="08:50"), fact("g7", "gate", 7, start="08:50"),
             fact("n", "note", "Wait by the blue kiosk", owner="U1", forgot="08:54")]

    def test_cached_plan_is_rechecked_so_forgotten_note_disappears(self):
        index = memory.build_index(self.FACTS)
        first = memory.answer(index, query(at="08:43"))
        self.assertEqual(first["note"], "Wait by the blue kiosk")
        self.assertEqual(len(index.cache), 1)
        later = memory.answer(index, query(at="08:58", as_of="08:43"))
        self.assertEqual(len(index.cache), 1)  # same (org, route, viewer, plan): a hit
        self.assertEqual(later, {"q": "q", "gate": 4, "note": None, "sources": ["g"]})

    def test_cache_key_includes_viewer_and_plan(self):
        index = memory.build_index(self.FACTS)
        memory.answer(index, query(at="08:43"))
        memory.answer(index, query(at="08:43", viewer="U2"))
        memory.answer(index, query(at="08:44"))
        self.assertEqual(len(index.cache), 3)

    def test_explain_shows_recheck_and_never_leaks_suppressed_note(self):
        index = memory.build_index(self.FACTS)
        memory.answer(index, query(at="08:43"))
        text = "\n".join(memory.explain(index, query(at="08:58", as_of="08:43")))
        self.assertIn("cache hit", text)
        self.assertIn("suppressed at request time 08:58: n", text)
        self.assertNotIn("blue kiosk", text)

    def test_explain_reports_miss_on_first_sight(self):
        text = "\n".join(memory.explain(memory.build_index(self.FACTS), query(at="08:43")))
        self.assertIn("cache miss", text)
        self.assertIn("blue kiosk", text)  # visible note may be shown


class StreamTest(unittest.TestCase):
    def test_queries_are_consumed_in_request_time_order(self):
        qs = [dict(query(at="08:58"), q="late"), dict(query(at="08:43"), q="early")]
        self.assertEqual([q["q"] for q in memory.in_request_order(qs)], ["early", "late"])


if __name__ == "__main__":
    unittest.main()
