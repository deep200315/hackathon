"""Context budget (MemGPT-style paging): decide which facts fit the model's window this turn.

Items are offered in priority order and the first one that does not fit ends the packing, so a
lower-priority item can never displace a higher one. Cost is an estimate: ceil(len(compact json) / 4).
"""
import json
import math
from datetime import datetime
from typing import Any, Dict, List, Tuple

from mira.episodes import STALE
from mira.timeutil import format_ist_minute

Item = Dict[str, Any]


def item_tokens(item: Item) -> int:
    """Estimated token cost of one item: a quarter of its compact JSON length, rounded up."""
    return math.ceil(len(json.dumps(item, sort_keys=True, separators=(",", ":"))) / 4)


def _ticket_item(view: Any, t: datetime) -> List[Item]:
    passage = view.ticket(t)
    if passage is None:
        return []
    return [{"id": passage.mail.id, "kind": "ticket", "trip": passage.ticket.trip,
             "pass_no": passage.ticket.number, "cancelled": passage.ticket.trip is None}]


def _gate_item(view: Any, t: datetime) -> List[Item]:
    state = view.gate(t)
    if state.state == "unknown":
        return []
    return [{"id": "gate_state", "kind": "gate", "state": state.state, "agreed_gate": state.gate,
             "route": state.sheet.route, "sheet": state.sheet.id,
             "marshal": None if state.marshal is None else state.marshal.id}]


def _history_items(view: Any, t: datetime) -> List[Item]:
    return [{"id": row["id"], "kind": "history", "what": row["kind"], "revision": row["revision"],
             "gate": row["gate"], "at": row["at"], "superseded_by": row["superseded_by"]}
            for row in reversed(view.history(t))]


def _correction_items(episodes: List[Any]) -> List[Item]:
    open_notices = {e.notice.episode_id: e.notice for e in episodes if e.status == STALE and e.notice is not None}
    return [{"id": "correction:" + n.episode_id, "kind": "correction", "notice": n.kind, "text": n.text, "was": n.was,
             "now": n.now, "because": n.because, "fact_id": n.fact_id} for n in open_notices.values()]


def _note_item(view: Any, t: datetime) -> List[Item]:
    note = view.note(t)
    return [] if note is None else [{"id": note.id, "kind": "note", "text": note.text}]


def _episode_items(episodes: List[Any]) -> List[Item]:
    return [{"id": e.id, "kind": "episode", "claim": e.claim.to_json(), "as_of": format_ist_minute(e.as_of),
             "status": e.status} for e in reversed(episodes)]


def pack(memory: Any, rider: Tuple[str, str], t: datetime, budget: int) -> Dict[str, Any]:
    """Pack identity, ticket, gate state and history, open corrections, note, then recent episodes."""
    org, staff = rider
    view, episodes = memory.view(org, staff, t), memory.episodes(org, staff)
    items = ([{"id": staff, "kind": "identity", "org": org, "staff": staff}] + _ticket_item(view, t)
             + _gate_item(view, t) + _history_items(view, t) + _correction_items(episodes)
             + _note_item(view, t) + _episode_items(episodes))
    packed: List[Item] = []
    dropped: List[str] = []
    used = 0
    for item in items:
        cost = item_tokens(item)
        if dropped or used + cost > budget:
            dropped.append(item["id"])
        else:
            packed.append(item)
            used += cost
    return {"packed": packed, "dropped": dropped, "used": used, "budget": budget}
