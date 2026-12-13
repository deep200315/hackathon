"""Episodic memory: what Chief told a rider, kept as a claim and the ids it rested on, never the words.

An episode stores the question only as a hash, so no note text can ever sit here. Episodes are frozen:
a status change replaces the episode, which lets a forked memory share them safely.
"""
import hashlib
from dataclasses import dataclass, replace
from datetime import datetime
from typing import Any, Dict, Optional, Tuple

from mira.audit import normalise_words
from mira.timeutil import format_ist_minute

GATE_KINDS = ("gate", "no_gate")
NOTE_KINDS = ("note", "no_note")
CURRENT, STALE, CORRECTED = "current", "stale", "corrected"


@dataclass(frozen=True)
class Claim:
    """What Chief claimed: a confirmed gate (and route), no confirmed gate, or a note / no note."""
    kind: str                       # gate | no_gate | note | no_note
    gate: Optional[int] = None
    route: Optional[str] = None

    @property
    def family(self) -> str:
        """gate for gate claims, note for note claims: the two things a rider can be told."""
        return "gate" if self.kind in GATE_KINDS else "note"

    def to_json(self) -> Dict[str, Any]:
        return {"kind": self.kind, "gate": self.gate, "route": self.route}


@dataclass(frozen=True)
class Notice:
    """A correction or update for a rider, computed by the engine's rules (never by a model)."""
    kind: str                       # correction | update
    episode_id: str
    was: str
    now: str
    because: str
    fact_id: str
    text: str                       # the one sentence that opens the reply

    def to_json(self) -> Dict[str, str]:
        return {"kind": self.kind, "episode_id": self.episode_id, "was": self.was, "now": self.now,
                "because": self.because, "fact_id": self.fact_id, "text": self.text}


@dataclass(frozen=True)
class Episode:
    """One reply Chief gave: when, about which moment, the claim, and the record ids it depended on."""
    id: str
    org: str
    staff: str
    asked_at: datetime
    as_of: datetime
    question_hash: str
    claim: Claim
    depends_on: Tuple[str, ...]
    status: str = CURRENT
    superseded_by: Optional[str] = None
    notice: Optional[Notice] = None   # the pending notice while stale; not part of the JSON

    @property
    def about_now(self) -> bool:
        """True when the rider asked about the present: only those can go stale; past answers are history."""
        return self.as_of == self.asked_at

    def with_status(self, status: str, superseded_by: Optional[str] = None,
                    notice: Optional[Notice] = None) -> "Episode":
        """The same episode with a new status (episodes are frozen)."""
        return replace(self, status=status, superseded_by=superseded_by, notice=notice)

    def to_json(self) -> Dict[str, Any]:
        return {"id": self.id, "org": self.org, "staff": self.staff, "asked_at": format_ist_minute(self.asked_at),
                "as_of": format_ist_minute(self.as_of), "question_text_hash": self.question_hash,
                "claim": self.claim.to_json(), "depends_on": list(self.depends_on), "status": self.status,
                "superseded_by": self.superseded_by}


def question_hash(text: str) -> str:
    """sha256 of the question's normalised words: enough to tell repeats apart, useless for recovering text."""
    return hashlib.sha256(" ".join(normalise_words(text)).encode("utf-8")).hexdigest()


def episode_id(org: str, staff: str, ordinal: int, asked_at: datetime) -> str:
    """A stable id: the rider's nth episode, hashed with who and when."""
    seed = "{}|{}|{}|{}".format(org, staff, ordinal, asked_at.isoformat())
    return "e" + hashlib.sha256(seed.encode("utf-8")).hexdigest()[:11]
