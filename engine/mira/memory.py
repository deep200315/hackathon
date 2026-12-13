"""Chief's memory: facts that know when they became true and when Chief could know them.

Built over the engine's Store (its parsed records and resolved recipients) and the engine's own
pick_* rules, so recall at the question time agrees with the engine by construction. Every write is
free and every recall is exact: no embeddings, no model-written memories.
"""
import hashlib
import math
import re
from dataclasses import dataclass, field
from datetime import datetime
from time import perf_counter_ns
from typing import Any, Callable, Dict, List, Optional, Set, Tuple

from mira import history as chains
from mira import packing, procedures, snapshot
from mira.audit import Fingerprint, fingerprint
from mira.corrections import notice_for
from mira.engine import OFFICIAL_SENDER, Passage, pick_decision, pick_note, pick_passage
from mira.episodes import (CORRECTED, CURRENT, GATE_KINDS, STALE, Claim, Episode, Notice, episode_id,
                           question_hash)
from mira.ledger import Ledger
from mira.store import Alias, Dispatch, Mail, Note, Store
from mira.timeutil import ist_day

Subject = Tuple[str, ...]
TRUSTED = ("official", "confirmation")
_GATE_CLAIM = re.compile(r"Gate (\d+)")
_TIME_FIELD = {"Alias": "start", "Mail": "received", "Dispatch": "at", "Note": "start"}


class FutureError(ValueError):
    """Raised when a recall asks about a moment after the time it is allowed to know."""


@dataclass(frozen=True)
class Fact:
    """One thing Chief knows, with both clocks and the id of the record it came from."""
    id: str
    kind: str                      # alias | ticket | sheet | marshal | note | rumour
    subject: Subject               # (org, staff) or (org, trip, day)
    value: Dict[str, Any]          # parsed fields only, never a raw mail body
    valid_from: datetime           # world clock: when it became true
    valid_to: Optional[datetime]   # world clock end, exclusive
    known_at: datetime             # knowledge clock: when Chief could know it
    trust: str                     # official | confirmation | personal | unverified
    source: Any = field(default=None, compare=False, repr=False)  # the engine record, for the engine's rules


@dataclass(frozen=True)
class Tombstone:
    """What is left of a forgotten note: its id, when, and hashes (never the text)."""
    id: str
    sha256: str
    forgotten_at: datetime
    fingerprint: Fingerprint
    org: str
    staff: str
    ledger_seq: int          # where the forget sits in the ledger
    ledger_head: str         # the ledger head right after it: proves when, without any text


@dataclass(frozen=True)
class GateState:
    """Consensus on a trip's gate: confirmed | conflicting | unconfirmed | unknown."""
    state: str
    gate: Optional[int]
    sheet: Optional[Dispatch]
    marshal: Optional[Dispatch]


# ---- facts from records ------------------------------------------------------------------

def _alias_fact(alias: Alias) -> Fact:
    return Fact(alias.id, "alias", (alias.org, alias.staff), {"email": alias.email, "staff": alias.staff},
                alias.start, alias.end, alias.start, "official", alias)


def _mail_fact(mail: Mail, owner: Alias) -> Optional[Fact]:
    subject = (mail.org, owner.staff)
    if mail.sender != OFFICIAL_SENDER:
        claim = _GATE_CLAIM.search(mail.first_line)
        value = {"sender": mail.sender, "claimed_gate": int(claim.group(1)) if claim else None}
        return Fact(mail.id, "rumour", subject, value, mail.sent, None, mail.received, "unverified", (mail, owner))
    if mail.ticket is None:
        return None
    value = {"mail": mail.id, "alias": owner.id, "pass_no": mail.ticket.number, "trip": mail.ticket.trip,
             "day": mail.ticket.day, "cancelled": mail.ticket.trip is None}
    return Fact(mail.id, "ticket", subject, value, mail.sent, None, mail.received, "official", (mail, owner))


def _dispatch_trust(row: Dispatch) -> str:
    if row.kind == "sheet" and row.status == "approved":
        return "official"
    return "confirmation" if row.kind == "marshal" and row.status == "confirmed" else "unverified"


def _dispatch_fact(row: Dispatch) -> Fact:
    value = {"route": row.route, "gate": row.gate, "revision": row.revision,
             "departure": row.departure, "status": row.status}
    return Fact(row.id, row.kind, (row.org, row.trip, row.day), value, row.at, row.access_ends,
                row.at, _dispatch_trust(row), row)


def _note_fact(note: Note) -> Fact:
    return Fact(note.id, "note", (note.org, note.owner), {"text": note.text},
                note.start, note.forgot, note.start, "personal", note)


def _facts_of(record: Any, owner: Optional[Alias]) -> List[Fact]:
    if isinstance(record, Alias):
        return [_alias_fact(record)]
    if isinstance(record, Mail):
        fact = None if owner is None else _mail_fact(record, owner)
        return [] if fact is None else [fact]
    if isinstance(record, Dispatch):
        return [_dispatch_fact(record)]
    if isinstance(record, Note):
        return [_note_fact(record)]
    raise TypeError("memory cannot ingest " + type(record).__name__)


def _knowable(fact: Fact, as_of: datetime, known_by: datetime) -> bool:
    """True when the fact was true at as_of and Chief knew it by known_by (and it is not withdrawn)."""
    if fact.valid_from > as_of or fact.known_at > known_by:
        return False
    if fact.valid_to is not None and as_of >= fact.valid_to:
        return False
    return not _withdrawn(fact, known_by)


def _withdrawn(fact: Fact, known_by: datetime) -> bool:
    """A note forgotten by known_by is gone for every as_of, not only for later ones."""
    return fact.kind == "note" and fact.valid_to is not None and fact.valid_to <= known_by


def _percentile(sorted_ns: List[int], fraction: float) -> float:
    if not sorted_ns:
        return 0.0
    rank = max(0, math.ceil(fraction * len(sorted_ns)) - 1)
    return round(sorted_ns[rank] / 1000, 1)


# ---- memory ------------------------------------------------------------------------------

class Memory:
    """Partitioned fact store fed by an append-only event log; see recall() for the two clocks.

    It also keeps the rider's episodes (what Chief told them) and a hash-chained ledger of every write.
    """

    def __init__(self) -> None:
        self._parts: Dict[Subject, Dict[str, Dict[str, Fact]]] = {}
        self._owned: Set[Subject] = set()    # partitions this memory may mutate (others are shared with a fork)
        self._seen: Dict[Tuple[str, str], Tuple[Any, Optional[Alias]]] = {}
        self._by_id: Dict[str, Fact] = {}
        self._log: List[Tuple[str, str]] = []
        self._tombstones: Dict[str, Tombstone] = {}
        self._episodes: Dict[Subject, List[Episode]] = {}
        self.ledger = Ledger()
        self._touched: List[Subject] = []
        self._lookups = 0
        self._hits = 0
        self._latency_ns: List[int] = []

    @classmethod
    def from_store(cls, store: Store) -> "Memory":
        """Feed the store's parsed records, and the recipients it already resolved, as events."""
        memory = cls()
        for alias in store.records("aliases"):
            memory.ingest(alias)
        for person in store.records("staff"):
            for mail, owner in store.mails_resolved_to(person.org, person.staff):
                memory.ingest(mail, owner)
        for table in ("dispatch", "notes"):
            for record in store.records(table):
                memory.ingest(record)
        return memory

    def fork(self) -> "Memory":
        """An independent memory with the same facts, episodes, tombstones and ledger.

        Partitions are shared until either side writes to one (copy on write), so a fork of a large
        memory is cheap, and forgetting or answering in the fork never shows up in the original.
        """
        clone = Memory()
        clone._parts, clone._seen, clone._by_id = dict(self._parts), dict(self._seen), dict(self._by_id)
        clone._log, clone._tombstones = list(self._log), dict(self._tombstones)
        clone._episodes = {rider: list(found) for rider, found in self._episodes.items()}
        clone.ledger = self.ledger.copy()
        self._owned = set()
        return clone

    # ---- writing -------------------------------------------------------------------------

    def ingest(self, record: Any, owner: Optional[Alias] = None) -> bool:
        """Add one event. Same id and content is a no-op (False); same id, new content updates its partitions."""
        key = (type(record).__name__, record.id)
        if isinstance(record, Note) and record.id in self._tombstones:
            return False
        old = self._seen.get(key)
        if old == (record, owner):
            return False
        touched = set()
        if old is not None:
            touched.update(self._remove(key[1], old))
        touched.update(self._add(_facts_of(record, owner)))
        self._seen[key] = (record, owner)
        self._log.append((key[0], record.id))
        self.ledger.append("ingest", record.id, getattr(record, _TIME_FIELD[key[0]]).isoformat())
        self._touched = sorted(touched)
        return True

    def _partition(self, subject: Subject) -> Dict[str, Dict[str, Fact]]:
        """The subject's partition, copied first when it is still shared with a fork."""
        if subject not in self._owned:
            self._parts[subject] = {kind: dict(found) for kind, found in self._parts.get(subject, {}).items()}
            self._owned.add(subject)
        return self._parts[subject]

    def _add(self, facts: List[Fact]) -> List[Subject]:
        for fact in facts:
            self._partition(fact.subject).setdefault(fact.kind, {})[fact.id] = fact
            self._by_id[fact.id] = fact
        return [fact.subject for fact in facts]

    def _remove(self, record_id: str, old: Tuple[Any, Optional[Alias]]) -> List[Subject]:
        facts = _facts_of(*old)
        for fact in facts:
            del self._partition(fact.subject)[fact.kind][record_id]
            del self._by_id[fact.id]
        return [fact.subject for fact in facts]

    def forget_latest(self, subject: Subject, at: datetime) -> Optional[Tombstone]:
        """Replace the rider's latest visible note (else latest withdrawn one) by a tombstone.

        Episodes that rested on the note go stale without a notice, so its text is never shown again.
        """
        notes = [f for f in self._parts.get(subject, {}).get("note", {}).values() if f.valid_from <= at]
        live = [f for f in notes if not _withdrawn(f, at)]
        chosen = max(live or notes, key=lambda f: (f.valid_from, f.id), default=None)
        if chosen is None:
            return None
        text = chosen.value["text"]
        logged = self.ledger.append("forget", chosen.id, at.isoformat())
        receipt = Tombstone(chosen.id, hashlib.sha256(text.encode("utf-8")).hexdigest(), at, fingerprint(text),
                            subject[0], subject[1], logged.seq, logged.hash)
        del self._partition(subject)["note"][chosen.id]
        del self._by_id[chosen.id]
        del self._seen[("Note", chosen.id)]
        self._tombstones[chosen.id] = receipt
        self._stale_after_forget(subject, chosen.id)
        self._touched = [subject]
        return receipt

    def _stale_after_forget(self, rider: Subject, note_id: str) -> None:
        self._episodes[rider] = [e.with_status(STALE) if note_id in e.depends_on and e.status == CURRENT else e
                                 for e in self._episodes.get(rider, [])]

    def deletion_receipt(self, note_id: str) -> Optional[Tombstone]:
        """The tombstone of a forgotten note, if there is one."""
        return self._tombstones.get(note_id)

    def receipts(self, org: str, staff: str) -> List[Tombstone]:
        """The rider's own deletion receipts, oldest first."""
        mine = [t for t in self._tombstones.values() if (t.org, t.staff) == (org, staff)]
        return sorted(mine, key=lambda t: t.ledger_seq)

    # ---- episodes and corrections ----------------------------------------------------------

    def episodes(self, org: str, staff: str) -> List[Episode]:
        """The rider's own episodes, oldest first (nobody else's are reachable)."""
        return list(self._episodes.get((org, staff), []))

    def record_episode(self, org: str, staff: str, asked_at: datetime, as_of: datetime, text: str,
                       kind: str) -> Episode:
        """Remember what Chief just told the rider: the claim kind, what it rested on, a hash of the question."""
        rider = (org, staff)
        view = self.view(org, staff, asked_at)
        now, ids = view.gate_claim(as_of) if kind in GATE_KINDS else view.note_claim(as_of)
        found = self._episodes.setdefault(rider, [])
        episode = Episode(episode_id(org, staff, len(found), asked_at), org, staff, asked_at, as_of,
                          question_hash(text), now if now.kind == kind else Claim(kind), ids)
        found.append(episode)
        self.ledger.append("episode", episode.id, asked_at.isoformat())
        return episode

    def review(self, org: str, staff: str, t: datetime, families: Tuple[str, ...] = ("gate", "note")) -> List[Notice]:
        """Re-check what the rider was told about the present; stale episodes come back as notices.

        Only the latest still-current episode of each family asked about (gate, note) is compared with the
        engine's answer at t; others wait for a question they belong to. Past-time answers are history and
        never go stale, and answers given after t (the demo clock moved back) are not re-checked.
        """
        rider = (org, staff)
        view = self.view(org, staff, t)
        groups: Dict[str, List[Episode]] = {}
        for episode in self._episodes.get(rider, []):
            if (episode.status == CURRENT and episode.about_now and episode.asked_at <= t
                    and episode.claim.family in families):
                groups.setdefault(episode.claim.family, []).append(episode)
        notices = []
        for family, group in sorted(groups.items()):
            now, ids = view.gate_claim(t) if family == "gate" else view.note_claim(t)
            notice = notice_for(group[-1], now, ids, self._by_id.get)
            if notice is not None:
                self._replace(rider, group, lambda e: e.with_status(STALE, notice.fact_id, notice), "correction", t)
                notices.append(notice)
        return notices

    def mark_corrected(self, org: str, staff: str, at: datetime) -> None:
        """The rider has now been shown their notices: stale episodes with a pending notice become corrected."""
        rider = (org, staff)
        shown = [e for e in self._episodes.get(rider, []) if e.status == STALE and e.notice is not None]
        self._replace(rider, shown, lambda e: e.with_status(CORRECTED, e.superseded_by), "corrected", at)

    def _replace(self, rider: Subject, targets: List[Episode], change: Callable[[Episode], Episode], kind: str,
                 at: datetime) -> None:
        """Swap each target episode for its changed copy and log the write."""
        ids = {e.id for e in targets}
        self._episodes[rider] = [change(e) if e.id in ids else e for e in self._episodes[rider]]
        for episode in targets:
            self.ledger.append(kind, episode.id, at.isoformat())

    # ---- history, packing and reports ------------------------------------------------------

    def history(self, org: str, trip: str, day: str, known_by: datetime) -> List[Dict[str, Any]]:
        """Supersession chain of the trip's trusted sheets and marshals, as known by known_by."""
        parts = self._parts.get((org, trip, day), {})
        facts = [f for kind in ("sheet", "marshal") for f in parts.get(kind, {}).values() if f.trust in TRUSTED]
        return chains.rows_for(facts, known_by)

    def known_facts(self, subject: Subject, known_by: datetime) -> List[Fact]:
        """Every fact of a partition known and started by known_by (ended ones too), oldest first."""
        found = [f for kind in self._parts.get(subject, {}).values() for f in kind.values()
                 if f.known_at <= known_by and f.valid_from <= known_by and not _withdrawn(f, known_by)]
        return sorted(found, key=lambda f: (f.valid_from, f.id))

    def pack_context(self, rider: Subject, t: datetime, budget_tokens: int = 600) -> Dict[str, Any]:
        """What a model may see this turn, by priority, within a token budget: {packed, dropped, used, budget}."""
        return packing.pack(self, rider, t, budget_tokens)

    def snapshot(self, org: str, staff: str, known_by: datetime) -> Dict[str, Any]:
        """The rider's memory as the UI shows it: facts, episodes, history, tombstones and ledger status."""
        return snapshot.build(self, org, staff, known_by)

    def procedures(self) -> List[Dict[str, str]]:
        """How Chief decides, read-only: the router and verifier rules by name (nothing is learned)."""
        return procedures.PROCEDURES

    # ---- reading -------------------------------------------------------------------------

    def recall(self, subject: Subject, kind: str, as_of: datetime, known_by: datetime) -> List[Fact]:
        """Facts of one kind that were true at as_of and known by known_by, oldest first."""
        if as_of > known_by:
            raise FutureError("cannot recall a moment after the time Chief may know about")
        started = perf_counter_ns()
        found = [f for f in self._parts.get(subject, {}).get(kind, {}).values() if _knowable(f, as_of, known_by)]
        found.sort(key=lambda f: (f.valid_from, f.id))
        self._latency_ns.append(perf_counter_ns() - started)
        self._lookups += 1
        self._hits += bool(found)
        return found

    def ticket(self, subject: Subject, day: str, as_of: datetime, known_by: datetime) -> Optional[Passage]:
        """The rider's pass for the day, chosen by the engine's rule among the recalled tickets."""
        candidates = [f.source for f in self.recall(subject, "ticket", as_of, known_by)]
        return pick_passage(candidates, day, known_by)[0]

    def gate_state(self, org: str, trip: str, day: str, as_of: datetime, known_by: datetime) -> GateState:
        """Only a trusted sheet and a trusted marshal that agree make a gate 'confirmed'."""
        subject = (org, trip, day)
        rows = [f.source for kind in ("sheet", "marshal") for f in self.recall(subject, kind, as_of, known_by)
                if f.trust in TRUSTED]
        decision = pick_decision(rows, as_of)[0]
        if decision is None:
            return GateState("unknown", None, None, None)
        if decision.marshal is None:
            return GateState("unconfirmed", None, decision.sheet, None)
        state = "confirmed" if decision.gate is not None else "conflicting"
        return GateState(state, decision.gate, decision.sheet, decision.marshal)

    def note(self, subject: Subject, as_of: datetime, known_by: datetime) -> Optional[Note]:
        """The rider's latest note by the engine's rule among the notes not forgotten."""
        return pick_note([f.source for f in self.recall(subject, "note", as_of, known_by)], as_of)

    def withdrawn_fingerprints(self, subject: Subject, known_by: datetime) -> List[Fingerprint]:
        """Fingerprints of notes the input data had already forgotten by known_by."""
        notes = self._parts.get(subject, {}).get("note", {}).values()
        return [fingerprint(f.value["text"]) for f in notes if _withdrawn(f, known_by)]

    def view(self, org: str, staff: str, known_by: datetime) -> "RiderView":
        """A handle that can only reach this rider's partition and the trip their own ticket names."""
        return RiderView(self, org, staff, known_by)

    def stats(self) -> Dict[str, Any]:
        """Lookup counts, partitions touched by the last write, and recall latency in microseconds."""
        ordered = sorted(self._latency_ns)
        return {"lookups": self._lookups, "hits": self._hits, "events": len(self._log),
                "partitions_touched": list(self._touched),
                "recall_p50_us": _percentile(ordered, 0.50), "recall_p95_us": _percentile(ordered, 0.95)}


class RiderView:
    """Memory as one rider may see it: nothing here accepts a staff id, org or trip from a caller."""

    def __init__(self, memory: Memory, org: str, staff: str, known_by: datetime) -> None:
        self._memory = memory
        self._org = org
        self._subject: Subject = (org, staff)
        self.known_by = known_by

    def ticket(self, as_of: datetime) -> Optional[Passage]:
        """The rider's pass as it stood at as_of."""
        return self._memory.ticket(self._subject, ist_day(as_of), as_of, self.known_by)

    def trip(self, as_of: datetime) -> Optional[str]:
        """The trip the rider's own ticket names at as_of (None without a pass or with a cancelled one)."""
        passage = self.ticket(as_of)
        return None if passage is None else passage.ticket.trip

    def gate(self, as_of: datetime) -> GateState:
        """Consensus gate for the trip the rider's own ticket names ('unknown' without a trip)."""
        trip = self.trip(as_of)
        if trip is None:
            return GateState("unknown", None, None, None)
        return self._memory.gate_state(self._org, trip, ist_day(as_of), as_of, self.known_by)

    def note(self, as_of: datetime) -> Optional[Note]:
        """The rider's own latest note that is not forgotten; like the engine, none without a trip."""
        if self.trip(as_of) is None:
            return None
        return self._memory.note(self._subject, as_of, self.known_by)

    def gate_claim(self, as_of: datetime) -> Tuple[Claim, Tuple[str, ...]]:
        """What the engine lets Chief claim about the gate at as_of, and the record ids that claim rests on."""
        state, passage = self.gate(as_of), self.ticket(as_of)
        ids = tuple(r.id for r in (None if passage is None else passage.mail, state.sheet, state.marshal)
                    if r is not None)
        if state.state == "confirmed":
            return Claim("gate", state.gate, state.sheet.route), ids
        return Claim("no_gate"), ids

    def note_claim(self, as_of: datetime) -> Tuple[Claim, Tuple[str, ...]]:
        """Whether the rider has a visible note at as_of (by id only), as a claim."""
        note = self.note(as_of)
        return (Claim("no_note"), ()) if note is None else (Claim("note"), (note.id,))

    def history(self, as_of: datetime) -> List[Dict[str, Any]]:
        """The supersession chain of the rider's own trip as known at as_of (empty without a trip)."""
        trip = self.trip(as_of)
        return [] if trip is None else self._memory.history(self._org, trip, ist_day(as_of), as_of)

    def ignored(self, as_of: datetime) -> List[Fact]:
        """Seen but not trusted: rumours sent to the rider, and unapproved sheets of their trip."""
        found = self._memory.recall(self._subject, "rumour", as_of, self.known_by)
        trip = self.trip(as_of)
        if trip is not None:
            trip_subject = (self._org, trip, ist_day(as_of))
            for kind in ("sheet", "marshal"):
                found += [f for f in self._memory.recall(trip_subject, kind, as_of, self.known_by)
                          if f.trust not in TRUSTED]
        return found
