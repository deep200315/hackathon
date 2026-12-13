"""What changed between two moments, and why: a field-by-field diff of the five groups, each change attributed
to the record(s) that caused it by leave-one-out.

For every record that became visible or took effect in (since, now], re-answer at `now` with that record hidden;
if a changed field comes out different, that record is a cause. A change no single record explains is either the
clock (it still happens with every new record hidden: a due time or the cut-off passed) or several records together.
"""
from datetime import datetime
from typing import Any, Dict, Iterable, List, Optional, Set

from renew import engine
from renew.engine import GROUPS, Question
from renew.fmt import clock, inr, pct
from renew.scope import Scope
from renew.store import Staff, Task
from renew.timeutil import format_ist_minute

CAP = 60   # at most this many candidate records are tried one by one; beyond that: "several records"


class Hidden:
    """A Source that behaves like the store with some record ids removed (for leave-one-out)."""

    def __init__(self, source: Any, hidden: Set[str]) -> None:
        self._source = source
        self._hidden = set(hidden)

    def _keep(self, records: Iterable[Any]) -> List[Any]:
        return [r for r in records if r.id not in self._hidden]

    def _filter(self, result: Any) -> Any:
        if isinstance(result, (list, tuple)):
            return self._keep(result)
        if result is not None and not isinstance(result, (Task, Staff)) and getattr(result, "id", None) in self._hidden:
            return None   # a hidden single record (the task and staff are never hidden)
        return result

    def __getattr__(self, name: str):
        method = getattr(self._source, name)
        if not callable(method):
            return method
        return lambda *args, **kwargs: self._filter(method(*args, **kwargs))


def flatten(row: Dict[str, Optional[dict]]) -> Dict[str, Any]:
    """{'group.field': value}; a null group gives 'group': None; rider lists are sorted."""
    flat: Dict[str, Any] = {}
    for group in GROUPS:
        values = row.get(group)
        if values is None:
            flat[group] = None
            continue
        for key, value in values.items():
            flat["{}.{}".format(group, key)] = sorted(value) if isinstance(value, list) else value
    return flat


def candidates(scope: Scope, since: datetime) -> List[Any]:
    """Records of the room (and the viewer's access rows) that appeared or took effect in (since, t]."""
    t = scope.t
    found = [r for r in (scope.mails() + scope.chats() + scope.signoffs() + scope.handoffs() + scope.reminders()
                         + scope.policies()) if r.at > since]
    for d in scope.docs():
        if d.at > since or since < d.effective <= t or (d.access_ends is not None and since < d.access_ends <= t):
            found.append(d)
    found += [a for a in scope.store.access_rows(scope.org, scope.room, scope.viewer) if since < a.at <= t]
    return sorted(found, key=lambda r: (r.at, r.id))


def _table(record: Any) -> str:
    return type(record).__name__.lower()


def describe(scope: Scope, record: Any) -> str:
    """One plain phrase for a record, e.g. 'handoff x130512d1091d to Nisha Paul accepted at 16:20'."""
    ws, org, kind = scope.ws, scope.org, _table(record)
    if kind == "handoff":
        return "handoff {} to {} {} at {}".format(record.id, ws.name(org, record.to), record.status, clock(record.at))
    if kind == "mail":
        return "mail {} from {} to {} at {}".format(record.id, ws.sender_label(org, record.sender).split(" (")[0],
                                                    record.to, clock(record.at))
    if kind == "doc":
        if record.kind == "quotation":
            return "quote r{} {} ({}, effective {})".format(record.revision, record.id, record.status,
                                                           clock(record.effective))
        return "{} {} ({})".format(record.kind, record.id, record.status)
    if kind == "signoff":
        return "sign-off {} by {}: {} on {} at {}".format(record.id, ws.name(org, record.by), record.decision,
                                                         record.quote, clock(record.at))
    if kind == "chat":
        return "chat {} by {} at {}".format(record.id, ws.name(org, record.writer), clock(record.at))
    if kind == "policy":
        return "policy {} at {}".format(record.id, clock(record.at))
    if kind == "reminder":
        return "reminder {} ({}) at {}".format(record.id, record.status, clock(record.at))
    if kind == "access":
        return "access {} ({}) at {}".format(record.id, record.state, clock(record.at))
    return "{} {}".format(kind, record.id)


def what_changed(scope: Scope, since: datetime, cap: int = CAP) -> Dict[str, Any]:
    """Diff the five groups between `since` and the scope's time, with causes for every changed field."""
    if since >= scope.t:
        raise ValueError("since must be earlier than the question time")
    before, after = flatten(scope.row(since)), flatten(scope.row())
    order = {"followup": 0, "next": 1, "price": 2, "approval": 3, "agreement": 4}
    changed = sorted((key for key in set(before) | set(after) if before.get(key) != after.get(key)),
                     key=lambda key: (order.get(key.split(".")[0], 9), key))
    pool = candidates(scope, since)
    tried, truncated = pool[:cap], len(pool) > cap
    causes: Dict[str, List[Any]] = {key: [] for key in changed}
    question = Question("changes", scope.org, scope.viewer, scope.task.id, scope.t, "")
    if changed:
        for record in tried:
            hidden_row = flatten(engine.answer(Hidden(scope.store, {record.id}), question).to_row())
            for key in changed:
                if hidden_row.get(key) != after.get(key):
                    causes[key].append(record)
        without_all = flatten(engine.answer(Hidden(scope.store, {r.id for r in pool}), question).to_row()) \
            if any(not causes[k] for k in changed) else {}
    entries = []
    for key in changed:
        found = causes[key]
        if found:
            by = "records"
        elif without_all.get(key) == after.get(key):
            by = "clock"
        else:
            by = "several records" if not truncated else "several records (more than {} candidates)".format(cap)
        entries.append({"field": key, "was": before.get(key), "now": after.get(key), "by": by,
                        "causes": [{"id": r.id, "table": _table(r), "at": format_ist_minute(r.at),
                                    "what": describe(scope, r)} for r in found]})
    return {"since": format_ist_minute(since), "now": format_ist_minute(scope.t), "changes": entries,
            "candidates": len(pool), "truncated": truncated, "story": story(scope, entries, since),
            "sources": sorted({c["id"] for e in entries for c in e["causes"]})}


def _value(scope: Scope, key: str, value: Any) -> str:
    if value is None:
        return "none"
    if key in ("followup.owner",):
        return scope.ws.name(scope.org, value)
    if key in ("price.annual", "price.increase", "price.year_one", "agreement.original", "agreement.current"):
        return inr(value)
    if key == "price.bps":
        return pct(value)
    if isinstance(value, bool):
        return "yes" if value else "no"
    if isinstance(value, list):
        return ", ".join(value) or "none"
    if isinstance(value, str) and len(value) > 16 and value[10:11] == "T":
        return value[11:16]
    return str(value)


LABELS = {"followup.owner": "the follow-up owner", "followup.handoff": "the accepted handoff",
          "followup.state": "the promise", "followup.receipt": "the reservation receipt",
          "next.action": "the next step", "next.reminder": "the reminder plan", "next.ring": "the reminder time",
          "price.quote": "the valid quote", "price.letter": "the quote's letter", "price.annual": "the annual price",
          "price.increase": "the increase", "price.bps": "the increase rate", "price.year_one": "the year-one cost",
          "approval.vp": "the VP's sign-off", "approval.finance": "Finance's sign-off",
          "approval.cleared": "price cleared", "approval.over_limit": "over the limit",
          "approval.paused": "supplier contact paused", "approval.instruction": "the VP's latest instruction",
          "approval.policy": "the approval policy", "agreement.riders": "the riders in force",
          "agreement.current": "the current annual charge"}


def _clock_reason(scope: Scope, since: datetime) -> str:
    """Which deadline the clock crossed between since and now."""
    terms = scope.answer().evidence.terms
    if terms is not None and since < terms.cutoff <= scope.t:
        return "the {} cut-off passed".format(clock(terms.cutoff))
    if since < scope.task.due <= scope.t:
        return "the {} due time passed".format(clock(scope.task.due))
    return "time passed; no new record"


def story(scope: Scope, entries: List[Dict[str, Any]], since: datetime) -> List[str]:
    """Plain sentences, one per changed field, naming the cause."""
    if not entries:
        return ["Nothing in the answer changed since {}.".format(clock(since))]
    lines = []
    for e in entries:
        what = LABELS.get(e["field"], e["field"])
        head = "{}: {} -> {}".format(what[0].upper() + what[1:], _value(scope, e["field"], e["was"]),
                                     _value(scope, e["field"], e["now"]))
        if e["causes"]:
            lines.append("{} (because of {}).".format(head, "; ".join(c["what"] for c in e["causes"])))
        elif e["by"] == "clock":
            lines.append("{} ({}).".format(head, _clock_reason(scope, since)))
        else:
            lines.append("{} ({}).".format(head, e["by"]))
    return lines
