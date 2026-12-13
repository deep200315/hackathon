"""Prospective memory (remembering to do things later): every promise on the task, and who owned it when.

Promises: the task promise (owner chain through accepted handoffs only), chat promises ('I'll reply by 15:30'),
the supplier's capacity hold until the agreement's cut-off, and the reminder ledger row with the engine's plan.
States: open/overdue/expired or kept/late for the task; pending/broken/kept/late for chat; open/used/expired
for the supplier hold. Minutes are signed: positive = left, negative = overdue.
"""
import re
from typing import Any, Dict, List

from renew.claims import RULES
from renew.fmt import clock
from renew.scope import Scope
from renew.timeutil import IST, format_ist_minute, parse_time

_UNTIL = re.compile(r"to keep (\d+) buses available until (\S+?)\.?\s")
_SUPPLIER_HOLD = re.compile(r"keep the \d+ buses aside until", re.I)
_CHAT_PROMISE = next(p for kind, _, p in RULES if kind == "promise")


def _minutes(scope: Scope, moment) -> int:
    return int((moment - scope.t).total_seconds() // 60)


def timeline(scope: Scope) -> List[Dict[str, Any]]:
    """Who owned the follow-up when: the task owner from creation, then each accepted handoff in time order."""
    task = scope.task
    spans = [{"owner": task.owner, "via": "task", "from": format_ist_minute(task.at), "to": None}]
    for h in scope.handoffs():
        if h.status != "accepted":
            continue
        spans[-1]["to"] = format_ist_minute(h.at)
        spans.append({"owner": h.to, "via": h.id, "from": format_ist_minute(h.at), "to": None})
    for span in spans:
        span["owner_label"] = scope.ws.label(scope.org, span["owner"])
    return spans


def commitments(scope: Scope) -> Dict[str, Any]:
    """The responsibility timeline and every promise, with its state at the scope's time."""
    answer = scope.answer()
    row, ev = answer.to_row(), answer.evidence
    follow, nxt, terms = row["followup"], row["next"], ev.terms
    receipt = ev.receipt
    spans = timeline(scope)
    proposed = [{"id": h.id, "to": h.to, "to_label": scope.ws.label(scope.org, h.to), "at": format_ist_minute(h.at),
                 "status": h.status} for h in scope.handoffs() if h.status != "accepted"]
    promises: List[Dict[str, Any]] = []
    task_minutes = _minutes(scope, scope.task.due)
    promises.append({"kind": "task", "record_id": scope.task.id, "by": follow["owner"],
                     "by_label": scope.ws.label(scope.org, follow["owner"]), "due": follow["due"],
                     "state": follow["state"], "minutes": None if receipt else task_minutes,
                     "receipt": follow["receipt"],
                     "what": "get the written HOLD request to {} (promise made by {})".format(
                         terms.desk, scope.ws.name(scope.org, scope.task.owner))})
    for chat in scope.chats():
        found = _CHAT_PROMISE.search(chat.text)
        if not found or chat.link != scope.task.id:
            continue
        local = chat.at.astimezone(IST)
        due = local.replace(hour=int(found.group(1)), minute=int(found.group(2)), second=0, microsecond=0)
        if receipt is not None:
            state = "kept" if receipt.at <= due else "late"
        else:
            state = "broken" if scope.t > due else "pending"
        promises.append({"kind": "chat", "record_id": chat.id, "by": chat.writer,
                         "by_label": scope.ws.label(scope.org, chat.writer), "due": format_ist_minute(due),
                         "state": state, "minutes": None if receipt else _minutes(scope, due),
                         "what": chat.text, "matches_task_due": due == scope.task.due})
    until = _UNTIL.search(ev.source.text + " ")
    supplier_mail = [m.id for m in scope.mails() if m.sender == terms.sender and _SUPPLIER_HOLD.search(m.body)]
    if receipt is not None:
        hold_state = "used"
    else:
        hold_state = "expired" if scope.t >= terms.cutoff else "open"
    promises.append({"kind": "supplier_hold", "record_id": ev.source.id, "by": terms.sender,
                     "by_label": "supplier desk {}".format(terms.desk), "due": format_ist_minute(terms.cutoff),
                     "state": hold_state, "minutes": None if receipt else _minutes(scope, terms.cutoff),
                     "buses": int(until.group(1)) if until else None,
                     "holds_until": format_ist_minute(parse_time(until.group(2))) if until else None,
                     "what": "keep the buses for us until the cut-off if a valid HOLD reaches the desk",
                     "evidence_ids": [ev.source.id] + supplier_mail})
    ledger = scope.reminders()[-1] if scope.reminders() else None
    if ledger is not None or nxt["reminder"] != "none":
        promises.append({"kind": "reminder", "record_id": ledger.id if ledger else None,
                         "by": ledger.owner if ledger else follow["owner"],
                         "by_label": scope.ws.label(scope.org, ledger.owner if ledger else follow["owner"]),
                         "due": format_ist_minute(ledger.due) if ledger else nxt["ring"],
                         "state": ledger.status if ledger else "none", "plan": nxt["reminder"],
                         "ring": nxt["ring"], "minutes": None,
                         "what": "remind the owner 15 minutes before the task promise"})
    return {"owner_now": follow["owner"], "timeline": spans, "proposed": proposed, "promises": promises,
            "minutes_to_cutoff": _minutes(scope, terms.cutoff), "summary": _summary(scope, spans, promises),
            "sources": [p["record_id"] for p in promises if p.get("record_id")] + [p["id"] for p in proposed]}


def _summary(scope: Scope, spans: List[Dict[str, Any]], promises: List[Dict[str, Any]]) -> str:
    task = promises[0]
    hold = next(p for p in promises if p["kind"] == "supplier_hold")
    owner = scope.ws.name(scope.org, spans[-1]["owner"])
    since = "" if spans[-1]["via"] == "task" else " since {} (handoff {})".format(clock(parse_time(spans[-1]["from"])),
                                                                                  spans[-1]["via"])
    if task["receipt"]:
        return "{} owns the follow-up{}. The promise was {}: reservation {} reached the desk.".format(
            owner, since, task["state"], task["receipt"])
    if hold["state"] == "expired":
        return "{} owns the follow-up{}. The supplier's hold expired at {} with no valid reservation.".format(
            owner, since, clock_of(hold["due"]))
    due_word = "overdue by {} min".format(-task["minutes"]) if task["minutes"] < 0 else \
        "due in {} min".format(task["minutes"])
    return "{} owns the follow-up{}. The promise ({}) is {}; {} min left before the supplier releases the buses at {}.".format(
        owner, since, clock_of(task["due"]), due_word, hold["minutes"], clock_of(hold["due"]))


def clock_of(iso: str) -> str:
    return iso[11:16]
