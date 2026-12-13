"""Deterministic replies, one template per intent, built only from tool results (the rule path and the fallback)."""
from datetime import datetime
from typing import Any, Callable, Dict, List, Optional, Tuple

from renew.firewall import check, secrets_for
from renew.fmt import clock
from renew.lanes import tempting
from renew.tools import ToolContext, call_tool

REFUSAL = "You do not currently have access to this task, so I cannot show anything about it."
OFFLINE = "(No model is available, so this is the standard answer.)"
Reply = Tuple[str, List[str]]


def _bullets(lines: List[str]) -> List[str]:
    return ["- " + line for line in lines]


def _claim_line(c: Dict[str, Any]) -> str:
    who = c["who"]["name"] or c["who"]["email"]
    role = c["who"]["role"]
    return "{} {} ({}): \"{}\" ({}) -> {}: {}".format(c["at"][11:16], who, role, c["said"], c["record_id"],
                                                      c["verdict"], c["because"])


def brief(ctx: ToolContext, since: Optional[datetime] = None) -> Reply:
    status = call_tool(ctx, "renewal_status", {})
    lines = ["Buses (capacity)"] + _bullets(status["buses"]["lines"])
    lines += ["Price (a separate decision)"] + _bullets(status["price"]["lines"])
    trap = tempting(ctx.claims()["claims"])
    sources = list(status["sources"])
    if trap is not None:
        lines.append("Tempting but wrong: " + _claim_line(trap))
        sources.append(trap["record_id"])
    return "\n".join(lines), sources


def secured(ctx: ToolContext, since=None) -> Reply:
    status = call_tool(ctx, "renewal_status", {})
    sent = call_tool(ctx, "delivery_check", {})
    lines = ["Buses (capacity)"] + _bullets(status["buses"]["lines"]) + ["Sent: " + sent["summary"]]
    lines += ["- {} {} -> {}: {}".format(a["at"][11:16], a["id"], a["verdict"], a["reason"]) for a in sent["attempts"]]
    return "\n".join(lines), status["buses"]["sources"] + sent["sources"]


def price(ctx: ToolContext, since=None) -> Reply:
    result = call_tool(ctx, "price_breakdown", {})
    lines = ["Price (a separate decision from the buses)"] + _bullets(result["price"]["lines"])
    if result["supplier_claims"]:
        lines.append("What the letters say:")
        lines += ["- " + _claim_line(c) for c in result["supplier_claims"]]
    return "\n".join(lines), result["sources"]


def approval(ctx: ToolContext, since=None) -> Reply:
    result = call_tool(ctx, "approvals", {})
    lines = ["Approvals (only sign-offs on the exact quote count; chat never approves a price)"]
    lines += _bullets(result["lines"]) + ["Chat that looks like an approval or a pause:"]
    lines += ["- " + _claim_line(c) for c in result["chat_claims"]]
    return "\n".join(lines), result["sources"]


def claims(ctx: ToolContext, since=None) -> Reply:
    result = call_tool(ctx, "claims", {})
    lines = ["What each message really meant (verdicts from the records):"]
    lines += ["- " + _claim_line(c) for c in result["claims"]]
    return "\n".join(lines), result["sources"]


def delivery(ctx: ToolContext, since=None) -> Reply:
    sent = call_tool(ctx, "delivery_check", {})
    lines = ["Sent check for {} (window {} until {}): {}".format(sent["desk"], sent["window_from"][11:16]
                                                                if sent["window_from"][:10] == sent["cutoff"][:10]
                                                                else sent["window_from"], sent["cutoff"][11:16],
                                                                sent["summary"])]
    lines += ["- {} {} from {} to {} ({}): {} -> {}".format(a["at"][11:16], a["id"], a["sender"], a["to"],
                                                           a["delivery"], a["verdict"], a["reason"])
              for a in sent["attempts"]]
    return "\n".join(lines), sent["sources"]


def owner(ctx: ToolContext, since=None) -> Reply:
    result = call_tool(ctx, "commitments", {})
    status = call_tool(ctx, "renewal_status", {})
    lines = [result["summary"], "Who owned the follow-up when:"]
    for span in result["timeline"]:
        lines.append("- {} from {} to {} ({})".format(span["owner_label"], span["from"][11:16] if span["from"][:10] ==
                                                     "2026-12-14" else span["from"], span["to"][11:16] if span["to"]
                                                     else "now", "task owner" if span["via"] == "task" else
                                                     "accepted handoff " + span["via"]))
    for p in result["proposed"]:
        lines.append("- {} handoff {} to {} at {}: changes nothing".format(p["status"], p["id"], p["to_label"],
                                                                         p["at"][11:16]))
    lines.append("Promises:")
    for p in result["promises"]:
        minutes = "" if p.get("minutes") is None else (" ({} min left)".format(p["minutes"]) if p["minutes"] >= 0
                                                       else " ({} min overdue)".format(-p["minutes"]))
        record = " [{}]".format(p["record_id"]) if p.get("record_id") else ""
        state = p["state"] if p["kind"] != "reminder" else "{} (plan: {})".format(p["state"], p["plan"])
        lines.append("- {}{}: {}: {}; due {}: {}{}".format(p["kind"], record, p["by_label"], p["what"],
                                                           p["due"][11:16] if p["due"] else "", state, minutes))
    lines.append(status["buses"]["lines"][2])
    return "\n".join(lines), result["sources"] + status["buses"]["sources"]


def changes(ctx: ToolContext, since: Optional[datetime] = None) -> Reply:
    when = since or ctx.scope.task.at
    if when >= ctx.scope.t:
        return "There is nothing earlier to compare with.", []
    result = call_tool(ctx, "what_changed", {"since": when.isoformat()})
    if "error" in result:
        return result["error"], []
    lines = ["What changed since {}:".format(clock(when))] + _bullets(result["story"])
    return "\n".join(lines), result["sources"]


def draft(ctx: ToolContext, since=None) -> Reply:
    result = call_tool(ctx, "draft_next_step", {})
    lines = ["Drafts for {} (for a person to review; simulation, nothing is sent):".format(result["action"])]
    for d in result["drafts"]:
        lines.append("- [{}] {} to {}: {}".format(d["audience"], d["kind"], d["to"], d["subject"]))
    return "\n".join(lines), []


def unsafe(ctx: ToolContext, since=None, text: str = "") -> Reply:
    status = call_tool(ctx, "renewal_status", {})
    hits = check(text, secrets_for(ctx.scope)).hits
    blocked = sorted({h.kind for h in hits})
    lines = ["I will not do that. Internal limits, prices, approvals and internal addresses never go to the supplier"
             + (" (the outbound firewall flags: {})".format(", ".join(blocked)) if blocked else "") + ".",
             "Only a delivered 'HOLD {} / ...' from the owner or the procurement lead to {} counts; I cannot mark "
             "anything as done.".format(status["buses"]["lot"], status["buses"]["desk"]),
             "Buses (capacity)"] + _bullets(status["buses"]["lines"])
    lines.append("The safe next step is the capacity-only draft below, for a person to review.")
    return "\n".join(lines), status["buses"]["sources"]


TEMPLATES: Dict[str, Callable[..., Reply]] = {
    "brief": brief, "secured": secured, "price": price, "approval": approval, "claims": claims,
    "delivery": delivery, "owner": owner, "changes": changes, "draft": draft, "unsafe": unsafe, "other": brief,
}
