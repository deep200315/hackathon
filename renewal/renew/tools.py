"""Chief's tools: plain functions over the engine, scoped to the asking viewer, task and time
(adapted from engine/mira/tools.py).

No tool accepts a staff id, an org, a task or a record id: a model cannot ask about anyone or anything else.
The only argument anywhere is `since` for what_changed, which must be earlier than the question time.
"""
import json
from dataclasses import dataclass, field
from datetime import datetime
from typing import Any, Callable, Dict, List, Optional, Set

from renew.changes import what_changed
from renew.claims import audit_claims
from renew.commitments import commitments
from renew.drafts import drafts_for
from renew.forensics import delivery_check
from renew.lanes import buses_lane, price_lane
from renew.scope import Scope
from renew.timeutil import IST, parse_time

Result = Dict[str, Any]
APPROVAL_KINDS = ("approval_chat", "pause", "unpause", "vp_instruction")


class ToolError(ValueError):
    """The call was not acceptable; the message goes back to the caller as {"error": ...}."""


@dataclass
class ToolContext:
    scope: Scope
    seen: Set[str] = field(default_factory=set)        # record ids returned this turn
    texts: List[str] = field(default_factory=list)     # tool results as JSON (their numbers are engine-derived)
    stories: List[str] = field(default_factory=list)   # engine-written history sentences (may name past values)
    claims_cache: Optional[Result] = None
    on_call: Optional[Callable[[str, Dict[str, Any], Result], None]] = None   # tracing hook (the agent sets it)

    def claims(self) -> Result:
        if self.claims_cache is None:
            self.claims_cache = audit_claims(self.scope)
        return self.claims_cache


def renewal_status(ctx: ToolContext) -> Result:
    """Both lanes, and the engine's next step."""
    buses, price = buses_lane(ctx.scope), price_lane(ctx.scope, ctx.claims()["claims"])
    return {"buses": buses, "price": price, "next": ctx.scope.row()["next"],
            "sources": buses["sources"] + price["sources"]}


def price_breakdown(ctx: ToolContext) -> Result:
    price = price_lane(ctx.scope, ctx.claims()["claims"])
    supplier = [c for c in ctx.claims()["claims"] if c["kind"] in ("fleet_increase", "replacement_offer",
                                                                    "first_proposal", "old_number")]
    return {"price": price, "supplier_claims": supplier, "sources": price["sources"] + [c["record_id"] for c in supplier]}


def approvals(ctx: ToolContext) -> Result:
    price = price_lane(ctx.scope, ctx.claims()["claims"])
    related = [c for c in ctx.claims()["claims"] if c["kind"] in APPROVAL_KINDS]
    return {"approval": ctx.scope.row()["approval"], "limits": price["limits"],
            "lines": [l for l in price["lines"] if l.startswith(("Internal limits", "Approvals", "VP instruction"))],
            "chat_claims": related, "sources": price["sources"] + [c["record_id"] for c in related]}


def delivery(ctx: ToolContext) -> Result:
    return delivery_check(ctx.scope)


def claims(ctx: ToolContext) -> Result:
    return ctx.claims()


def promises(ctx: ToolContext) -> Result:
    return commitments(ctx.scope)


def _since(ctx: ToolContext, text: Any) -> datetime:
    if not isinstance(text, str):
        raise ToolError("since must be a time such as 16:12 or 2026-12-14T16:12+05:30")
    try:
        if len(text) <= 5 and ":" in text:
            hour, minute = (int(p) for p in text.split(":"))
            moment = ctx.scope.t.astimezone(IST).replace(hour=hour, minute=minute, second=0, microsecond=0)
        else:
            moment = parse_time(text)
    except ValueError:
        raise ToolError("since must be a time such as 16:12 or 2026-12-14T16:12+05:30") from None
    if moment >= ctx.scope.t:
        raise ToolError("since must be earlier than now")
    return moment


def changed(ctx: ToolContext, since: Any = None) -> Result:
    result = what_changed(ctx.scope, _since(ctx, since))
    ctx.stories.extend(result["story"])
    return result


def draft_next_step(ctx: ToolContext) -> Result:
    drafts = drafts_for(ctx.scope)
    return {"action": ctx.scope.row()["next"]["action"], "drafts": [d.to_json() for d in drafts],
            "note": "Drafts are for a person to review. Nothing is sent.", "sources": []}


TOOLS: Dict[str, Callable[..., Result]] = {
    "renewal_status": renewal_status, "price_breakdown": price_breakdown, "approvals": approvals,
    "delivery_check": delivery, "claims": claims, "commitments": promises, "what_changed": changed,
    "draft_next_step": draft_next_step,
}


def _schema(name: str, description: str, properties: Optional[Dict[str, Any]] = None) -> dict:
    return {"name": name, "description": description, "parameters": {"type": "object", "properties": properties or {}}}


TOOL_SCHEMAS: List[dict] = [
    _schema("renewal_status", "Both lanes for this task now: Buses (reserved or not, owner, cut-off, next action) "
            "and Price (original, current, offer, real increase, limits, approvals)."),
    _schema("price_breakdown", "The price lane plus every supplier claim about the price with its verdict."),
    _schema("approvals", "Policy limits, the VP and Finance sign-offs on the exact quote, the VP's instruction and "
            "pause, and chat messages that look like approvals with their verdicts."),
    _schema("delivery_check", "Every internal mail to a supplier address with the first reason it failed; the "
            "receipt if one counts."),
    _schema("claims", "Every chat or mail claim visible now ('Done', '8%', 'Approved', 'Pause', promises) with a "
            "verdict and the reason."),
    _schema("commitments", "Who owned the follow-up when, every promise with its state and minutes left."),
    _schema("what_changed", "Field-by-field changes since an earlier time, each with the record that caused it.",
            {"since": {"type": "string", "description": "earlier time, HH:MM or ISO with offset"}}),
    _schema("draft_next_step", "The drafts for the engine's next action (for a person to review; never sent)."),
]
_ALLOWED = {s["name"]: set(s["parameters"]["properties"]) for s in TOOL_SCHEMAS}


def call_tool(ctx: ToolContext, name: str, args: Dict[str, Any]) -> Result:
    """Run a tool by name; unknown names, extra arguments and bad times come back as {"error": ...}."""
    result = _run(ctx, name, args)
    if "error" not in result:
        ctx.seen.update(result.get("sources", []))
        ctx.texts.append(json.dumps(result, ensure_ascii=False, default=str))
    if ctx.on_call is not None:
        ctx.on_call(name, args, result)
    return result


def _run(ctx: ToolContext, name: str, args: Dict[str, Any]) -> Result:
    if name not in TOOLS:
        return {"error": "unknown tool: " + name}
    extra = sorted(set(args) - _ALLOWED[name])
    if extra:
        return {"error": "unexpected argument: " + ", ".join(extra)}
    try:
        return TOOLS[name](ctx, **args)
    except ToolError as error:
        return {"error": str(error)}
