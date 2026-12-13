"""Tamper-evident log of every memory write and proposal: an append-only hash chain, like a Certificate Transparency log (adapted from engine/mira/ledger.py).

Every entry holds only a kind, a record id and a time, never note text. Each hash covers the hash
before it, so editing, removing or reordering any entry breaks verification at that point.
"""
import hashlib
import json
from typing import Any, Dict, List, NamedTuple, Sequence

GENESIS = "0" * 64


class Entry(NamedTuple):
    """One logged write: episode, notice, proposal or cancel. Ids and times only, never message text."""
    seq: int
    kind: str
    ref_id: str
    at: str
    prev_hash: str
    hash: str


def _hash(prev_hash: str, seq: int, kind: str, ref_id: str, at: str) -> str:
    body = {"seq": seq, "kind": kind, "ref_id": ref_id, "at": at}
    canonical = json.dumps(body, sort_keys=True, separators=(",", ":"))
    return hashlib.sha256((prev_hash + canonical).encode("utf-8")).hexdigest()


def verify_chain(entries: Sequence[Entry]) -> Dict[str, Any]:
    """Recompute the chain: ok, its length, its head, and the seq of the first broken entry (or None)."""
    prev = GENESIS
    for position, entry in enumerate(entries):
        expected = _hash(prev, position, entry.kind, entry.ref_id, entry.at)
        if entry.seq != position or entry.prev_hash != prev or entry.hash != expected:
            return {"ok": False, "length": len(entries), "head": prev, "broken_at": position}
        prev = entry.hash
    return {"ok": True, "length": len(entries), "head": prev, "broken_at": None}


class Ledger:
    """The append-only chain itself."""

    def __init__(self) -> None:
        self._entries: List[Entry] = []

    def __len__(self) -> int:
        return len(self._entries)

    @property
    def head(self) -> str:
        """The hash of the last entry (the genesis hash while empty)."""
        return self._entries[-1].hash if self._entries else GENESIS

    def append(self, kind: str, ref_id: str, at: str) -> Entry:
        """Log one write and return its entry."""
        seq = len(self._entries)
        entry = Entry(seq, kind, ref_id, at, self.head, _hash(self.head, seq, kind, ref_id, at))
        self._entries.append(entry)
        return entry

    def entries(self) -> Sequence[Entry]:
        """A snapshot of every entry, oldest first."""
        return tuple(self._entries)

    def verify(self) -> Dict[str, Any]:
        """Check the whole chain: {ok, length, head, broken_at}."""
        return verify_chain(self._entries)

    def copy(self) -> "Ledger":
        """An independent ledger holding the same entries (entries are immutable, so they are shared)."""
        clone = Ledger()
        clone._entries = list(self._entries)
        return clone
