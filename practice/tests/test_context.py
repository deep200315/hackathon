import unittest

from tracks import context


def block(bid, kind, state, rev=1, gate=None, topic=None, cost=100, readable=True,
          org="TW", route="R017", day="2026-12-14"):
    return {"id": bid, "org": org, "route": route, "day": day, "kind": kind, "rev": rev,
            "state": state, "readable": readable, "gate": gate, "topic": topic, "cost": cost,
            "excerpt": "x"}


def query(budget=800):
    return {"q": "q", "org": "TW", "route": "R017", "day": "2026-12-14", "budget": budget, "viewer": "U1"}


def docs(bid, rev, gate, cost=295, **kw):
    return block(bid, "docs", "approved", rev=rev, gate=gate, cost=cost, **kw)


def board(bid, rev, gate, cost=263, **kw):
    return block(bid, "board", "confirmed", rev=rev, gate=gate, cost=cost, **kw)


def guide(bid, topic, cost, gate=7, **kw):
    return block(bid, "guide", "approved", gate=gate, topic=topic, cost=cost, **kw)


def both(test, blocks, q):
    """Index path and full-scan baseline must agree; return the shared answer."""
    indexed = context.answer(context.build_index(blocks), q)
    test.assertEqual(indexed, context.baseline_answer(blocks, q))
    return indexed


BASE = [docs("d3", 3, 7), docs("d2", 2, 4), block("dd", "docs", "draft", rev=9, gate=4),
        board("b4", 4, 7), board("b3", 3, 4), block("bp", "board", "pending", rev=9, gate=4),
        block("m", "mail", "forwarded", rev=99, gate=4)]


class DecisionTest(unittest.TestCase):
    def test_print_when_highest_approved_docs_and_confirmed_board_agree(self):
        a = both(self, BASE, query())
        self.assertEqual((a["action"], a["gate"]), ("print", 7))
        self.assertEqual(sorted(a["citations"]), ["b4", "d3"])
        self.assertEqual(a["packed"], a["citations"])

    def test_hold_when_gates_disagree_cites_both_selected_records(self):
        a = both(self, [docs("d", 1, 4), board("b", 1, 7), guide("g", "walk", 50, gate=7)], query())
        self.assertEqual((a["action"], a["gate"], sorted(a["citations"])), ("hold", None, ["b", "d"]))
        self.assertEqual(sorted(a["packed"]), ["b", "d"])  # no extras on hold

    def test_hold_with_one_citation_when_board_missing(self):
        a = both(self, [docs("d", 1, 7)], query())
        self.assertEqual((a["action"], a["gate"], a["citations"], a["packed"]), ("hold", None, ["d"], ["d"]))

    def test_hold_with_no_evidence_at_all(self):
        a = both(self, [block("m", "mail", "forwarded", gate=7)], query())
        self.assertEqual(a, {"q": "q", "action": "hold", "gate": None, "citations": [], "packed": []})

    def test_unreadable_highest_revision_falls_back_to_readable_one(self):
        blocks = [docs("hidden", 5, 4, readable=False), docs("d2", 2, 7), board("b", 1, 7)]
        a = both(self, blocks, query())
        self.assertEqual((a["action"], sorted(a["citations"])), ("print", ["b", "d2"]))

    def test_other_org_route_and_day_are_ignored(self):
        blocks = [docs("d", 1, 7), board("b", 1, 7),
                  docs("zz", 9, 4, org="ZZ"), docs("r", 9, 4, route="R018"), docs("old", 9, 4, day="2026-12-13")]
        self.assertEqual(sorted(both(self, blocks, query())["citations"]), ["b", "d"])


class PackingTest(unittest.TestCase):
    CORE = [docs("d", 1, 7, cost=295), board("b", 1, 7, cost=263)]  # 558 of 800 used

    def test_extras_fill_budget_exactly_at_the_limit(self):
        blocks = self.CORE + [guide("walk", "walk", 124), guide("land", "landmark", 118)]
        a = both(self, blocks, query())
        self.assertEqual(sorted(a["packed"]), ["b", "d", "land", "walk"])  # 558+124+118 = 800

    def test_one_unit_over_budget_drops_the_costlier_extra(self):
        blocks = self.CORE + [guide("walk", "walk", 124), guide("land", "landmark", 119)]
        a = both(self, blocks, query())
        self.assertEqual(sorted(a["packed"]), ["b", "d", "land"])  # 558+124+119 = 801: walk (124) drops

    def test_only_one_block_per_topic_the_cheapest(self):
        blocks = self.CORE + [guide("w2", "walk", 130), guide("w1", "walk", 120)]
        self.assertEqual(sorted(both(self, blocks, query())["packed"]), ["b", "d", "w1"])

    def test_cost_tie_within_topic_breaks_on_id(self):
        blocks = self.CORE + [guide("wb", "walk", 120), guide("wa", "walk", 120)]
        self.assertEqual(sorted(both(self, blocks, query())["packed"]), ["b", "d", "wa"])

    def test_maximises_distinct_topics_over_one_expensive_block(self):
        blocks = self.CORE + [guide("big", "shelter", 200), guide("s1", "walk", 100), guide("s2", "landmark", 120)]
        self.assertEqual(sorted(both(self, blocks, query())["packed"]), ["b", "d", "s1", "s2"])  # 2 topics beat 1

    def test_ineligible_guides_are_never_packed(self):
        blocks = self.CORE + [guide("wrong", "walk", 10, gate=4), guide("hidden", "landmark", 10, readable=False),
                              guide("zz", "shelter", 10, org="ZZ"),
                              block("draft", "guide", "draft", gate=7, topic="contact", cost=10)]
        self.assertEqual(sorted(both(self, blocks, query())["packed"]), ["b", "d"])

    def test_guides_are_packed_but_never_cited(self):
        a = both(self, self.CORE + [guide("w", "walk", 10)], query())
        self.assertNotIn("w", a["citations"])
        self.assertIn("w", a["packed"])


class ExplainTest(unittest.TestCase):
    def test_print_explanation_lists_packed_cost(self):
        blocks = [docs("d", 1, 7), board("b", 1, 7), guide("w", "walk", 10)]
        text = "\n".join(context.explain(context.build_index(blocks), query()))
        self.assertIn("print", text)
        self.assertIn("568 of 800", text)

    def test_hold_explanation_names_the_disagreement_without_unreadable_ids(self):
        blocks = [docs("d", 1, 4), board("b", 1, 7), docs("secret", 9, 4, readable=False)]
        text = "\n".join(context.explain(context.build_index(blocks), query()))
        self.assertIn("disagree", text)
        self.assertNotIn("secret", text)

    def test_hold_explanation_names_missing_board(self):
        text = "\n".join(context.explain(context.build_index([docs("d", 1, 4)]), query()))
        self.assertIn("no confirmed board", text)


if __name__ == "__main__":
    unittest.main()
