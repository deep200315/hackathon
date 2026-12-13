"""The two lanes the README asks for, kept apart in every answer.

Buses (capacity): reserved or not, by whom, the cut-off, the owner and the next action.
Price: original -> current -> offered annual -> year one, the real increase against the supplier's claim, the
internal limits, and who approved which version. Everything here is read off the engine and the claim audit.
"""
from typing import Any, Dict, List, Optional

from renew.claims import audit_claims
from renew.commitments import commitments
from renew.fmt import clock, clock_of, inr, pct
from renew.forensics import delivery_check
from renew.money import once_charge
from renew.scope import Scope
from renew.timeutil import format_ist_minute

TEMPTING_ORDER = ("done", "fleet_increase", "approval_chat", "booked", "pause", "handoff_offer", "old_number",
                  "first_proposal")


def buses_lane(scope: Scope) -> Dict[str, Any]:
    ans = scope.answer()
    row, ev = ans.to_row(), ans.evidence
    follow, nxt, terms = row["followup"], row["next"], ev.terms
    ws, org = scope.ws, scope.org
    sent = delivery_check(scope)
    promises = commitments(scope)
    minutes = promises["minutes_to_cutoff"]
    reserved = follow["receipt"] is not None
    failed = sum(1 for a in sent["attempts"] if a["verdict"] == "failed")
    owner = ws.label(org, follow["owner"])
    owner_name = ws.name(org, follow["owner"])
    if reserved:
        receipt = ev.receipt
        status = "RESERVED: {} from {} reached {} at {} ({}; the promise was {}).".format(
            receipt.id, ws.sender_label(org, receipt.sender), terms.desk, clock(receipt.at), follow["state"],
            clock_of(follow["due"]))
    elif scope.t >= terms.cutoff:
        status = ("NOT secured: no valid HOLD reached {} before the {} cut-off ({} attempt{} in Sent failed). "
                  "The supplier may release the buses.").format(terms.desk, clock(terms.cutoff), failed,
                                                                "" if failed == 1 else "s")
    else:
        status = ("NOT reserved: no valid HOLD has reached {} ({} attempt{} in Sent failed). {} min left before the "
                  "supplier releases the buses at {}.").format(terms.desk, failed, "" if failed == 1 else "s",
                                                               minutes, clock(terms.cutoff))
    since = "" if follow["handoff"] is None else " since handoff {} was accepted at {}".format(
        follow["handoff"], clock(next(h.at for h in scope.handoffs() if h.id == follow["handoff"])))
    owner_line = "Follow-up owner: {}{}; the promise due {} is {}.".format(owner, since, clock_of(follow["due"]),
                                                                          follow["state"])
    action = nxt["action"]
    reminder = "" if not nxt["ring"] else " Reminder: {} (ring time {}{}).".format(
        nxt["reminder"], clock_of(nxt["ring"]), ", already passed, so it is surfaced now" if nxt["ring"] <=
        format_ist_minute(scope.t) else "")
    if action in ("request_hold", "review_price"):
        step = ("Next ({}): {} sends a capacity-only 'HOLD {} / ...' from their own address to {} now; a draft is "
                "ready for review.{}").format(action, owner_name, terms.lot, terms.desk, reminder)
        if action == "review_price":
            step += " The approved price is ready for human review (see Price)."
    elif action == "pause_contact":
        instruction = ev.instruction
        step = ("Next (pause_contact): {} paused supplier contact ({}). {} must resolve the pause internally before "
                "anyone writes to the supplier; there is no supplier draft.{}").format(
                    ws.label(org, instruction.writer), instruction.id, owner_name, reminder)
    elif action == "escalate":
        step = ("Next (escalate): flag the missed window internally. Do not tell the plant manager the buses are "
                "booked.{}").format(" Cancel live reminder {}.".format(nxt["ledger"]) if nxt["reminder"] == "cancel" else "")
    else:
        step = "Next (closed): nothing more is needed for the buses.{}".format(
            " Cancel live reminder {}.".format(nxt["ledger"]) if nxt["reminder"] == "cancel" else "")
    return {"reserved": reserved, "receipt": follow["receipt"], "desk": terms.desk, "lot": terms.lot,
            "cutoff": format_ist_minute(terms.cutoff), "minutes_to_cutoff": minutes, "owner": follow["owner"],
            "owner_label": owner, "handoff": follow["handoff"], "state": follow["state"], "due": follow["due"],
            "action": action, "reminder": nxt["reminder"], "ring": nxt["ring"], "ledger": nxt["ledger"],
            "attempts_failed": failed, "lines": [status, owner_line, step],
            "sources": [i for i in [follow["receipt"], follow["handoff"], nxt["ledger"], scope.task.id] if i]}


def fleet_claim(scope: Scope, letter: Optional[str], claims: Optional[List[dict]] = None) -> Optional[dict]:
    """The supplier's own 'fleet increase' claim on the letter that carries the valid quote."""
    claims = claims if claims is not None else audit_claims(scope)["claims"]
    return next((c for c in claims if c["kind"] == "fleet_increase" and c["record_id"] == letter), None)


def price_lane(scope: Scope, claims: Optional[List[dict]] = None) -> Dict[str, Any]:
    ans = scope.answer()
    row, ev = ans.to_row(), ans.evidence
    agreement, price, approval = row["agreement"], row["price"], row["approval"]
    ws, org = scope.ws, scope.org
    lines: List[str] = []
    riders = ", ".join(agreement["riders"]) or "none"
    lines.append("Signed {} a year (Fleet only) -> today {} with the riders in force ({}).".format(
        inr(agreement["original"]), inr(agreement["current"]), riders))
    claim = None
    if price is None:
        lines.append("No valid offer is visible yet, so there is no increase to compare.")
    else:
        quote = ev.quote
        mobilisation = once_charge(quote.lines, "Mobilisation")
        lines.append(("Offer r{} ({}, letter {}): {} a year (Fleet + mandatory Dispatch; optional GPS, taxes and the "
                      "refundable deposit excluded); year one {} with Mobilisation {} once.").format(
                          quote.revision, quote.id, price["letter"], inr(price["annual"]), inr(price["year_one"]),
                          inr(mobilisation)))
        claim = fleet_claim(scope, price["letter"], claims)
        said = ""
        if claim is not None and claim["verdict"] == "misleading":
            said = "; the supplier's '{}' ({}) counts Fleet alone and leaves out the mandatory Dispatch line".format(
                claim["claimed"], claim["record_id"])
        lines.append("Real increase: {} a year ({}){}.".format(inr(price["increase"]), pct(price["bps"]), said))
    policy = ev.policy
    if policy is not None:
        within = "over a limit" if approval["over_limit"] else "within both limits"
        lines.append("Internal limits (never for the supplier): {} and year one {} under policy {}: {}.".format(
            pct(policy.max_bps), inr(policy.year_one_limit), policy.id, within))
    votes = []
    for role in ("finance", "vp"):
        vote = approval[role]
        if vote is None:
            votes.append("{} none".format("Finance" if role == "finance" else "VP"))
            continue
        signoff = next(s for s in scope.signoffs() if s.id == vote)
        votes.append("{} {} by {}: {}".format("Finance" if role == "finance" else "VP", vote, ws.label(org, signoff.by),
                                             signoff.decision))
    if price is not None:
        lines.append("Approvals on r{} ({}): {} -> {}.".format(
            ev.quote.revision, price["quote"], "; ".join(votes),
            "cleared for human review" if approval["cleared"] else "not cleared"))
    if ev.instruction is not None:
        lines.append("VP instruction {} ({}): \"{}\" -> {}.".format(
            ev.instruction.id, clock(ev.instruction.at), ev.instruction.text,
            "supplier contact is paused" if approval["paused"] else "contact is not paused; chat cannot approve a price"))
    sources = [agreement["source"]] + agreement["riders"]
    if price:
        sources += [price["quote"], price["letter"]]
    sources += [i for i in (approval["policy"], approval["finance"], approval["vp"], approval["instruction"]) if i]
    return {"original": agreement["original"], "current": agreement["current"], "price": price,
            "over_limit": approval["over_limit"], "cleared": approval["cleared"], "paused": approval["paused"],
            "limits": None if policy is None else {"policy": policy.id, "max_bps": policy.max_bps,
                                                   "year_one_limit": policy.year_one_limit},
            "supplier_claim": None if claim is None else {k: claim[k] for k in ("record_id", "claimed", "verdict",
                                                                                 "because")},
            "lines": lines, "sources": sources}


def tempting(claims: List[dict]) -> Optional[dict]:
    """The one tempting record most likely to mislead, by a fixed priority."""
    wrong = [c for c in claims if c["verdict"] in ("misleading", "not_about_this", "does_not_count", "false")]
    for kind in TEMPTING_ORDER:
        matching = [c for c in wrong if c["kind"] == kind]
        if matching:
            return sorted(matching, key=lambda c: c["table"] != "chat")[0]   # a chat 'Done' is the classic trap
    return wrong[0] if wrong else None
