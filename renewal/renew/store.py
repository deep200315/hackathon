"""Record store: parse once, de-duplicate by id, keep lookup indexes current after every add()."""
import json
from collections import defaultdict
from dataclasses import dataclass
from datetime import datetime
from pathlib import Path
from typing import Any, Callable, DefaultDict, Dict, Iterator, List, Optional, Tuple

from renew.money import MoneyLine, parse_lines
from renew.timeutil import parse_time

TABLES = ("staff", "tasks", "documents", "mail", "access", "policy", "signoffs", "chat", "handoffs", "reminders")


@dataclass(frozen=True)
class Staff:
    id: str
    org: str
    name: str
    email: str
    role: str


@dataclass(frozen=True)
class Task:
    id: str
    org: str
    room: str
    at: datetime
    source: str
    owner: str
    due: datetime


@dataclass(frozen=True)
class Doc:
    id: str
    org: str
    room: str
    at: datetime
    kind: str
    status: str
    parent: Optional[str]
    effective: datetime
    text: str
    lines: Tuple[MoneyLine, ...]
    series: Optional[str]
    revision: Optional[int]
    lot: Optional[str]
    access_ends: Optional[datetime]


@dataclass(frozen=True)
class Mail:
    id: str
    org: str
    room: str
    at: datetime
    sender: str
    to: str
    body: str
    delivery: str
    files: Tuple[str, ...]


@dataclass(frozen=True)
class Access:
    id: str
    org: str
    room: str
    at: datetime
    viewer: str
    state: str


@dataclass(frozen=True)
class Policy:
    id: str
    org: str
    room: str
    at: datetime
    vp: str
    finance: str
    max_bps: int
    year_one_limit: int


@dataclass(frozen=True)
class Signoff:
    id: str
    org: str
    room: str
    at: datetime
    quote: str
    by: str
    decision: str


@dataclass(frozen=True)
class Chat:
    id: str
    org: str
    room: str
    at: datetime
    writer: str
    text: str
    link: str


@dataclass(frozen=True)
class Handoff:
    id: str
    org: str
    room: str
    at: datetime
    task: str
    to: str
    status: str


@dataclass(frozen=True)
class Reminder:
    id: str
    org: str
    room: str
    at: datetime
    task: str
    owner: str
    due: datetime
    status: str


def _time(text: Optional[str]) -> Optional[datetime]:
    return None if text is None else parse_time(text)


def _parse_doc(r: dict) -> Doc:
    return Doc(r["id"], r["org"], r["room"], parse_time(r["at"]), r["kind"], r["status"], r.get("parent"),
               parse_time(r["effective"]), r["text"], tuple(parse_lines(r["text"])), r.get("series"),
               r.get("revision"), r.get("lot"), _time(r.get("access_ends")))


_PARSERS: Dict[str, Callable[[dict], Any]] = {
    "staff": lambda r: Staff(r["id"], r["org"], r.get("name", ""), r["email"].lower(), r["role"]),
    "tasks": lambda r: Task(r["id"], r["org"], r["room"], parse_time(r["at"]), r["source"], r["owner"],
                            parse_time(r["due"])),
    "documents": _parse_doc,
    "mail": lambda r: Mail(r["id"], r["org"], r["room"], parse_time(r["at"]), r["sender"].lower(),
                           r["to"].lower(), r["body"], r["delivery"], tuple(r.get("files") or ())),
    "access": lambda r: Access(r["id"], r["org"], r["room"], parse_time(r["at"]), r["viewer"], r["state"]),
    "policy": lambda r: Policy(r["id"], r["org"], r["room"], parse_time(r["at"]), r["vp"], r["finance"],
                               int(r["max_bps"]), int(r["year_one_limit"])),
    "signoffs": lambda r: Signoff(r["id"], r["org"], r["room"], parse_time(r["at"]), r["quote"], r["by"],
                                  r["decision"]),
    "chat": lambda r: Chat(r["id"], r["org"], r["room"], parse_time(r["at"]), r["writer"], r["text"], r["link"]),
    "handoffs": lambda r: Handoff(r["id"], r["org"], r["room"], parse_time(r["at"]), r["task"], r["to"],
                                  r["status"]),
    "reminders": lambda r: Reminder(r["id"], r["org"], r["room"], parse_time(r["at"]), r["task"], r["owner"],
                                    parse_time(r["due"]), r["status"]),
}

# index name -> (table, bucket key). Every add() files the record into each index of its table.
_INDEXES: Dict[str, Tuple[str, Callable[[Any], tuple]]] = {
    "staff_by_id": ("staff", lambda r: (r.org, r.id)),
    "staff_by_email": ("staff", lambda r: (r.org, r.email)),
    "staff_by_role": ("staff", lambda r: (r.org, r.role)),
    "task_by_id": ("tasks", lambda r: (r.org, r.id)),
    "doc_by_id": ("documents", lambda r: (r.org, r.id)),
    "docs_by_room": ("documents", lambda r: (r.org, r.room)),
    "mail_by_room": ("mail", lambda r: (r.org, r.room)),
    "access_by_viewer": ("access", lambda r: (r.org, r.room, r.viewer)),
    "policy_by_room": ("policy", lambda r: (r.org, r.room)),
    "signoffs_by_room": ("signoffs", lambda r: (r.org, r.room)),
    "chat_by_room": ("chat", lambda r: (r.org, r.room)),
    "handoffs_by_task": ("handoffs", lambda r: (r.org, r.task)),
    "reminders_by_task": ("reminders", lambda r: (r.org, r.task)),
}


class Store:
    """All records of one company size, with indexes that follow every add()."""

    def __init__(self) -> None:
        self._records: Dict[str, Dict[str, Any]] = {name: {} for name in TABLES}
        self._index: Dict[str, DefaultDict[tuple, Dict[Tuple[str, str], Any]]] = {
            name: defaultdict(dict) for name in _INDEXES}
        self.duplicates = 0
        self.updates = 0

    def add(self, table: str, raw: dict) -> bool:
        """Insert or replace one record by (org, id). Returns False for an identical duplicate."""
        record = _PARSERS[table](raw)
        handle = (record.org, record.id)
        old = self._records[table].get(handle)
        if old == record:
            self.duplicates += 1
            return False
        if old is not None:
            self._file(table, old, remove=True)
            self.updates += 1
        self._records[table][handle] = record
        self._file(table, record, remove=False)
        return True

    def _file(self, table: str, record: Any, remove: bool) -> None:
        for name, (owner, key) in _INDEXES.items():
            if owner != table:
                continue
            bucket = self._index[name][key(record)]
            if remove:
                bucket.pop((record.org, record.id), None)
            else:
                bucket[(record.org, record.id)] = record

    def _one(self, name: str, key: tuple) -> Optional[Any]:
        found = self._index[name].get(key)
        return next(iter(found.values())) if found else None

    def _all(self, name: str, key: tuple) -> List[Any]:
        return list(self._index[name].get(key, {}).values())

    # ---- reading (the Source interface shared with the baseline) --------------------------

    def task(self, org: str, id: str) -> Optional[Task]:
        return self._one("task_by_id", (org, id))

    def doc(self, org: str, id: str) -> Optional[Doc]:
        return self._one("doc_by_id", (org, id))

    def docs_in(self, org: str, room: str) -> List[Doc]:
        return self._all("docs_by_room", (org, room))

    def mails_in(self, org: str, room: str) -> List[Mail]:
        return self._all("mail_by_room", (org, room))

    def staff_by_id(self, org: str, id: str) -> Optional[Staff]:
        return self._one("staff_by_id", (org, id))

    def staff_by_email(self, org: str, email: str) -> Optional[Staff]:
        return self._one("staff_by_email", (org, email.lower()))

    def leads(self, org: str) -> List[Staff]:
        return self._all("staff_by_role", (org, "lead"))

    def access_rows(self, org: str, room: str, viewer: str) -> List[Access]:
        return self._all("access_by_viewer", (org, room, viewer))

    def policies_in(self, org: str, room: str) -> List[Policy]:
        return self._all("policy_by_room", (org, room))

    def signoffs_in(self, org: str, room: str) -> List[Signoff]:
        return self._all("signoffs_by_room", (org, room))

    def chats_in(self, org: str, room: str) -> List[Chat]:
        return self._all("chat_by_room", (org, room))

    def handoffs_for(self, org: str, task: str) -> List[Handoff]:
        return self._all("handoffs_by_task", (org, task))

    def reminders_for(self, org: str, task: str) -> List[Reminder]:
        return self._all("reminders_by_task", (org, task))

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
    """Load a data folder (every table except questions and checks) into a Store."""
    store = Store()
    for table in TABLES:
        for raw in read_jsonl(folder / (table + ".jsonl")):
            store.add(table, raw)
    return store
