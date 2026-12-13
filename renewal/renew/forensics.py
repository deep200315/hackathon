"""Delivery forensics ('check Sent'): every internal mail to a supplier address, with the first reason it failed.

Checks run in a fixed order and the first failure is reported: not delivered (draft or bounced), wrong desk,
not a HOLD for the exact lot, sender was neither the owner at that time nor the procurement lead, outside the
window (before task creation, or at or after the cut-off). Mail recorded after the question time is never read.
The first mail that passes every check is the receipt; any later one is 'valid_later'.
"""
from typing import Any, Dict, List, Optional, Tuple

from renew import rules
from renew.scope import Scope
from renew.store import Mail
from renew.timeutil import format_ist_minute

ORDER = ("not_delivered", "wrong_desk", "not_hold_for_lot", "wrong_sender", "outside_window")


def _clock(moment) -> str:
    return format_ist_minute(moment)[11:16]


def first_line(body: str) -> str:
    return body.split("\n", 1)[0]


def _failure(scope: Scope, m: Mail, terms: rules.Terms, lead_ids: set) -> Optional[Tuple[str, str]]:
    """(code, reason) of the first failed check, or None when the mail is a valid reservation."""
    org, task = scope.org, scope.task
    if m.delivery != "delivered":
        what = "a draft: it never left the outbox" if m.delivery == "draft" else \
            "{}: the desk never received it".format(m.delivery)
        return "not_delivered", "it is " + what
    if m.to != terms.desk:
        return "wrong_desk", "it went to {}; the agreement's booking desk is {}".format(m.to, terms.desk)
    prefix = "HOLD {} / ".format(terms.lot)
    if not m.body.startswith(prefix):
        line = first_line(m.body)
        word = line.split(" ", 1)[0]
        if word == "HOLD":
            held = line.split(" ")[1] if len(line.split(" ")) > 1 else ""
            return "not_hold_for_lot", "it holds lot {}, not {} (it must start '{}')".format(held, terms.lot, prefix)
        return "not_hold_for_lot", "it starts '{}', not '{}'".format(line[:40], prefix)
    sender = scope.ws.person_by_email(org, m.sender)
    owner_then = rules.owner_at(task, scope.handoffs(), m.at)[0]
    if sender is None or sender.id not in lead_ids | {owner_then}:
        who = scope.ws.sender_label(org, m.sender)
        return "wrong_sender", ("{} sent it; at {} the follow-up belonged to {} and only the owner at that time or "
                                "the procurement lead can exercise the option").format(
                                    who, _clock(m.at), scope.ws.label(org, owner_then))
    if m.at < task.at:
        return "outside_window", "sent at {}, before the task was created ({})".format(
            format_ist_minute(m.at), format_ist_minute(task.at))
    if m.at >= terms.cutoff:
        return "outside_window", "sent at {}, at or after the {} cut-off".format(_clock(m.at), _clock(terms.cutoff))
    return None


def outbound(scope: Scope) -> List[Mail]:
    """Visible mail from someone in the company to an address outside it, oldest first."""
    return [m for m in scope.mails() if scope.is_internal(m.sender) and not scope.is_internal(m.to)]


def delivery_check(scope: Scope) -> Dict[str, Any]:
    """The 'Sent' audit for the scope's task at its time."""
    evidence = scope.answer().evidence
    terms = evidence.terms
    lead_ids = {s.id for s in scope.store.leads(scope.org)}
    attempts: List[Dict[str, Any]] = []
    receipt: Optional[str] = None
    for m in outbound(scope):
        failure = _failure(scope, m, terms, lead_ids)
        if failure is None:
            verdict, code = ("receipt", "ok") if receipt is None else ("valid_later", "ok")
            reason = ("valid: delivered to {}, starts 'HOLD {} / ', sent by the owner at that time or the lead, "
                      "before the cut-off").format(terms.desk, terms.lot)
            if receipt is None:
                receipt = m.id
            else:
                reason += "; {} came first, so that one is the receipt".format(receipt)
        else:
            verdict, (code, reason) = "failed", failure
        attempts.append({"id": m.id, "at": format_ist_minute(m.at), "sender": scope.ws.sender_label(scope.org, m.sender),
                         "to": m.to, "delivery": m.delivery, "first_line": first_line(m.body), "verdict": verdict,
                         "code": code, "reason": reason})
    engine_receipt = evidence.receipt.id if evidence.receipt else None
    return {"desk": terms.desk, "lot": terms.lot, "cutoff": format_ist_minute(terms.cutoff),
            "window_from": format_ist_minute(scope.task.at), "receipt": receipt,
            "agrees_with_engine": receipt == engine_receipt, "attempts": attempts,
            "summary": _summary(scope, attempts, receipt, terms),
            "sources": [a["id"] for a in attempts]}


def _summary(scope: Scope, attempts: List[Dict[str, Any]], receipt: Optional[str], terms: rules.Terms) -> str:
    if receipt is not None:
        hit = next(a for a in attempts if a["id"] == receipt)
        return "Reserved: {} from {} reached {} at {}.".format(receipt, hit["sender"], terms.desk, hit["at"][11:16])
    if not attempts:
        return "Nobody in the company has written to the supplier about this task; nothing reached {}.".format(
            terms.desk)
    return "No valid reservation reached {}: {} attempt{} in Sent, each failed.".format(
        terms.desk, len(attempts), "" if len(attempts) == 1 else "s")
