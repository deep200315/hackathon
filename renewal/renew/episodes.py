"""Episodic memory and self-correction: what Chief told each viewer, and a one-line notice when it changed.

Each answer is kept as an episode (the five groups it showed, never the reply text). On the viewer's next
question about the same task, if any group differs, the change attribution (changes.py) writes one plain
sentence such as "Update since 16:12: Nisha Paul now owns the follow-up (handoff x130512d1091d accepted 16:20);
the reminder must be replaced." Computed by rules, never by the model. Writes go to the hash-chained ledger.
"""
import hashlib
import json
from dataclasses import dataclass
from datetime import datetime
from typing import Any, Dict, List, Optional, Tuple

from renew.changes import flatten, what_changed
from renew.fmt import clock, inr, pct
from renew.ledger import Ledger
from renew.scope import Scope
from renew.timeutil import format_ist_minute

Key = Tuple[str, str, str]


@dataclass(frozen=True)
class Episode:
    id: str
    org: str
    viewer: str
    task: str
    asked_at: datetime
    intent: str
    row: Dict[str, Any]

    def to_json(self) -> Dict[str, Any]:
        return {"id": self.id, "asked_at": format_ist_minute(self.asked_at), "intent": self.intent}


class Episodes:
    def __init__(self, ledger: Ledger) -> None:
        self.ledger = ledger
        self._by: Dict[Key, List[Episode]] = {}

    def of(self, org: str, viewer: str, task: str) -> List[Episode]:
        return list(self._by.get((org, viewer, task), []))

    def last_before(self, org: str, viewer: str, task: str, t: datetime) -> Optional[Episode]:
        """The latest episode at or before t (one at t itself is a replay: same answer, so no notice)."""
        earlier = [e for e in self._by.get((org, viewer, task), []) if e.asked_at <= t]
        return max(earlier, key=lambda e: e.asked_at) if earlier else None

    def record(self, scope: Scope, intent: str) -> Episode:
        key = (scope.org, scope.viewer, scope.task.id)
        row = scope.row()
        digest = hashlib.sha256(json.dumps([key, format_ist_minute(scope.t), intent, row], sort_keys=True)
                                .encode("utf-8")).hexdigest()[:12]
        episode = Episode("e-" + digest, scope.org, scope.viewer, scope.task.id, scope.t, intent, row)
        self._by.setdefault(key, []).append(episode)
        self.ledger.append("episode", episode.id, format_ist_minute(scope.t))
        return episode

    def notice(self, scope: Scope) -> Optional[Dict[str, Any]]:
        """A one-line update when the groups changed since this viewer's previous answer on this task."""
        previous = self.last_before(scope.org, scope.viewer, scope.task.id, scope.t)
        if previous is None or previous.asked_at == scope.t or flatten(previous.row) == flatten(scope.row()):
            return None
        changes = what_changed(scope, previous.asked_at)
        text = notice_text(scope, changes["changes"], previous.asked_at)
        if text is None:
            return None
        self.ledger.append("notice", previous.id, format_ist_minute(scope.t))
        return {"since": format_ist_minute(previous.asked_at), "episode": previous.id, "text": text,
                "fields": [c["field"] for c in changes["changes"]], "sources": changes["sources"]}


def notice_text(scope: Scope, entries: List[Dict[str, Any]], since: datetime) -> Optional[str]:
    """The notice sentence from the change attribution, by a fixed priority."""
    if not entries:
        return None
    by = {e["field"]: e for e in entries}
    row, ws, org = scope.row(), scope.ws, scope.org
    parts: List[str] = []
    if "followup.receipt" in by and row["followup"]["receipt"]:
        receipt = next(m for m in scope.mails() if m.id == row["followup"]["receipt"])
        parts.append("the buses are now reserved: {}'s HOLD {} reached the desk at {}".format(
            ws.sender_label(org, receipt.sender).split(" (")[0], receipt.id, clock(receipt.at)))
    if "followup.owner" in by:
        handoff = row["followup"]["handoff"]
        when = next((clock(h.at) for h in scope.handoffs() if h.id == handoff), "")
        parts.append("{} now owns the follow-up{}".format(
            ws.name(org, row["followup"]["owner"]),
            " (handoff {} accepted {})".format(handoff, when) if handoff else ""))
    if "price.quote" in by and row["price"]:
        quote = scope.answer().evidence.quote
        parts.append("the valid offer is now r{} ({}): {} a year, a real increase of {}".format(
            quote.revision, quote.id, inr(row["price"]["annual"]), pct(row["price"]["bps"])))
    if "approval.cleared" in by:
        approval = row["approval"]
        parts.append("the price now has both approvals ({}, {})".format(approval["finance"], approval["vp"])
                     if approval["cleared"] else "the price is no longer cleared")
    if "approval.paused" in by:
        parts.append("supplier contact is now {} ({})".format(
            "paused" if row["approval"]["paused"] else "allowed again", row["approval"]["instruction"]))
    if "next.action" in by:
        parts.append("the next step is now {}".format(row["next"]["action"]))
    plan = {"replace": "the reminder must be replaced", "cancel": "the live reminder should be cancelled",
            "create": "a reminder must be created"}
    if "next.reminder" in by and row["next"]["reminder"] in plan:
        parts.append(plan[row["next"]["reminder"]])
    if "followup.state" in by and "followup.receipt" not in by:
        parts.append("the promise is now {}".format(row["followup"]["state"]))
    if not parts:
        parts.append("{} changed".format(", ".join(sorted(by))))
    return "Update since {}: {}.".format(clock(since), "; ".join(parts))
