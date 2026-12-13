"""Record store: parse once, de-duplicate by id, keep lookup indexes current."""
import json
import re
from collections import defaultdict
from dataclasses import dataclass
from datetime import datetime
from pathlib import Path
from typing import Any, Callable, DefaultDict, Dict, Iterator, List, NamedTuple, Optional, Tuple

from mira.timeutil import parse_time

TABLES = ("staff", "aliases", "mail", "dispatch", "notes")  # load order: aliases before mail
_TICKET_LINE = re.compile(r"Pass (\d+) \| (?:Board (\S+)|Cancel) \| (\d{4}-\d{2}-\d{2})")


class Ticket(NamedTuple):
    """The first line of a ticket mail: pass number, trip token (None for Cancel), day."""
    number: int
    trip: Optional[str]
    day: str


@dataclass(frozen=True)
class Alias:
    id: str
    org: str
    staff: str
    email: str
    start: datetime
    end: Optional[datetime]

    def covers(self, moment: datetime) -> bool:
        """Start is inclusive, end is exclusive, no end means open."""
        return self.start <= moment and (self.end is None or moment < self.end)


@dataclass(frozen=True)
class Staff:
    id: str
    org: str
    staff: str
    active: bool


@dataclass(frozen=True)
class Mail:
    id: str
    org: str
    sender: str
    to: str
    sent: datetime
    received: datetime
    first_line: str
    ticket: Optional[Ticket]


@dataclass(frozen=True)
class Dispatch:
    id: str
    org: str
    trip: str
    route: str
    day: str
    at: datetime
    revision: int
    kind: str
    status: str
    gate: Optional[int]
    access_ends: Optional[datetime]
    departure: Optional[str] = None


@dataclass(frozen=True)
class Note:
    id: str
    org: str
    owner: str
    text: str
    start: datetime
    forgot: Optional[datetime]


def parse_ticket_line(line: str) -> Optional[Ticket]:
    """Parse 'Pass N | Board TRIP | DAY' or 'Pass N | Cancel | DAY'; anything else is not a pass."""
    found = _TICKET_LINE.fullmatch(line)
    if found is None:
        return None
    return Ticket(int(found.group(1)), found.group(2), found.group(3))


def resolve_unique(rows: List[Alias], moment: datetime) -> Optional[Alias]:
    """The single alias row covering the instant, or None when zero or several do."""
    covering = [row for row in rows if row.covers(moment)]
    return covering[0] if len(covering) == 1 else None


def _optional_time(text: Optional[str]) -> Optional[datetime]:
    return None if text is None else parse_time(text)


def _parse_alias(raw: dict) -> Alias:
    return Alias(raw["id"], raw["org"], raw["staff"], raw["email"].lower(),
                 parse_time(raw["start"]), _optional_time(raw["end"]))


def _parse_staff(raw: dict) -> Staff:
    return Staff(raw["id"], raw["org"], raw["staff"], bool(raw["active"]))


def _parse_mail(raw: dict) -> Mail:
    lines = raw["body"].splitlines()
    first_line = lines[0] if lines else ""
    return Mail(raw["id"], raw["org"], raw["sender"].lower(), raw["to"].lower(),
                parse_time(raw["sent"]), parse_time(raw["received"]),
                first_line, parse_ticket_line(first_line))


def _parse_dispatch(raw: dict) -> Dispatch:
    return Dispatch(raw["id"], raw["org"], raw["trip"], raw["route"], raw["day"],
                    parse_time(raw["at"]), int(raw["revision"]), raw["kind"], raw["status"],
                    raw["gate"], _optional_time(raw["access_ends"]), raw.get("departure"))


def _parse_note(raw: dict) -> Note:
    return Note(raw["id"], raw["org"], raw["owner"], raw["text"],
                parse_time(raw["start"]), _optional_time(raw["forgot"]))


_PARSERS: Dict[str, Callable[[dict], Any]] = {
    "staff": _parse_staff, "aliases": _parse_alias, "mail": _parse_mail,
    "dispatch": _parse_dispatch, "notes": _parse_note,
}


class Store:
    """All records of one company size, with indexes that follow every add()."""

    def __init__(self) -> None:
        self._records: Dict[str, Dict[str, Any]] = {name: {} for name in TABLES}
        self._aliases_by_email: DefaultDict[Tuple[str, str], List[Alias]] = defaultdict(list)
        self._active: Dict[Tuple[str, str], bool] = {}
        self._mails_by_recipient: DefaultDict[Tuple[str, str], Dict[str, Mail]] = defaultdict(dict)
        self._mail_owner: Dict[str, Optional[Alias]] = {}
        self._mails_by_staff: DefaultDict[Tuple[str, str], Dict[str, Mail]] = defaultdict(dict)
        self._dispatch_by_trip: DefaultDict[Tuple[str, str, str], Dict[str, Dispatch]] = defaultdict(dict)
        self._notes_by_owner: DefaultDict[Tuple[str, str], Dict[str, Note]] = defaultdict(dict)
        self.duplicates = 0
        self.updates = 0

    # ---- writing -------------------------------------------------------------------------

    def add(self, table: str, raw: dict) -> bool:
        """Insert or replace one record by id. Returns False when it is an identical duplicate."""
        record = _PARSERS[table](raw)
        old = self._records[table].get(record.id)
        if old == record:
            self.duplicates += 1
            return False
        if old is not None:
            self._unindex(table, old)
            self.updates += 1
        self._records[table][record.id] = record
        self._index(table, record)
        return True

    def _index(self, table: str, record: Any) -> None:
        getattr(self, "_index_" + table)(record)

    def _unindex(self, table: str, record: Any) -> None:
        getattr(self, "_unindex_" + table)(record)

    def _index_staff(self, record: Staff) -> None:
        self._active[(record.org, record.staff)] = record.active

    def _unindex_staff(self, record: Staff) -> None:
        self._active.pop((record.org, record.staff), None)

    def _index_aliases(self, record: Alias) -> None:
        rows = self._aliases_by_email[(record.org, record.email)]
        rows.append(record)
        rows.sort(key=lambda row: row.start)
        self._reresolve(record.org, record.email)

    def _unindex_aliases(self, record: Alias) -> None:
        rows = self._aliases_by_email[(record.org, record.email)]
        rows.remove(record)
        self._reresolve(record.org, record.email)

    def _index_mail(self, record: Mail) -> None:
        self._mails_by_recipient[(record.org, record.to)][record.id] = record
        self._file_mail(record)

    def _unindex_mail(self, record: Mail) -> None:
        self._unfile_mail(record)
        del self._mails_by_recipient[(record.org, record.to)][record.id]

    def _index_dispatch(self, record: Dispatch) -> None:
        self._dispatch_by_trip[(record.org, record.trip, record.day)][record.id] = record

    def _unindex_dispatch(self, record: Dispatch) -> None:
        del self._dispatch_by_trip[(record.org, record.trip, record.day)][record.id]

    def _index_notes(self, record: Note) -> None:
        self._notes_by_owner[(record.org, record.owner)][record.id] = record

    def _unindex_notes(self, record: Note) -> None:
        del self._notes_by_owner[(record.org, record.owner)][record.id]

    def _file_mail(self, mail: Mail) -> None:
        """Resolve the recipient at sent time once and file the mail under that staff."""
        owner = resolve_unique(self._aliases_by_email.get((mail.org, mail.to), []), mail.sent)
        self._mail_owner[mail.id] = owner
        if owner is not None:
            self._mails_by_staff[(mail.org, owner.staff)][mail.id] = mail

    def _unfile_mail(self, mail: Mail) -> None:
        owner = self._mail_owner.pop(mail.id, None)
        if owner is not None:
            del self._mails_by_staff[(mail.org, owner.staff)][mail.id]

    def _reresolve(self, org: str, email: str) -> None:
        """An alias row for this address changed: redo the resolution of mail sent to it."""
        for mail in list(self._mails_by_recipient.get((org, email), {}).values()):
            self._unfile_mail(mail)
            self._file_mail(mail)

    # ---- reading -------------------------------------------------------------------------

    def aliases_with_email(self, org: str, email: str) -> List[Alias]:
        """Alias rows of the organisation for an address (any case), ordered by start."""
        return self._aliases_by_email.get((org, email.lower()), [])

    def is_active(self, org: str, staff: str) -> bool:
        return self._active.get((org, staff), False)

    def mails_resolved_to(self, org: str, staff: str) -> List[Tuple[Mail, Alias]]:
        """Every mail whose recipient address belonged uniquely to this staff when it was sent."""
        return [(mail, self._mail_owner[mail.id])
                for mail in self._mails_by_staff.get((org, staff), {}).values()]

    def dispatch_for(self, org: str, trip: str, day: str) -> List[Dispatch]:
        return list(self._dispatch_by_trip.get((org, trip, day), {}).values())

    def notes_of(self, org: str, staff: str) -> List[Note]:
        return list(self._notes_by_owner.get((org, staff), {}).values())

    def records(self, table: str) -> Iterator[Any]:
        """All parsed records of one table (used by the index-free baseline)."""
        return iter(self._records[table].values())


def read_jsonl(path: Path) -> Iterator[dict]:
    """Yield one object per non-blank line of a JSON Lines file."""
    with path.open(encoding="utf-8") as lines:
        for line in lines:
            if line.strip():
                yield json.loads(line)


def load_store(folder: Path) -> Store:
    """Load a data folder (staff, aliases, mail, dispatch, notes) into a Store."""
    store = Store()
    for table in TABLES:
        for raw in read_jsonl(folder / (table + ".jsonl")):
            store.add(table, raw)
    return store
