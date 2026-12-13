"""Supersession chains: which dispatch row replaced which, ranked by the engine's own rules.

A chain is built by replaying arrivals in time order. When a row arrives and the engine's ranking
makes it the best of its kind, it supersedes whichever row was best just before it (if any was still
usable then). Rows that merely expire are not superseded: they are shown with the time they ended.
"""
from datetime import datetime
from typing import Any, Dict, List, Optional, Tuple

from mira.engine import best_dispatch_by_kind
from mira.timeutil import format_ist_minute

Row = Dict[str, Any]


def _best_id(rows: List[Any], kind: str, at: datetime) -> Optional[str]:
    best = best_dispatch_by_kind(rows, at).get(kind)
    return None if best is None else best.id


def links(facts: List[Any]) -> Dict[str, Tuple[Optional[str], Optional[str]]]:
    """For each fact id: (supersedes, superseded_by) among these dispatch facts, by replaying arrivals."""
    ordered = sorted(facts, key=lambda f: (f.valid_from, f.id))
    result: Dict[str, List[Optional[str]]] = {f.id: [None, None] for f in ordered}
    for position, fact in enumerate(ordered):
        earlier = [f.source for f in ordered[:position]]
        arrived = earlier + [fact.source]
        if _best_id(arrived, fact.kind, fact.valid_from) == fact.id:
            previous = _best_id(earlier, fact.kind, fact.valid_from)
            result[fact.id][0] = previous
            if previous is not None:
                result[previous][1] = fact.id
    return {key: (pair[0], pair[1]) for key, pair in result.items()}


def rows_for(facts: List[Any], known_by: datetime) -> List[Row]:
    """History rows (oldest first) for dispatch facts known by known_by; an end time shows only once passed."""
    known = [f for f in facts if f.known_at <= known_by]
    chain = links(known)
    rows = []
    for fact in sorted(known, key=lambda f: (f.valid_from, f.id)):
        ended = fact.valid_to is not None and fact.valid_to <= known_by
        rows.append({
            "at": format_ist_minute(fact.valid_from), "kind": fact.kind, "id": fact.id,
            "gate": fact.value["gate"], "revision": fact.value["revision"], "trust": fact.trust,
            "valid_from": format_ist_minute(fact.valid_from),
            "valid_to": format_ist_minute(fact.valid_to) if ended else None,
            "supersedes": chain[fact.id][0], "superseded_by": chain[fact.id][1]})
    return rows


def _clock(minute_text: str) -> str:
    return minute_text[11:16]


def _arrival(entry: Row, by_id: Dict[str, Row]) -> str:
    when, rev, gate = _clock(entry["at"]), entry["revision"], entry["gate"]
    old = by_id.get(entry["supersedes"] or "")
    if entry["kind"] == "sheet":
        if old is None:
            return "Sheet rev {} (Gate {}) was posted at {}.".format(rev, gate, when)
        return "Sheet rev {} (Gate {}) replaced rev {} (Gate {}) at {}.".format(
            rev, gate, old["revision"], old["gate"], when)
    tail = "" if old is None else ", replacing rev {}".format(old["revision"])
    return "Marshal rev {} confirmed Gate {} at {}{}.".format(rev, gate, when, tail)


def story(rows: List[Row]) -> List[str]:
    """One plain sentence per arrival or expiry, in time order, built only from the history rows."""
    by_id = {row["id"]: row for row in rows}
    events = [(row["at"], 0, row["id"], _arrival(row, by_id)) for row in rows]
    events += [(row["valid_to"], 1, row["id"], "{} rev {} expired at {}.".format(
        row["kind"].capitalize(), row["revision"], _clock(row["valid_to"]))) for row in rows if row["valid_to"]]
    return [text for *_, text in sorted(events)]
