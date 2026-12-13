"""Chief's view of the records: the engine's Store plus display fields the engine does not keep.

The engine keeps only the fields its rules need. Chief also needs people's names, mail subjects, task titles and
policy notes to explain itself, so every raw row is kept beside the Store, keyed by (table, org, id).
"""
from pathlib import Path
from typing import Any, Dict, List, NamedTuple, Optional, Tuple

from renew.store import TABLES, Store, read_jsonl


class Person(NamedTuple):
    id: str
    name: str
    role: str
    email: str


class Workspace:
    """All records of one company size: the Store the engine reads, raw rows, questions."""

    def __init__(self, store: Optional[Store] = None) -> None:
        self.store = store if store is not None else Store()
        self._raw: Dict[str, Dict[Tuple[str, str], Dict[str, Any]]] = {name: {} for name in TABLES}
        self._email: Dict[Tuple[str, str], str] = {}
        self.questions: List[Dict[str, Any]] = []
        self._staff_ids: Dict[str, set] = {}

    def add(self, table: str, raw: Dict[str, Any]) -> bool:
        """Add one record (questions are kept apart). False for an identical duplicate."""
        if table == "questions":
            self.questions.append(dict(raw))
            return True
        changed = self.store.add(table, raw)
        if changed:
            self._raw[table][(raw["org"], raw["id"])] = dict(raw)
            if table == "staff":
                self._staff_ids.pop(raw["org"], None)
                self._email[(raw["org"], raw["email"].lower())] = raw["id"]
        return changed

    def raw(self, table: str, org: str, id: str) -> Optional[Dict[str, Any]]:
        return self._raw.get(table, {}).get((org, id))

    def rows(self, table: str, org: str) -> List[Dict[str, Any]]:
        """Raw rows of one table in one org (small tables only: tasks, staff)."""
        return [row for (row_org, _), row in self._raw.get(table, {}).items() if row_org == org]

    def staff_ids(self, org: str) -> set:
        """Ids of every staff member of an org (cached until the next staff record arrives)."""
        cached = self._staff_ids.get(org)
        if cached is None:
            cached = self._staff_ids[org] = {row["id"] for row in self.rows("staff", org)}
        return cached

    def internal_domains(self, org: str) -> set:
        """Mail domains of the org's own staff (e.g. tamarind.example)."""
        return {email.split("@", 1)[1] for email in (row["email"].lower() for row in self.rows("staff", org))
                if "@" in email}

    def field(self, table: str, org: str, id: str, name: str) -> Any:
        row = self.raw(table, org, id)
        return None if row is None else row.get(name)

    def person(self, org: str, staff_id: str) -> Optional[Person]:
        row = self.raw("staff", org, staff_id)
        if row is None:
            return None
        return Person(row["id"], row.get("name") or row["id"], row.get("role", ""), row["email"].lower())

    def person_by_email(self, org: str, email: str) -> Optional[Person]:
        staff_id = self._email.get((org, (email or "").lower()))
        return None if staff_id is None else self.person(org, staff_id)

    def name(self, org: str, staff_id: Optional[str]) -> str:
        person = None if staff_id is None else self.person(org, staff_id)
        return person.name if person else (staff_id or "nobody")

    def label(self, org: str, staff_id: Optional[str]) -> str:
        """'Arjun Mehta (buyer, x3a55a8c76652)'."""
        person = None if staff_id is None else self.person(org, staff_id)
        if person is None:
            return staff_id or "nobody"
        return "{} ({}, {})".format(person.name, person.role, person.id)

    def sender_label(self, org: str, email: str) -> str:
        """A mail address as a person when it is staff in this org, else the address itself."""
        person = self.person_by_email(org, email)
        return "{} ({}, {})".format(person.name, person.role, person.id) if person else email


def load_workspace(folder: Path) -> Workspace:
    """Load every table (and the questions) of a data folder; checks.jsonl is never read."""
    folder = Path(folder)
    ws = Workspace()
    for table in TABLES:
        for raw in read_jsonl(folder / (table + ".jsonl")):
            ws.add(table, raw)
    questions = folder / "questions.jsonl"
    if questions.exists():
        for raw in read_jsonl(questions):
            ws.add("questions", raw)
    return ws
