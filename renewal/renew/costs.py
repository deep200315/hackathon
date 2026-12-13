"""Token and call accounting for the model path, with an estimated price (adapted from engine/mira/costs.py)."""
from typing import Dict, Tuple

# ASSUMED price in USD per 1M tokens (input, output): check current Gemini pricing before relying on it.
PRICES: Dict[str, Tuple[float, float]] = {"gemini-2.5-flash-lite": (0.10, 0.40)}


class Costs:
    """Counts model calls, tokens and cache hits, and how many questions needed no model at all."""

    def __init__(self) -> None:
        self.calls = 0
        self.cache_hits = 0
        self.prompt_tokens = 0
        self.output_tokens = 0
        self.questions = 0
        self.zero_call_questions = 0

    def record(self, prompt_tokens: int, output_tokens: int, cached: bool) -> None:
        """Count one model turn; a replay from the cache is a hit and costs nothing."""
        if cached:
            self.cache_hits += 1
            return
        self.calls += 1
        self.prompt_tokens += prompt_tokens
        self.output_tokens += output_tokens

    def question_done(self, model_calls: int) -> None:
        """Count one answered question and how many billable model calls it needed."""
        self.questions += 1
        self.zero_call_questions += model_calls == 0

    def report(self, model: str) -> Dict[str, object]:
        """Totals plus the estimated dollars for the model's assumed price."""
        price = PRICES.get(model)
        in_price, out_price = price or (0.0, 0.0)
        est = (self.prompt_tokens * in_price + self.output_tokens * out_price) / 1_000_000
        share = 100.0 * self.zero_call_questions / self.questions if self.questions else 0.0
        return {"calls": self.calls, "cache_hits": self.cache_hits, "prompt_tokens": self.prompt_tokens,
                "output_tokens": self.output_tokens, "est_usd": round(est, 6), "priced": price is not None,
                "zero_call_pct": round(share, 1), "questions": self.questions}

    def line(self, model: str) -> str:
        """One-line summary for the CLI and the eval table."""
        r = self.report(model)
        return ("{} model call{} ({} cached), {} tokens, est. ${:.5f} (assumed price - check current "
                "Gemini pricing), {}% of {} questions needed no model").format(
                    r["calls"], "" if r["calls"] == 1 else "s", r["cache_hits"],
                    self.prompt_tokens + self.output_tokens, r["est_usd"], r["zero_call_pct"], r["questions"])
