"""Renewal rules as pure functions over already-gathered candidates (no store access here).

Every function takes records that the caller found by org and room; time rules are applied here.
"""
import re
from dataclasses import dataclass
from datetime import datetime, timedelta
from fractions import Fraction
from typing import Callable, Iterable, List, NamedTuple, Optional, Sequence, Tuple, TypeVar

from renew.money import MoneyLine, annual_charge, once_charge, rate_bps, rate_exact
from renew.store import Access, Chat, Doc, Handoff, Mail, Policy, Reminder, Signoff, Staff, Task

R = TypeVar("R")
PAUSE_PREFIX = "Pause supplier contact"
RING_LEAD = timedelta(minutes=15)

_LOT = re.compile(r"\bSchedule (\S+?)\.(?:\s|$)")
_SENDER = re.compile(r"Only offers from (\S+?) count\.")
_DESK = re.compile(r"Write to (\S+) before (\S+) to keep")


class Rejection(NamedTuple):
    """A record a rule excluded, with the plain reason."""
    record: object
    reason: str


@dataclass(frozen=True)
class Terms:
    """What the signed agreement says in words."""
    lot: str
    sender: str
    desk: str
    cutoff: datetime


@dataclass(frozen=True)
class Price:
    annual: int
    increase: int
    bps: int
    year_one: int
    exact: Fraction


def latest(records: Iterable[R]) -> Optional[R]:
    """The record with the newest `at`; equal times prefer the larger id."""
    return max(records, key=lambda r: (r.at, r.id), default=None)  # type: ignore[attr-defined]


def seen(records: Iterable[R], moment: datetime) -> List[R]:
    """Records already recorded by the instant (inclusive)."""
    return [r for r in records if r.at <= moment]  # type: ignore[attr-defined]


def is_granted(rows: Sequence[Access], moment: datetime) -> bool:
    """The latest access row at the instant must be a grant."""
    row = latest(seen(rows, moment))
    return row is not None and row.state == "grant"


def parse_terms(text: str) -> Optional[Terms]:
    """Lot, supplier sender, booking desk and cut-off as written in the signed agreement."""
    from renew.timeutil import parse_time
    lot, sender, desk = _LOT.search(text), _SENDER.search(text), _DESK.search(text)
    if not (lot and sender and desk):
        return None
    return Terms(lot.group(1), sender.group(1).lower(), desk.group(1).lower(), parse_time(desk.group(2)))


def original_charge(lines: Sequence[MoneyLine]) -> int:
    """The signed annual Fleet charge."""
    return annual_charge(lines, "Fleet")


def pick_riders(docs: Iterable[Doc], source: str, moment: datetime) -> Tuple[List[Doc], List[Rejection]]:
    """Signed amendments of the agreement, in effect, newest recording per series."""
    by_series: dict = {}
    rejected: List[Rejection] = []
    for d in docs:
        if d.kind != "amendment" or d.at > moment:
            continue
        reason = _rider_problem(d, source, moment)
        if reason:
            rejected.append(Rejection(d, reason))
        else:
            by_series.setdefault(d.series, []).append(d)
    chosen = [latest(group) for group in by_series.values()]
    for group in by_series.values():
        rejected += [Rejection(d, "an earlier copy of rider series {} was replaced".format(d.series))
                     for d in group if d is not latest(group)]
    return sorted(chosen, key=lambda d: d.id), rejected


def _rider_problem(d: Doc, source: str, moment: datetime) -> Optional[str]:
    if d.parent != source:
        return "it belongs to a different document"
    if d.status != "signed":
        return "it is only a {}".format(d.status)
    if d.effective > moment:
        return "it only takes effect later"
    return None


def current_charge(original: int, riders: Iterable[Doc]) -> int:
    """Original Fleet plus Standby vehicles minus Service credit, all annualised; fit-out and deposits ignored."""
    return original + sum(annual_charge(r.lines, "Standby vehicles") - annual_charge(r.lines, "Service credit")
                          for r in riders)


def qualifying_mail(mails: Iterable[Mail], sender: str, moment: datetime) -> List[Mail]:
    """Received mail from the supplier's named sender (exact address, any case) already in the inbox."""
    return [m for m in mails if m.delivery == "received" and m.sender == sender and m.at <= moment]


def sort_newest(records: Iterable[R]) -> List[R]:
    return sorted(records, key=lambda r: (r.at, r.id), reverse=True)  # type: ignore[attr-defined]


def quote_problem(d: Doc, source: str, lot: str, moment: datetime, emailed: set,
                  elsewhere: Optional[dict] = None) -> Optional[str]:
    """Why a visible quotation is not valid, or None when it is."""
    if d.parent != source:
        return "it belongs to a different document"
    if d.lot != lot:
        return "its lot field says {}, not {}".format(d.lot, lot)
    if d.status != "issued":
        return "it is only a {}".format(d.status)
    if d.effective > moment:
        return "it only takes effect later"
    if d.access_ends is not None and d.access_ends <= moment:
        return "access to it ended"
    if d.id not in emailed:
        other = (elsewhere or {}).get(d.id)
        if other is not None:
            return "it only came in email {} from {}, not the supplier's named sender".format(other.id, other.sender)
        return "it never arrived by email from the supplier's named sender"
    return None


def pick_quote(quotes: Iterable[Doc], source: str, terms: Terms, mails: Iterable[Mail],
               moment: datetime) -> Tuple[Optional[Doc], Optional[Mail], List[Rejection]]:
    """Highest valid revision, the newest qualifying email carrying it, and the visible rejects."""
    letters = sort_newest(qualifying_mail(mails, terms.sender, moment))
    emailed = {f for m in letters for f in m.files}
    elsewhere = {f: m for m in sort_newest(mails) if m.delivery == "received" and m.at <= moment
                 and m.sender != terms.sender for f in m.files}
    valid: List[Doc] = []
    rejected: List[Rejection] = []
    for d in quotes:
        if d.kind != "quotation" or d.at > moment:
            continue
        reason = quote_problem(d, source, terms.lot, moment, emailed, elsewhere)
        if reason:
            rejected.append(Rejection(d, reason))
        else:
            valid.append(d)
    if not valid:
        return None, None, rejected
    best = max(d.revision for d in valid)
    ids = {d.id: d for d in valid if d.revision == best}
    letter = next(m for m in letters if any(f in ids for f in m.files))
    chosen = ids[next(f for f in letter.files if f in ids)]
    rejected += [Rejection(d, "revision {} is lower than the chosen {}".format(d.revision, best))
                 for d in valid if d.revision < best]
    return chosen, letter, rejected


def price_of(quote: Doc, current: int) -> Price:
    """Annual (Fleet + Dispatch), increase over current, rate and year-one cost of a quote."""
    annual = annual_charge(quote.lines, "Fleet") + annual_charge(quote.lines, "Dispatch")
    year_one = annual + once_charge(quote.lines, "Mobilisation")
    increase = annual - current
    return Price(annual, increase, rate_bps(increase, current), year_one, rate_exact(increase, current))


def is_over_limit(price: Optional[Price], policy: Optional[Policy]) -> bool:
    """Exact rate above max_bps, or year-one cost above the ceiling. No price or policy means not over."""
    if price is None or policy is None:
        return False
    return price.exact > policy.max_bps or price.year_one > policy.year_one_limit


def latest_vote(signoffs: Iterable[Signoff], quote: str, officer: str, moment: datetime) -> Optional[Signoff]:
    """The officer's newest visible sign-off on exactly this quote."""
    return latest(s for s in signoffs if s.quote == quote and s.by == officer and s.at <= moment)


def is_cleared(finance: Optional[Signoff], vp: Optional[Signoff], over_limit: bool) -> bool:
    """Finance must say cleared; the VP must say exception when over a limit, else approved or exception."""
    if finance is None or vp is None or finance.decision != "cleared":
        return False
    return vp.decision == "exception" if over_limit else vp.decision in ("approved", "exception")


def vp_instruction(chats: Iterable[Chat], vp: str, task: str, moment: datetime) -> Optional[Chat]:
    """The VP's newest visible chat linked to this task."""
    return latest(c for c in chats if c.writer == vp and c.link == task and c.at <= moment)


def is_pause(instruction: Optional[Chat]) -> bool:
    return instruction is not None and instruction.text.startswith(PAUSE_PREFIX)


def owner_at(task: Task, handoffs: Iterable[Handoff], moment: datetime) -> Tuple[str, Optional[Handoff]]:
    """Owner and handoff in force at an instant: the latest accepted handoff on or before it."""
    handoff = latest(h for h in handoffs if h.status == "accepted" and h.at <= moment)
    return (handoff.to if handoff else task.owner), handoff


def receipt_problem(m: Mail, terms: Terms, task: Task, moment: datetime) -> Optional[str]:
    """Why a mail is not a reservation receipt for the desk and lot (sender is checked separately)."""
    if m.delivery != "delivered":
        return "it was {}, not delivered".format(m.delivery)
    if m.to != terms.desk:
        return "it went to {}, not the booking desk".format(m.to)
    if not m.body.startswith("HOLD {} / ".format(terms.lot)):
        return "it does not start with 'HOLD {} / '".format(terms.lot)
    if not (task.at <= m.at < terms.cutoff and m.at <= moment):
        return "it was outside the window from task creation to the cut-off"
    return None


def pick_receipt(mails: Iterable[Mail], task: Task, handoffs: Sequence[Handoff], terms: Terms,
                 sender_staff: Callable[[Mail], Optional[Staff]], leads: Sequence[Staff],
                 moment: datetime) -> Tuple[Optional[Mail], List[Rejection]]:
    """The first reservation mail sent by the then-owner or a procurement lead, plus visible near-misses."""
    lead_ids = {s.id for s in leads}
    rejected: List[Rejection] = []
    good: List[Mail] = []
    for m in mails:
        if m.at > moment:
            continue
        reason = receipt_problem(m, terms, task, moment)
        if reason is None:
            sender = sender_staff(m)
            if sender is None or sender.id not in lead_ids | {owner_at(task, handoffs, m.at)[0]}:
                reason = "it was not sent by the owner at that time or the procurement lead"
        if reason is None:
            good.append(m)
        elif m.body.startswith("HOLD") or m.body.startswith("STATUS"):
            rejected.append(Rejection(m, reason))
    first = min(good, key=lambda m: (m.at, m.id), default=None)
    return first, rejected


def followup_state(receipt: Optional[Mail], due: datetime, cutoff: datetime, moment: datetime) -> str:
    """kept/late with a receipt; open/overdue/expired without one."""
    if receipt is not None:
        return "kept" if receipt.at <= due else "late"
    if moment >= cutoff:
        return "expired"
    return "open" if moment <= due else "overdue"


def next_action(receipt: Optional[Mail], moment: datetime, cutoff: datetime, paused: bool, cleared: bool) -> str:
    """First matching row of the decision table."""
    if receipt is not None:
        return "closed"
    if moment >= cutoff:
        return "escalate"
    if paused:
        return "pause_contact"
    return "review_price" if cleared else "request_hold"


def plan_reminder(ledger: Optional[Reminder], receipt: Optional[Mail], moment: datetime, cutoff: datetime,
                  due: datetime, owner: str) -> Tuple[str, Optional[datetime]]:
    """(create|keep|replace|cancel|none, ring time). Only an open latest row is live."""
    live = ledger if ledger is not None and ledger.status == "open" else None
    if receipt is not None or moment >= cutoff:
        return ("cancel" if live else "none"), None
    ring = due - RING_LEAD
    if live is None:
        return "create", ring
    return ("keep" if live.owner == owner and live.due == ring else "replace"), ring
