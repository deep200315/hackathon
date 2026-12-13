"""One viewer, one task, one moment. The access check runs first: without a grant there is no Scope at all.

Everything Chief reads about a task goes through a Scope, which only returns records of the same org and room
recorded at or before the question time.
"""
from dataclasses import dataclass, field
from datetime import datetime
from typing import Any, Dict, List, Optional, Set

from renew import engine, rules
from renew.engine import Answer, Question
from renew.store import Chat, Doc, Handoff, Mail, Policy, Reminder, Signoff, Task
from renew.workspace import Workspace


class AccessDenied(Exception):
    """The viewer may not see this task now. The message never names anything inside the task."""


def _visible(records: List[Any], t: datetime) -> List[Any]:
    return sorted((r for r in records if r.at <= t), key=lambda r: (r.at, r.id))


@dataclass
class Scope:
    ws: Workspace
    org: str
    viewer: str
    task: Task
    t: datetime
    _answers: Dict[datetime, Answer] = field(default_factory=dict, repr=False)
    _domains: Optional[set] = field(default=None, repr=False)

    @property
    def room(self) -> str:
        return self.task.room

    @property
    def store(self):
        return self.ws.store

    def mails(self) -> List[Mail]:
        return _visible(self.store.mails_in(self.org, self.room), self.t)

    def chats(self) -> List[Chat]:
        return _visible(self.store.chats_in(self.org, self.room), self.t)

    def docs(self) -> List[Doc]:
        return _visible(self.store.docs_in(self.org, self.room), self.t)

    def signoffs(self) -> List[Signoff]:
        return _visible(self.store.signoffs_in(self.org, self.room), self.t)

    def handoffs(self) -> List[Handoff]:
        return _visible([h for h in self.store.handoffs_for(self.org, self.task.id) if h.room == self.room], self.t)

    def reminders(self) -> List[Reminder]:
        return _visible([r for r in self.store.reminders_for(self.org, self.task.id) if r.room == self.room], self.t)

    def policies(self) -> List[Policy]:
        return _visible(self.store.policies_in(self.org, self.room), self.t)

    def tasks(self) -> List[Task]:
        """Tasks of the same org and room already created (the room's board)."""
        found = [self.store.task(self.org, row["id"]) for row in self.ws.rows("tasks", self.org)
                 if row.get("room") == self.room]
        return _visible([t for t in found if t is not None], self.t)

    def doc(self, id: str) -> Optional[Doc]:
        found = self.store.doc(self.org, id)
        return found if found is not None and found.room == self.room and found.at <= self.t else None

    def is_internal(self, email: str) -> bool:
        """Staff of this org, or any address on the org's own mail domain."""
        if self.ws.person_by_email(self.org, email) is not None:
            return True
        if self._domains is None:
            self._domains = self.ws.internal_domains(self.org)
        return (email or "").lower().rsplit("@", 1)[-1] in self._domains

    def answer(self, moment: Optional[datetime] = None) -> Answer:
        """The engine's answer for this viewer at the question time or an earlier moment (never later)."""
        moment = self.t if moment is None else moment
        if moment > self.t:
            raise ValueError("a scope never answers for a moment after its question time")
        if moment not in self._answers:
            question = Question("chief", self.org, self.viewer, self.task.id, moment, "")
            self._answers[moment] = engine.answer(self.store, question)
        return self._answers[moment]

    def row(self, moment: Optional[datetime] = None) -> Dict[str, Optional[dict]]:
        return self.answer(moment).to_row()

    def visible_ids(self) -> Set[str]:
        """Ids this viewer may see now: the task, room records up to t, and staff of the org."""
        ids = {self.task.id}
        for group in (self.mails(), self.chats(), self.docs(), self.signoffs(), self.handoffs(), self.reminders(),
                      self.policies()):
            ids.update(r.id for r in group)
        ids.update(self.ws.staff_ids(self.org))
        ids.update(t.id for t in self.tasks())
        return ids


def open_scope(ws: Workspace, org: str, viewer: str, task_id: str, t: datetime) -> Scope:
    """The access check first: the task in this org, and the viewer's latest access row in its room is a grant."""
    task = ws.store.task(org, task_id)
    if task is None or not rules.is_granted(ws.store.access_rows(org, task.room, viewer), t):
        raise AccessDenied("no current access to this task")
    return Scope(ws, org, viewer, task, t)
