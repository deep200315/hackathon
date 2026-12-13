"""Naive reference: re-scan every raw record list for every question, no indexes.

It applies the same rules as the engine (mira.engine.answer) and only differs in how it
gathers candidates, so it exists to prove the indexes change speed, not answers.
"""
from collections import defaultdict
from typing import DefaultDict, List, Tuple

from mira.store import Alias, Dispatch, Mail, Note, Store, resolve_unique


class ScanSource:
    """Implements the engine's Source interface with full scans over a Store's records."""

    def __init__(self, store: Store) -> None:
        self._store = store

    def aliases_with_email(self, org: str, email: str) -> List[Alias]:
        email = email.lower()
        return [a for a in self._store.records("aliases") if a.org == org and a.email == email]

    def is_active(self, org: str, staff: str) -> bool:
        return any(s.active for s in self._store.records("staff") if s.org == org and s.staff == staff)

    def mails_resolved_to(self, org: str, staff: str) -> List[Tuple[Mail, Alias]]:
        own_addresses = {a.email for a in self._store.records("aliases") if a.org == org and a.staff == staff}
        mails = [m for m in self._store.records("mail") if m.org == org and m.to in own_addresses]
        addressed = {m.to for m in mails}
        by_address: DefaultDict[str, List[Alias]] = defaultdict(list)
        for a in self._store.records("aliases"):
            if a.org == org and a.email in addressed:
                by_address[a.email].append(a)
        owners = [(m, resolve_unique(by_address[m.to], m.sent)) for m in mails]
        return [(m, owner) for m, owner in owners if owner is not None and owner.staff == staff]

    def dispatch_for(self, org: str, trip: str, day: str) -> List[Dispatch]:
        return [d for d in self._store.records("dispatch") if d.org == org and d.trip == trip and d.day == day]

    def notes_of(self, org: str, staff: str) -> List[Note]:
        return [n for n in self._store.records("notes") if n.org == org and n.owner == staff]
