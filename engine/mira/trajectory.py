"""The agent's trajectory: one timed, JSON-safe step per thing Chief did, all emitted through the session.

A step's time is measured from the end of the previous step, so it covers the work that produced it.
Strings that would quote a forgotten note are replaced before the step is kept or emitted.
"""
import json
from time import perf_counter_ns
from typing import Any, Dict, List, Optional, Tuple

from mira.audit import Rider
from mira.session import Session

KINDS = ("identity", "route", "memory_pack", "correction_check", "tool_call", "tool_result",
         "model_call", "model_draft", "verify", "fallback", "ledger", "final")
Step = Dict[str, Any]


class Trajectory:
    """Collects the steps of one question."""

    def __init__(self, session: Session) -> None:
        self._session = session
        self._origin = perf_counter_ns()
        self._last_ms = 0.0
        self.rider: Rider = None
        self.steps: List[Step] = []

    def _clean(self, value: Any) -> Any:
        """A JSON-safe copy of value with leaking strings scrubbed (tuples become lists)."""
        if isinstance(value, str):
            return self._session.clean(value, self.rider)
        if isinstance(value, dict):
            return {str(key): self._clean(item) for key, item in value.items()}
        if isinstance(value, (list, tuple, set)):
            return [self._clean(item) for item in value]
        return value

    def mark(self, kind: str, title: str, detail: Dict[str, Any], tokens: Optional[Tuple[int, int]] = None,
             cached: Optional[bool] = None) -> Step:
        """Record the step that just finished."""
        if kind not in KINDS:
            raise ValueError("unknown trajectory step kind: " + kind)
        now_ms = (perf_counter_ns() - self._origin) / 1_000_000
        step: Step = {"n": len(self.steps) + 1, "kind": kind, "title": self._session.clean(title, self.rider),
                      "detail": self._clean(detail), "started_ms": round(self._last_ms, 3),
                      "duration_ms": round(now_ms - self._last_ms, 3)}
        if tokens is not None:
            step["tokens"] = {"in": tokens[0], "out": tokens[1]}
        if cached is not None:
            step["cached"] = cached
        self._last_ms = now_ms
        self._session.emit("trajectory", json.dumps(step, sort_keys=True), self.rider)
        self.steps.append(step)
        return step
