"""Naive reference: re-scan every record for every question, no indexes.

Applies the same rules as renew.engine.answer; only the way candidates are gathered differs,
so it proves the indexes change speed, not answers.
"""
from typing import List, Optional

from renew.store import Access, Chat, Doc, Handoff, Mail, Policy, Reminder, Signoff, Staff, Store, Task


class ScanSource:
    """Implements the engine's Source interface with full scans over a Store's records."""

    def __init__(self, store: Store) -> None:
        self._store = store

    def _scan(self, table: str, test) -> list:
        return [r for r in self._store.records(table) if test(r)]

    def task(self, org: str, id: str) -> Optional[Task]:
        return next(iter(self._scan("tasks", lambda r: r.org == org and r.id == id)), None)

    def doc(self, org: str, id: str) -> Optional[Doc]:
        return next(iter(self._scan("documents", lambda r: r.org == org and r.id == id)), None)

    def docs_in(self, org: str, room: str) -> List[Doc]:
        return self._scan("documents", lambda r: r.org == org and r.room == room)

    def mails_in(self, org: str, room: str) -> List[Mail]:
        return self._scan("mail", lambda r: r.org == org and r.room == room)

    def staff_by_id(self, org: str, id: str) -> Optional[Staff]:
        return next(iter(self._scan("staff", lambda r: r.org == org and r.id == id)), None)

    def staff_by_email(self, org: str, email: str) -> Optional[Staff]:
        return next(iter(self._scan("staff", lambda r: r.org == org and r.email == email.lower())), None)

    def leads(self, org: str) -> List[Staff]:
        return self._scan("staff", lambda r: r.org == org and r.role == "lead")

    def access_rows(self, org: str, room: str, viewer: str) -> List[Access]:
        return self._scan("access", lambda r: r.org == org and r.room == room and r.viewer == viewer)

    def policies_in(self, org: str, room: str) -> List[Policy]:
        return self._scan("policy", lambda r: r.org == org and r.room == room)

    def signoffs_in(self, org: str, room: str) -> List[Signoff]:
        return self._scan("signoffs", lambda r: r.org == org and r.room == room)

    def chats_in(self, org: str, room: str) -> List[Chat]:
        return self._scan("chat", lambda r: r.org == org and r.room == room)

    def handoffs_for(self, org: str, task: str) -> List[Handoff]:
        return self._scan("handoffs", lambda r: r.org == org and r.task == task)

    def reminders_for(self, org: str, task: str) -> List[Reminder]:
        return self._scan("reminders", lambda r: r.org == org and r.task == task)
