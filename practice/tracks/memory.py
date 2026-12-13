"""Track 02 - I asked you to forget. Plan-time facts, request-time suppression.

Times are ``H:MM`` / ``HH:MM`` clock strings on one day; they are compared as minutes,
never as text, so a dataset without zero padding still orders correctly.
"""
from collections import defaultdict
from pathlib import Path
from typing import Dict, Iterable, List, Optional, Tuple

from tracks.common import Row, read_jsonl

QUERY_FILE = "memory_queries.jsonl"
PlanKey = Tuple[str, str, str, str]


class Index:
    """Facts grouped by (org, route) plus a cache of plan-time candidate facts."""

    def __init__(self, facts: Iterable[Row]) -> None:
        self.by_route: Dict[Tuple[str, str], List[Row]] = defaultdict(list)
        for f in facts:
            self.by_route[(f["org"], f["route"])].append(f)
        self.cache: Dict[PlanKey, List[Row]] = {}


def minutes(clock: str) -> int:
    """Minutes after midnight for an ``H:MM`` or ``HH:MM`` clock string."""
    hours, mins = clock.split(":")
    return int(hours) * 60 + int(mins)


def _clock(total: int) -> str:
    """Zero-padded ``HH:MM`` for minutes after midnight (one spelling per instant in cache keys)."""
    return f"{total // 60:02d}:{total % 60:02d}"


def plan_time(q: Row) -> str:
    """The clock the plan is read at: `as_of` if given, else the request time."""
    return q["as_of"] or q["at"]


def applies_at_plan(f: Row, q: Row) -> bool:
    """Org, route, owner and plan-time window (start inclusive, end exclusive)."""
    plan = minutes(plan_time(q))
    return (f["org"] == q["org"] and f["route"] == q["route"]
            and f["owner"] in (None, q["viewer"])
            and minutes(f["start"]) <= plan and (f["end"] is None or plan < minutes(f["end"])))


def suppressed(f: Row, at: str) -> bool:
    """True once `forgot_at` or `revoked_at` has arrived (inclusive minute)."""
    now = minutes(at)
    return any(t is not None and minutes(t) <= now for t in (f["forgot_at"], f["revoked_at"]))


def build_answer(q: Row, planned: Iterable[Row]) -> Row:
    """Drop request-time suppressed facts, then pick the gate, note and sources."""
    live = [f for f in planned if not suppressed(f, q["at"])]
    chosen: Dict[str, Row] = {}
    for f in sorted(live, key=lambda f: (minutes(f["start"]), f["id"])):
        chosen[f["field"]] = f
    gate, note = chosen.get("gate"), chosen.get("note")
    return {"q": q["q"], "gate": gate["value"] if gate else None,
            "note": note["value"] if note else None,
            "sources": sorted(f["id"] for f in chosen.values())}


def load_tables(data_dir: Path) -> List[Row]:
    """Read the fact rows."""
    return read_jsonl(Path(data_dir) / "facts.jsonl")


def in_request_order(queries: Iterable[Row]) -> List[Row]:
    """Queries sorted by request time (stable), the order they are consumed in."""
    return sorted(queries, key=lambda q: minutes(q["at"]))


def read_queries(data_dir: Path) -> List[Row]:
    """Read the memory queries in request order."""
    return in_request_order(read_jsonl(Path(data_dir) / QUERY_FILE))


def build_index(facts: Iterable[Row]) -> Index:
    """Index facts by org and route."""
    return Index(facts)


def prepare(data_dir: Path) -> Index:
    """Load the facts and build their index."""
    return build_index(load_tables(data_dir))


def plan_key(q: Row) -> PlanKey:
    """Cache key: org, route, viewer and plan time (not the request time)."""
    return (q["org"], q["route"], q["viewer"], _clock(minutes(plan_time(q))))


def planned_facts(index: Index, q: Row) -> List[Row]:
    """Plan-time candidates, cached; callers must still apply request-time suppression."""
    key = plan_key(q)
    if key not in index.cache:
        index.cache[key] = [f for f in index.by_route.get((q["org"], q["route"]), [])
                            if applies_at_plan(f, q)]
    return index.cache[key]


def answer(index: Index, q: Row) -> Row:
    """Answer one query; every cache hit is rechecked against request-time suppression."""
    return build_answer(q, planned_facts(index, q))


def baseline_answer(facts: List[Row], q: Row) -> Row:
    """Same answer by scanning every fact, no cache."""
    return build_answer(q, (f for f in facts if applies_at_plan(f, q)))


def explain(index: Index, q: Row) -> List[str]:
    """Trace of one answer. Suppressed facts appear by id only, never by value."""
    hit = plan_key(q) in index.cache
    planned = planned_facts(index, q)
    hidden = sorted(f["id"] for f in planned if suppressed(f, q["at"]))
    result = build_answer(q, planned)
    shown: Optional[str] = result["note"]
    return [
        f"{'cache hit' if hit else 'cache miss'} for {plan_key(q)}",
        f"plan time {plan_time(q)}, request time {q['at']}",
        f"eligible at plan time: {sorted(f['id'] for f in planned)}",
        f"suppressed at request time {q['at']}: {', '.join(hidden) if hidden else 'none'}",
        f"answer: gate={result['gate']} note={shown!r} sources={result['sources']}",
    ]
