"""Costs: calls, tokens, cache hits, estimated dollars and the share of questions with no model call."""
import unittest

from mira.costs import PRICES, Costs


class CostsTest(unittest.TestCase):
    def test_tokens_and_calls_add_up_and_cached_replays_cost_nothing(self):
        costs = Costs()
        costs.record(1000, 200, cached=False)
        costs.record(500, 100, cached=False)
        costs.record(999, 999, cached=True)
        report = costs.report("gemini-2.5-flash-lite")
        self.assertEqual((report["calls"], report["cache_hits"]), (2, 1))
        self.assertEqual((report["prompt_tokens"], report["output_tokens"]), (1500, 300))

    def test_estimated_dollars_use_the_per_million_token_price(self):
        costs = Costs()
        costs.record(1_000_000, 500_000, cached=False)
        price_in, price_out = PRICES["gemini-2.5-flash-lite"]
        self.assertAlmostEqual(costs.report("gemini-2.5-flash-lite")["est_usd"],
                               price_in * 1 + price_out * 0.5, places=6)

    def test_unknown_model_is_priced_at_zero_and_flagged(self):
        costs = Costs()
        costs.record(10, 10, cached=False)
        report = costs.report("some-future-model")
        self.assertEqual((report["est_usd"], report["priced"]), (0.0, False))

    def test_share_of_questions_answered_with_zero_model_calls(self):
        costs = Costs()
        for calls in (0, 0, 2, 0):
            costs.question_done(calls)
        self.assertEqual(costs.report("gemini-2.5-flash-lite")["zero_call_pct"], 75.0)

    def test_no_questions_means_zero_percent_not_a_division_error(self):
        self.assertEqual(Costs().report("gemini-2.5-flash-lite")["zero_call_pct"], 0.0)

    def test_the_cost_line_is_one_readable_sentence(self):
        costs = Costs()
        costs.record(1000, 200, cached=False)
        costs.question_done(1)
        line = costs.line("gemini-2.5-flash-lite")
        self.assertIn("1 model call", line)
        self.assertIn("1200 tokens", line)
        self.assertIn("assumed price", line)


if __name__ == "__main__":
    unittest.main()
