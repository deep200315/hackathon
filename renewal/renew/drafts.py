"""Drafts for a person to review, one set per engine action. Nothing here is ever sent.

request_hold  -> reminder for the current owner (the engine's create/keep/replace and ring time) and a
                 capacity-only supplier HOLD to the agreement desk, from the owner, starting 'HOLD <lot> / '
escalate      -> internal escalation (never claims the buses are secured) and cancel a live reminder
pause_contact -> internal note asking the owner to resolve the VP's pause; NO supplier draft
review_price  -> internal summary of the approved figures for human review; the reservation is still open,
                 so the reminder and the capacity-only HOLD stay
closed        -> evidence summary and cancel the live reminder
Supplier-bound text is always checked by the firewall before it is proposed.
"""
import re
from dataclasses import dataclass, replace
from typing import List, Optional

from renew.fmt import clock, clock_of, inr, pct
from renew.scope import Scope
from renew.timeutil import format_ist_minute, parse_time

_UNTIL = re.compile(r"to keep (\d+) buses available until (\S+?)\.?\s")


@dataclass(frozen=True)
class Draft:
    kind: str                 # reminder | supplier_hold | escalation | pause_note | price_review | evidence_summary | cancel_reminder
    audience: str             # internal | supplier
    to: str
    to_label: str
    sender: str
    subject: str
    body: str
    op: str                   # create | keep | replace | cancel | propose
    action: str               # the engine's next.action
    ring: Optional[str] = None
    owner: Optional[str] = None
    written_by: str = "rules"  # rules | model
    org: str = ""
    task: str = ""

    def to_json(self) -> dict:
        return dict(self.__dict__)


def hold_terms(scope: Scope):
    """(bus count, held-until ISO) from the agreement text, or (None, None)."""
    found = _UNTIL.search(scope.answer().evidence.source.text + " ")
    if not found:
        return None, None
    return int(found.group(1)), format_ist_minute(parse_time(found.group(2)))


def supplier_hold(scope: Scope, owner: str, action: str) -> Draft:
    """The capacity-only HOLD, from the current owner to the agreement desk. No prices, no approvals."""
    ws, org = scope.ws, scope.org
    terms = scope.answer().evidence.terms
    buses, until = hold_terms(scope)
    person = ws.person(org, owner)
    what = "the {} buses".format(buses) if buses else "the buses"
    body = ("HOLD {lot} / Monday night shift\nPlease keep {what} for the night shift available{until}, as set out in "
            "schedule {lot}. This message only reserves capacity.\n{name}").format(
                lot=terms.lot, what=what, until=" until {}".format(until) if until else "",
                name=person.name if person else "")
    return Draft("supplier_hold", "supplier", terms.desk, "supplier booking desk", person.email if person else "",
                 "HOLD {}".format(terms.lot), body, "propose", action, owner=owner)


def reminder(scope: Scope, row: dict) -> Draft:
    ws, org = scope.ws, scope.org
    follow, nxt, terms = row["followup"], row["next"], scope.answer().evidence.terms
    owner = ws.person(org, follow["owner"])
    passed = parse_time(nxt["ring"]) <= scope.t
    body = ("{first}, the written HOLD request for schedule {lot} has not reached {desk}. The promise was {due}; the "
            "supplier releases the buses at {cutoff}. Please send a capacity-only HOLD from your own address now."
            "{late}").format(first=owner.name.split(" ")[0] if owner else "Hello", lot=terms.lot, desk=terms.desk,
                             due=clock_of(follow["due"]), cutoff=clock(terms.cutoff),
                             late=" (This reminder was due at {}; it is shown now because that time has passed.)".format(
                                 clock_of(nxt["ring"])) if passed else "")
    return Draft("reminder", "internal", owner.email if owner else follow["owner"],
                 ws.label(org, follow["owner"]), "chief", "Reminder: HOLD {} before {}".format(terms.lot, clock(terms.cutoff)),
                 body, nxt["reminder"], nxt["action"], ring=nxt["ring"], owner=follow["owner"])


def _viewer(scope: Scope):
    person = scope.ws.person(scope.org, scope.viewer)
    return (person.email if person else scope.viewer), scope.ws.label(scope.org, scope.viewer)


def _cancel(scope: Scope, row: dict) -> Draft:
    ledger = row["next"]["ledger"]
    return Draft("cancel_reminder", "internal", "chief", "the reminder ledger", "chief",
                 "Cancel reminder {}".format(ledger), "Cancel the live reminder {}: {}".format(
                     ledger, "the reservation is complete" if row["followup"]["receipt"] else "the window has closed"),
                 "cancel", row["next"]["action"], owner=row["followup"]["owner"])


def drafts_for(scope: Scope) -> List[Draft]:
    """The drafts for the engine's next action at the scope's time."""
    answer = scope.answer()
    row, ev = answer.to_row(), answer.evidence
    action, follow, terms = row["next"]["action"], row["followup"], ev.terms
    to, label = _viewer(scope)
    ws, org = scope.ws, scope.org
    out: List[Draft] = []
    if action == "closed":
        receipt = ev.receipt
        buses, until = hold_terms(scope)
        price = row["price"]
        body = ("Reservation complete: {rid} from {who} reached {desk} at {at} ({state} against the {due} promise). "
                "The buses are held{until}. Price remains a separate decision{price}.").format(
                    rid=receipt.id, who=ws.sender_label(org, receipt.sender), desk=terms.desk, at=clock(receipt.at),
                    state=follow["state"], due=clock_of(follow["due"]),
                    until=" until {}".format(until) if until else "",
                    price="" if price is None else ": the valid quote is {} ({} a year, {})".format(
                        price["quote"], inr(price["annual"]),
                        "cleared by Finance and the VP" if row["approval"]["cleared"] else "not yet cleared"))
        out.append(Draft("evidence_summary", "internal", to, label, "chief", "Buses reserved: evidence", body,
                         "propose", action))
    elif action == "escalate":
        body = ("No valid HOLD reached {desk} before the {cutoff} cut-off, so the buses are not secured and the supplier "
                "may give them to another plant. Do not tell the plant manager the buses are booked. {owner} owned the "
                "follow-up. Decide internally how to get the night shift home; the price decision is separate.").format(
                    desk=terms.desk, cutoff=clock(terms.cutoff), owner=ws.label(org, follow["owner"]))
        out.append(Draft("escalation", "internal", to, label, "chief", "Missed window: {} buses not secured".format(
            terms.lot), body, "propose", action, owner=follow["owner"]))
    elif action == "pause_contact":
        chat = ev.instruction
        owner = ws.person(org, follow["owner"])
        body = ("{vp} paused supplier contact on this task ({cid} at {at}: \"{text}\"). Do not write to the supplier until "
                "the same VP gives a later instruction on this task. Resolve it internally before {cutoff}: ask whether "
                "a capacity-only HOLD may go to the booking desk.").format(
                    vp=ws.label(org, chat.writer), cid=chat.id, at=clock(chat.at), text=chat.text,
                    cutoff=clock(terms.cutoff))
        out.append(Draft("pause_note", "internal", owner.email if owner else follow["owner"],
                         ws.label(org, follow["owner"]), "chief", "Supplier contact is paused", body, "propose", action,
                         owner=follow["owner"]))
    elif action == "review_price":
        price, approval = row["price"], row["approval"]
        quote = ev.quote
        body = ("For human review (nothing is signed or sent): quote r{rev} ({qid}, letter {letter}) has both approvals: "
                "Finance {fin} (cleared) and VP {vp}. Annual {annual}, an increase of {inc} ({rate}) over the current "
                "{current}; year one {y1} with Mobilisation once. The reservation is still open: {owner} must get a "
                "HOLD to {desk} before {cutoff}.").format(
                    rev=quote.revision, qid=quote.id, letter=price["letter"], fin=approval["finance"],
                    vp=approval["vp"], annual=inr(price["annual"]), inc=inr(price["increase"]), rate=pct(price["bps"]),
                    current=inr(row["agreement"]["current"]), y1=inr(price["year_one"]),
                    owner=ws.label(org, follow["owner"]), desk=terms.desk, cutoff=clock(terms.cutoff))
        out.append(Draft("price_review", "internal", to, label, "chief", "Price ready for review: r{}".format(
            quote.revision), body, "propose", action))
    if action in ("request_hold", "review_price", "pause_contact") and row["next"]["ring"]:
        out.insert(0, reminder(scope, row))
    if action in ("request_hold", "review_price"):
        out.append(supplier_hold(scope, follow["owner"], action))
    if row["next"]["reminder"] == "cancel":
        out.append(_cancel(scope, row))
    return [replace(d, org=org, task=scope.task.id) for d in out]
