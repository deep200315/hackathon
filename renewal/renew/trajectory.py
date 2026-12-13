"""The agent's trajectory: one timed, JSON-safe step per thing Chief did, all emitted through the session
(adapted from engine/mira/trajectory.py)."""
import json
from time import perf_counter_ns
from typing import Any, Dict, List, Optional, Tuple

KINDS = ("identity", "route", "correction_check", "memory_pack", "tool_call", "tool_result", "model_call",
         "model_draft", "verify", "fallback", "firewall", "outbox", "ledger", "final")
Step = Dict[str, Any]


def _safe(value: Any) -> Any:
    if isinstance(value, dict):
        return {str(k): _safe(v) for k, v in value.items()}
    if isinstance(value, (list, tuple, set)):
        return [_safe(v) for v in value]
    return value


class Trajectory:
    """Collects the steps of one question."""

    def __init__(self, session: Any, viewer: Optional[Tuple[str, str]]) -> None:
        self._session = session
        self._viewer = viewer
        self._origin = perf_counter_ns()
        self._last_ms = 0.0
        self.steps: List[Step] = []

    def mark(self, kind: str, title: str, detail: Dict[str, Any], tokens: Optional[Tuple[int, int]] = None,
             cached: Optional[bool] = None) -> Step:
        if kind not in KINDS:
            raise ValueError("unknown trajectory step kind: " + kind)
        now_ms = (perf_counter_ns() - self._origin) / 1_000_000
        step: Step = {"n": len(self.steps) + 1, "kind": kind, "title": title, "detail": _safe(detail),
                      "started_ms": round(self._last_ms, 3), "duration_ms": round(now_ms - self._last_ms, 3)}
        if tokens is not None:
            step["tokens"] = {"in": tokens[0], "out": tokens[1]}
        if cached is not None:
            step["cached"] = cached
        self._last_ms = now_ms
        self._session.emit("trajectory", json.dumps(step, sort_keys=True, default=str), self._viewer)
        self.steps.append(step)
        return step
