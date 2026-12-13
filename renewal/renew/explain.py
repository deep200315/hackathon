"""Plain-English explanation of one answer, built only from the evidence the engine returned."""
import re
from typing import List, Optional

from renew.engine import Answer
from renew.rules import Rejection
from renew.timeutil import format_ist_minute

_CLAIM = re.compile(r"increase is (-?[\d.]+%)")


def _money(rupees: int) -> str:
    """Whole rupees with Indian digit grouping, e.g. INR 52,80,000."""
    sign, digits = ("-" if rupees < 0 else ""), str(abs(rupees))
    head, tail = digits[:-3], digits[-3:]
    groups = []
    while len(head) > 2:
        groups.insert(0, head[-2:])
        head = head[:-2]
    if head:
        groups.insert(0, head)
    return "INR {}{}".format(sign, ",".join(groups + [tail]))


def _percent(bps: int) -> str:
    sign = "-" if bps < 0 else ""
    return "{}{}.{:02d}%".format(sign, abs(bps) // 100, abs(bps) % 100)


def render(answer: Answer) -> str:
    """Explain an answer to the person who asked: question, answer, evidence, one rejected record."""
    q, row, ev = answer.question, answer.to_row(), answer.evidence
    lines = ["Question {} at {} (viewer {})".format(q.id, format_ist_minute(q.at), q.viewer)]
    if answer.groups is None:
        lines.append("Answer: you do not currently have access to this task, so nothing about it is shown.")
        return "\n".join(lines)
    lines += _agreement(row, ev) + _price(row, ev) + _approval(row, ev) + _followup(row, ev)
    lines += _rejection(ev)
    return "\n".join(lines)


def _agreement(row: dict, ev) -> List[str]:
    a = row["agreement"]
    riders = ", ".join(a["riders"]) or "none"
    return ["Agreement {} (lot {}). Written requests go to {} before {}.".format(
                a["source"], a["lot"], a["desk"], a["cutoff"]),
            "  Signed fleet charge {} a year; with the signed riders in force ({}) the company pays {} a year today.".format(
                _money(a["original"]), riders, _money(a["current"]))]


def _price(row: dict, ev) -> List[str]:
    p = row["price"]
    if p is None:
        return ["Price: no valid supplier offer is visible, so no increase can be stated."]
    return ["Price: latest valid offer {} (sent in email {}). Fleet plus mandatory Dispatch is {} a year,".format(
                p["quote"], p["letter"], _money(p["annual"])),
            "  which is {} more than today, a {} increase. Year one costs {} including the one-off mobilisation.".format(
                _money(p["increase"]), _percent(p["bps"]), _money(p["year_one"]))]


def _approval(row: dict, ev) -> List[str]:
    a = row["approval"]
    limit = "over" if a["over_limit"] else "within"
    votes = "VP sign-off {} and Finance sign-off {}".format(_vote(ev.vp_vote), _vote(ev.finance_vote))
    verdict = "The price is approved for review." if a["cleared"] else "The price is NOT cleared: both votes are required."
    pause = " A VP pause is in force (chat {}).".format(a["instruction"]) if a["paused"] else ""
    return ["Approval: the price is {} the limits of policy {}; {}. {}{}".format(
        limit, a["policy"], votes, verdict, pause)]


def _vote(vote) -> str:
    return "missing" if vote is None else "{} ({})".format(vote.id, vote.decision)


def _followup(row: dict, ev) -> List[str]:
    f, n = row["followup"], row["next"]
    who = "Owner now: {} ({})".format(ev.owner.name if ev.owner else "unknown", f["owner"]) + (" (handoff {})".format(f["handoff"]) if f["handoff"] else "")
    if f["receipt"]:
        status = "A valid reservation request reached the desk: mail {} ({}).".format(f["receipt"], f["state"])
    else:
        status = "No valid reservation request has reached the desk (state: {}, promised by {}).".format(
            f["state"], f["due"])
    reminder = "reminder {}".format(n["reminder"]) + (" for {}".format(n["ring"]) if n["ring"] else "")
    return ["Follow-up: {}. {}".format(who, status),
            "Next step: {} ({}). Nothing is sent automatically.".format(n["action"], reminder)]


def _tempting(ev) -> Optional[Rejection]:
    """The rejected quote that outranks the chosen one by revision is the most tempting."""
    chosen = ev.quote.revision if ev.quote else -1
    stronger = [r for r in ev.quote_rejects if (r.record.revision or 0) > chosen]
    return max(stronger, key=lambda r: ("only came in email" in r.reason, r.record.revision, r.record.id),
               default=None)


def _rejection(ev) -> List[str]:
    out = []
    claim = _CLAIM.search(ev.letter.body) if ev.letter else None
    if claim and ev.price:
        out.append("Tempting claim: supplier email {} says the increase is {}. That counts the fleet alone; with "
                   "the mandatory Dispatch line the real increase is {}.".format(
                       ev.letter.id, claim.group(1), _percent(ev.price.bps)))
    mistake = _tempting(ev)
    if mistake:
        out.append("Rejected: offer {} (revision {}) because {}.".format(
            mistake.record.id, mistake.record.revision, mistake.reason))
    elif ev.quote_rejects:
        r = ev.quote_rejects[0]
        out.append("Rejected: offer {} because {}.".format(r.record.id, r.reason))
    return out or ["Rejected: nothing tempting was found."]
