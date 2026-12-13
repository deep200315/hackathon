"""A rider's memory as one JSON-safe report: what the UI's memory panel shows (and nothing else)."""
from datetime import datetime
from typing import Any, Dict, List

from mira.timeutil import format_ist_minute, ist_day


def _label(fact: Any) -> str:
    if fact.kind in ("sheet", "marshal"):
        return "{} rev {}, Gate {}".format(fact.kind, fact.value["revision"], fact.value["gate"])
    if fact.kind == "ticket":
        return "pass {}{}".format(fact.value["pass_no"], " (cancel)" if fact.value["cancelled"] else "")
    return {"rumour": "forwarded message (not trusted)"}.get(fact.kind, fact.kind)


def _fact_row(fact: Any, known_by: datetime, supersedes: Any) -> Dict[str, Any]:
    ended = fact.valid_to is not None and fact.valid_to <= known_by
    return {"id": fact.id, "kind": fact.kind, "trust": fact.trust, "label": _label(fact),
            "valid_from": format_ist_minute(fact.valid_from),
            "valid_to": format_ist_minute(fact.valid_to) if ended else None,
            "known_at": format_ist_minute(fact.known_at), "supersedes": supersedes}


def _tombstones(memory: Any, org: str, staff: str) -> List[Dict[str, Any]]:
    return [{"id": t.id, "forgotten_at": format_ist_minute(t.forgotten_at), "receipt": t.sha256[:16],
             "ledger_seq": t.ledger_seq, "ledger_head": t.ledger_head} for t in memory.receipts(org, staff)]


def build(memory: Any, org: str, staff: str, known_by: datetime) -> Dict[str, Any]:
    """Facts known by known_by (rider's own plus their trip's), episodes, history, tombstones, ledger."""
    trip = memory.view(org, staff, known_by).trip(known_by)
    history = [] if trip is None else memory.history(org, trip, ist_day(known_by), known_by)
    chain = {row["id"]: row["supersedes"] for row in history}
    subjects = [(org, staff)] + ([] if trip is None else [(org, trip, ist_day(known_by))])
    facts = [_fact_row(f, known_by, chain.get(f.id)) for subject in subjects
             for f in memory.known_facts(subject, known_by)]
    check = memory.ledger.verify()
    return {"facts": facts, "episodes": [e.to_json() for e in memory.episodes(org, staff)], "history": history,
            "tombstones": _tombstones(memory, org, staff),
            "ledger": {"length": check["length"], "head": check["head"], "ok": check["ok"]},
            "procedures": memory.procedures()}
