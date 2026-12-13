"""Mira's rules: identity, passage, decision and note, plus the evidence behind each answer.

The pick_* functions hold every rule and take already-gathered candidates, so the indexed
Store and the index-free baseline share them and can only differ in how they gather.
"""
from dataclasses import dataclass, field
from datetime import datetime
from typing import Callable, Dict, Iterable, List, Optional, Protocol, Tuple, Union

from mira.store import Alias, Dispatch, Mail, Note, Ticket, resolve_unique
from mira.timeutil import ist_day, parse_time

OFFICIAL_SENDER = "tickets@tamarind.example"
ACCEPTED_STATUS = {"sheet": "approved", "marshal": "confirmed"}


class Source(Protocol):
    """What the engine needs to read: implemented by Store (indexed) and ScanSource (baseline)."""

    def aliases_with_email(self, org: str, email: str) -> List[Alias]: ...
    def is_active(self, org: str, staff: str) -> bool: ...
    def mails_resolved_to(self, org: str, staff: str) -> List[Tuple[Mail, Alias]]: ...
    def dispatch_for(self, org: str, trip: str, day: str) -> List[Dispatch]: ...
    def notes_of(self, org: str, staff: str) -> List[Note]: ...


@dataclass(frozen=True)
class Question:
    id: str
    org: str
    login: str
    at: datetime
    day: str


@dataclass(frozen=True)
class Rejection:
    """A tempting record that a rule excluded. strength is its pass number or revision."""
    kind: str
    record: Union[Mail, Dispatch]
    reason: str
    strength: int


@dataclass(frozen=True)
class Passage:
    mail: Mail
    alias: Alias
    ticket: Ticket


@dataclass(frozen=True)
class Decision:
    sheet: Dispatch
    marshal: Optional[Dispatch]
    gate: Optional[int]


@dataclass
class Answer:
    """The four result groups as evidence objects; to_row() gives the graded JSON shape."""
    question: Question
    identity: Optional[Alias] = None
    passage: Optional[Passage] = None
    decision: Optional[Decision] = None
    note: Optional[Note] = None
    rejected: List[Rejection] = field(default_factory=list)

    def to_row(self) -> Dict[str, object]:
        """The output row (without q): exactly the four groups, explicit nulls."""
        return {
            "identity": None if self.identity is None else
            {"staff": self.identity.staff, "alias": self.identity.id},
            "passage": None if self.passage is None else
            {"mail": self.passage.mail.id, "alias": self.passage.alias.id, "trip": self.passage.ticket.trip},
            "decision": None if self.decision is None else
            {"route": self.decision.sheet.route, "gate": self.decision.gate,
             "sheet": self.decision.sheet.id,
             "marshal": None if self.decision.marshal is None else self.decision.marshal.id},
            "note": None if self.note is None else {"source": self.note.id, "text": self.note.text},
        }


def parse_question(raw: dict) -> Question:
    """Read a question; the login is lower-cased and the day is the India date of its time."""
    at = parse_time(raw["at"])
    return Question(raw["id"], raw["org"], raw["login"].lower(), at, ist_day(at))


# ---- rules -------------------------------------------------------------------------------

def pick_identity(rows: Iterable[Alias], is_active: Callable[[str], bool], at: datetime) -> Optional[Alias]:
    """The one alias row covering the instant, if its staff member is active."""
    row = resolve_unique(list(rows), at)
    return row if row is not None and is_active(row.staff) else None


def pass_problem(mail: Mail, day: str, at: datetime) -> Optional[str]:
    """Why this mail is not a valid pass for the day at the question time (None means valid)."""
    if mail.sender != OFFICIAL_SENDER:
        return "not sent by the official ticket address"
    if mail.ticket is None:
        return "first line is not a pass"
    if mail.ticket.day != day:
        return "pass is dated " + mail.ticket.day
    if mail.sent > at or mail.received > at:
        return "not yet sent and received at question time"
    return None


def pick_passage(candidates: Iterable[Tuple[Mail, Alias]], day: str,
                 at: datetime) -> Tuple[Optional[Passage], List[Rejection]]:
    """Highest pass number wins, then latest sent (then id, only to keep the choice deterministic).

    Candidates are mails whose recipient resolved uniquely to the rider at sent time.
    Rejections list the pass-shaped mails that a rule excluded.
    """
    best: Optional[Tuple[Mail, Alias]] = None
    rejected: List[Rejection] = []
    for mail, alias in candidates:
        if not _mail_visible(mail, at):
            continue  # unseen at question time: never chosen, never shown as evidence
        problem = pass_problem(mail, day, at)
        if problem is not None:
            if mail.ticket is not None:
                rejected.append(Rejection("mail", mail, problem, mail.ticket.number))
        elif best is None or _pass_key(mail) > _pass_key(best[0]):
            best = (mail, alias)
    passage = None if best is None else Passage(best[0], best[1], best[0].ticket)
    return passage, rejected


def _mail_visible(mail: Mail, at: datetime) -> bool:
    return mail.sent <= at and mail.received <= at


def _pass_key(mail: Mail) -> Tuple[int, datetime, str]:
    return (mail.ticket.number, mail.sent, mail.id)


def dispatch_problem(row: Dispatch, at: datetime) -> Optional[str]:
    """Why a dispatch row of the right trip and day is not usable at the question time."""
    if row.status != ACCEPTED_STATUS.get(row.kind):
        return row.kind + " is not " + ACCEPTED_STATUS.get(row.kind, "recognised")
    if row.at > at:
        return "posted after the question time"
    if row.access_ends is not None and at >= row.access_ends:
        return "access had ended"
    return None


def _dispatch_key(row: Dispatch) -> Tuple[int, datetime, str]:
    return (row.revision, row.at, row.id)


def _rank_dispatch(rows: Iterable[Dispatch], at: datetime) -> Tuple[Dict[str, Dispatch], List[Rejection]]:
    """The best usable row of each kind (sheet, marshal) at the instant, and the rows a rule excluded."""
    best: Dict[str, Dispatch] = {}
    rejected: List[Rejection] = []
    for row in rows:
        if row.at > at:
            continue  # posted after the question time: never chosen, never shown as evidence
        problem = dispatch_problem(row, at)
        if problem is not None:
            rejected.append(Rejection("dispatch", row, problem, row.revision))
        elif row.kind not in best or _dispatch_key(row) > _dispatch_key(best[row.kind]):
            best[row.kind] = row
    return best, rejected


def best_dispatch_by_kind(rows: Iterable[Dispatch], at: datetime) -> Dict[str, Dispatch]:
    """The row that currently wins for each kind, sheet and marshal ranked independently."""
    return _rank_dispatch(rows, at)[0]


def pick_decision(rows: Iterable[Dispatch], at: datetime) -> Tuple[Optional[Decision], List[Rejection]]:
    """Best sheet and best marshal are chosen independently; the gate needs both to agree."""
    best, rejected = _rank_dispatch(rows, at)
    sheet, marshal = best.get("sheet"), best.get("marshal")
    if sheet is None:
        return None, rejected
    agreed = marshal is not None and marshal.gate == sheet.gate
    return Decision(sheet, marshal, sheet.gate if agreed else None), rejected


def pick_note(notes: Iterable[Note], at: datetime) -> Optional[Note]:
    """The latest note that has started and has not been forgotten by the question time."""
    visible = [n for n in notes if n.start <= at and (n.forgot is None or at < n.forgot)]
    return max(visible, key=lambda n: (n.start, n.id), default=None)


# ---- assembly ----------------------------------------------------------------------------

def answer(source: Source, question: Question) -> Answer:
    """Answer one question from a source of records."""
    org, at = question.org, question.at
    result = Answer(question)
    result.identity = pick_identity(source.aliases_with_email(org, question.login),
                                    lambda staff: source.is_active(org, staff), at)
    if result.identity is None:
        return result
    staff = result.identity.staff
    result.passage, result.rejected = pick_passage(source.mails_resolved_to(org, staff), question.day, at)
    trip = None if result.passage is None else result.passage.ticket.trip
    if trip is None:
        return result
    result.decision, rejected = pick_decision(source.dispatch_for(org, trip, question.day), at)
    result.rejected += rejected
    result.note = pick_note(source.notes_of(org, staff), at)
    return result
