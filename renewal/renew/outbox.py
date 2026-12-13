"""The simulated outbox: proposals only, never sent, idempotent, one visible reminder per org and task.

Each proposal has a key. The same key again adds nothing ('already proposed'). Within (org, task, kind) only one
proposal is visible: a new key supersedes the old one. Every create, supersede and cancel is logged to the
hash-chained ledger (ids and times only).
"""
import hashlib
import json
from dataclasses import dataclass, replace
from datetime import datetime
from typing import Dict, List, NamedTuple, Optional, Tuple

from renew.drafts import Draft
from renew.ledger import Ledger
from renew.timeutil import format_ist_minute

STAMP = "SIMULATION - proposed for a person to review; nothing was sent, booked or scheduled"


@dataclass(frozen=True)
class Proposal:
    id: str
    key: str
    org: str
    task: str
    kind: str
    audience: str
    to: str
    sender: str
    subject: str
    body: str
    op: str
    action: str
    ring: Optional[str]
    owner: Optional[str]
    proposed_at: str
    status: str = "proposed"          # proposed | superseded | cancelled | seeded
    stamp: str = STAMP
    written_by: str = "rules"

    def to_json(self) -> dict:
        return dict(self.__dict__)


class ProposeResult(NamedTuple):
    proposal: Proposal
    created: bool
    message: str


def _key(org: str, task: str, draft: Draft) -> str:
    if draft.kind == "reminder":
        parts = [org, task, "reminder", draft.owner or "", draft.ring or ""]
    elif draft.audience == "supplier":
        digest = hashlib.sha256(draft.body.encode("utf-8")).hexdigest()[:16]
        parts = [org, task, draft.kind, draft.sender, draft.to, digest]
    else:
        parts = [org, task, draft.kind, draft.action, draft.to, draft.ring or ""]
    return json.dumps(parts)


class Outbox:
    """Proposals by key, the visible one per (org, task, kind), and the ledger they are logged to."""

    def __init__(self, ledger: Optional[Ledger] = None) -> None:
        self.ledger = ledger if ledger is not None else Ledger()
        self._by_key: Dict[str, Proposal] = {}
        self._visible: Dict[Tuple[str, str, str], str] = {}     # (org, task, kind) -> key
        self.history: List[Proposal] = []

    def seed_reminder(self, org: str, task: str, ledger_id: str, owner: str, ring: str) -> None:
        """Mirror the live reminder row of the input data, so 'keep' finds it in place."""
        key = json.dumps([org, task, "reminder", owner, ring])
        if key in self._by_key:
            return
        seeded = Proposal(ledger_id, key, org, task, "reminder", "internal", owner, "data", "existing reminder",
                          "", "seeded", "", ring, owner, "", status="seeded", stamp="input data row " + ledger_id)
        self._by_key[key] = seeded
        self._visible[(org, task, "reminder")] = key

    def visible(self, org: str, task: str, kind: str) -> List[Proposal]:
        key = self._visible.get((org, task, kind))
        return [] if key is None else [self._by_key[key]]

    def all_visible(self, org: str, task: str) -> List[Proposal]:
        return [self._by_key[k] for (o, t, _), k in self._visible.items() if (o, t) == (org, task)]

    def propose(self, draft: Draft, at: datetime) -> ProposeResult:
        """Add a draft as a proposal unless the same one is already there. Reminder cancels close the live one."""
        org, task = draft.org, draft.task
        when = format_ist_minute(at)
        if draft.kind == "cancel_reminder":
            return self._cancel(org, task, draft, when)
        key = _key(org, task, draft)
        slot = (org, task, draft.kind)
        if key in self._by_key and self._visible.get(slot) == key:
            existing = self._by_key[key]
            if existing.status == "seeded":
                return ProposeResult(existing, False, "already in place (input reminder {}); nothing new".format(
                    existing.id))
            return ProposeResult(existing, False, "already proposed ({}); nothing new".format(existing.id))
        proposal = Proposal("p-" + hashlib.sha256(key.encode("utf-8")).hexdigest()[:12], key, org, task, draft.kind,
                            draft.audience, draft.to, draft.sender, draft.subject, draft.body, draft.op, draft.action,
                            draft.ring, draft.owner, when, written_by=draft.written_by)
        message = "proposed {}".format(proposal.id)
        old_key = self._visible.get(slot)
        if old_key is not None:
            old = self._by_key[old_key]
            self._by_key[old_key] = replace(old, status="superseded")
            self.ledger.append("supersede", old.id, when)
            message += " (replaces {})".format(old.id)
        self._by_key[key] = proposal
        self._visible[slot] = key
        self.history.append(proposal)
        self.ledger.append("proposal:" + draft.kind, proposal.id, when)
        return ProposeResult(proposal, True, message)

    def _cancel(self, org: str, task: str, draft: Draft, when: str) -> ProposeResult:
        slot = (org, task, "reminder")
        key = self._visible.get(slot)
        marker = Proposal("cancel-" + (draft.subject.split(" ")[-1] or "none"), "cancel", org, task, "cancel_reminder",
                          "internal", draft.to, draft.sender, draft.subject, draft.body, "cancel", draft.action, None,
                          draft.owner, when)
        if key is None:
            return ProposeResult(marker, False, "already cancelled or no live reminder; nothing new")
        live = self._by_key[key]
        self._by_key[key] = replace(live, status="cancelled")
        del self._visible[slot]
        self.history.append(marker)
        self.ledger.append("cancel_reminder", live.id, when)
        return ProposeResult(marker, True, "cancelled reminder {}".format(live.id))
