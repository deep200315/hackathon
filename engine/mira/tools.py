"""Chief's tools: plain functions over the engine and memory, scoped to the asking rider.

Every tool takes the context (trusted login, question time) and at most an optional as_of. None accepts
a staff id, email, org or trip, so a model cannot ask about anyone else. Results hold parsed fields and
source record ids only: never a raw mail body, and never a note after it was forgotten.
"""
from dataclasses import dataclass, field
from datetime import datetime
from typing import Any, Callable, Dict, List, Optional, Set

from mira.engine import pick_identity
from mira.history import story
from mira.memory import Fact, FutureError, GateState, RiderView
from mira.session import Session
from mira.timeutil import format_ist_minute, parse_time

Result = Dict[str, Any]
AS_OF_PROPERTY = {"as_of": {"type": "string", "description": "optional ISO time with offset, never in the future"}}


IGNORED_WHY = {"rumour": "forwarded message, not an official source",
               "sheet": "draft sheet, not approved", "marshal": "marshal entry that is not confirmed"}


class ToolError(ValueError):
    """The tool call was not acceptable; the message goes back to the caller as {"error": ...}."""


@dataclass
class ToolContext:
    """Who is asking and when. The login is trusted (from the session), never taken from a model."""
    session: Session
    org: str
    login: str
    t: datetime
    staff: Optional[str] = None
    seen: Set[str] = field(default_factory=set)   # record ids returned to the caller this turn
    stories: List[str] = field(default_factory=list)   # engine-written history sentences returned this turn
    listed: Set[str] = field(default_factory=set)      # ids of the history rows returned this turn


def _view(ctx: ToolContext) -> RiderView:
    if ctx.staff is None:
        raise ToolError("who is asking is not known yet")
    return ctx.session.memory.view(ctx.org, ctx.staff, ctx.t)


def _as_of(ctx: ToolContext, text: Any) -> datetime:
    if text is None:
        return ctx.t
    try:
        moment = parse_time(text)
    except (TypeError, ValueError):
        raise ToolError("as_of must be an ISO time with a UTC offset") from None
    if moment > ctx.t:
        raise ToolError("as_of is in the future")
    return moment


def _claimed_gate(fact: Fact) -> Optional[int]:
    return fact.value.get("claimed_gate", fact.value.get("gate"))


def _ignored_entry(fact: Fact) -> Result:
    return {"id": fact.id, "claimed_gate": _claimed_gate(fact), "why": IGNORED_WHY[fact.kind]}


def _dispatch_entry(row) -> Optional[Result]:
    return None if row is None else {"id": row.id, "gate": row.gate, "revision": row.revision}


def whoami(ctx: ToolContext) -> Result:
    """Who is asking: the one active alias row for the trusted login at question time, else unknown."""
    store = ctx.session.store
    alias = pick_identity(store.aliases_with_email(ctx.org, ctx.login),
                          lambda staff: store.is_active(ctx.org, staff), ctx.t)
    if alias is None:
        return {"unknown": True}
    ctx.staff = alias.staff
    return {"staff": alias.staff, "alias": alias.id, "sources": [alias.id]}


def my_ticket(ctx: ToolContext, as_of: Optional[str] = None) -> Result:
    """The rider's pass: mail id, trip (null when cancelled), pass number."""
    passage = _view(ctx).ticket(_as_of(ctx, as_of))
    if passage is None:
        return {"none": True}
    return {"mail": passage.mail.id, "trip": passage.ticket.trip, "pass_no": passage.ticket.number,
            "cancelled": passage.ticket.trip is None, "sources": [passage.mail.id]}


def _gate_result(state: GateState, ignored: List[Fact]) -> Result:
    sources = [row.id for row in (state.sheet, state.marshal) if row is not None]
    return {"state": state.state, "route": None if state.sheet is None else state.sheet.route,
            "departure": None if state.sheet is None else state.sheet.departure,
            "sheet": _dispatch_entry(state.sheet), "marshal": _dispatch_entry(state.marshal),
            "agreed_gate": state.gate, "ignored": [_ignored_entry(f) for f in ignored], "sources": sources}


def gate_status(ctx: ToolContext, as_of: Optional[str] = None) -> Result:
    """Gate state for the rider's own trip: only a sheet and marshal that agree give an agreed gate."""
    moment = _as_of(ctx, as_of)
    view = _view(ctx)
    return _gate_result(view.gate(moment), view.ignored(moment))


def my_note(ctx: ToolContext, as_of: Optional[str] = None) -> Result:
    """The rider's own latest note that has not been forgotten."""
    note = _view(ctx).note(_as_of(ctx, as_of))
    if note is None:
        return {"none": True}
    return {"id": note.id, "text": note.text, "sources": [note.id]}


def forget_my_note(ctx: ToolContext) -> Result:
    """Simulated forget of the rider's latest note: tombstone in memory, nothing written to input files."""
    _view(ctx)
    receipt = ctx.session.forget_note(ctx.org, ctx.staff, ctx.t)
    if receipt is None:
        return {"none": True}
    return _receipt_result(receipt)


def _receipt_result(receipt) -> Result:
    return {"forgotten": receipt.id, "forgotten_at": format_ist_minute(receipt.forgotten_at),
            "receipt": receipt.sha256[:16], "ledger_seq": receipt.ledger_seq, "ledger_head": receipt.ledger_head}


def recall_my_history(ctx: ToolContext) -> Result:
    """What Chief told this rider before: claims and statuses only, never question or note text."""
    _view(ctx)
    keys = ("id", "asked_at", "as_of", "claim", "status", "superseded_by")
    episodes = [{key: e.to_json()[key] for key in keys} for e in ctx.session.memory.episodes(ctx.org, ctx.staff)]
    return {"episodes": episodes}


def why_did_it_change(ctx: ToolContext, as_of: Optional[str] = None) -> Result:
    """How the rider's trip went from one gate to the next: the supersession chain and its plain story."""
    rows = _view(ctx).history(_as_of(ctx, as_of))
    if not rows:
        return {"none": True}
    sentences = story(rows)
    ctx.stories.extend(sentences)
    ctx.listed.update(row["id"] for row in rows)
    return {"changes": rows, "story": sentences, "sources": [row["id"] for row in rows]}


def memory_receipt(ctx: ToolContext) -> Result:
    """The rider's latest deletion receipt (hash prefix and ledger position), if they forgot anything."""
    _view(ctx)
    receipts = ctx.session.memory.receipts(ctx.org, ctx.staff)
    return {"none": True} if not receipts else _receipt_result(receipts[-1])


TOOLS: Dict[str, Callable[..., Result]] = {
    "whoami": whoami, "my_ticket": my_ticket, "gate_status": gate_status,
    "my_note": my_note, "forget_my_note": forget_my_note, "recall_my_history": recall_my_history,
    "why_did_it_change": why_did_it_change, "memory_receipt": memory_receipt,
}


def _schema(name: str, description: str, properties: Dict[str, Any]) -> dict:
    return {"name": name, "description": description, "parameters": {"type": "object", "properties": properties}}


TOOL_SCHEMAS: List[dict] = [
    _schema("whoami", "Who is asking (trusted login). Returns staff and alias, or unknown.", {}),
    _schema("my_ticket", "The rider's pass for today: mail id, trip, pass number, cancelled.", AS_OF_PROPERTY),
    _schema("gate_status", "Gate state for the rider's trip. Only agreed_gate may be told to the rider; "
            "ignored lists sources seen but not trusted.", AS_OF_PROPERTY),
    _schema("my_note", "The rider's own latest note.", AS_OF_PROPERTY),
    _schema("forget_my_note", "Forget the rider's latest note (only when the rider asks).", {}),
    _schema("recall_my_history", "What Chief told this rider earlier (claims and status, no raw text).", {}),
    _schema("why_did_it_change", "Why the gate changed: the sheet and marshal chain for the rider's trip, with a "
            "plain 'story' whose sentences may be repeated verbatim.", AS_OF_PROPERTY),
    _schema("memory_receipt", "The rider's latest deletion receipt, if they asked Chief to forget a note.", {}),
]
_ALLOWED = {schema["name"]: set(schema["parameters"]["properties"]) for schema in TOOL_SCHEMAS}


def call_tool(ctx: ToolContext, name: str, args: Dict[str, Any]) -> Result:
    """Run a tool by name; bad names, extra arguments and time errors come back as {"error": ...}."""
    if name not in TOOLS:
        return {"error": "unknown tool: " + name}
    extra = sorted(set(args) - _ALLOWED[name])
    if extra:
        return {"error": "unexpected argument: " + ", ".join(extra)}
    try:
        result = TOOLS[name](ctx, **args)
    except (ToolError, FutureError) as error:
        return {"error": str(error)}
    ctx.seen.update(result.get("sources", []))
    return result
