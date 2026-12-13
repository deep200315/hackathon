"""Thin wrapper over the Renewal engine and agent ("Leena's desk"). No rule lives here: every row, explanation
and timeline cell comes from `renew.engine`, and every chat reply, draft and proposal from `renew.agent`; this
module only loads the data once per size, keeps agent sessions in memory, names record ids for people and
reshapes engine and agent objects for JSON.

Import note: chief_service puts engine/ first on sys.path for its top-level `chief` and `solve`. The
renewal folder has its own top-level solve.py, so it is appended (searched last) and only the `renew`
package is imported from it.

The viewer that reaches this service is trusted input (the demo UI picks it). A real deployment must take
it from the caller's authentication instead.
"""
import re
import sys
import threading
from dataclasses import dataclass, field
from datetime import date, datetime, time, timedelta
from functools import lru_cache
from pathlib import Path
from typing import Any, Callable, Dict, Iterator, List, Optional, Tuple

from app.config import Settings, get_settings
from app.errors import BadRequest, NotFound
from app.schemas import (ExplainResponse, RenewalAccess, RenewalAnswer, RenewalAskRequest, RenewalAskResponse,
                         RenewalCase, RenewalCell, RenewalName, RenewalPerson, RenewalQuestion)
from app.session_pool import SessionPool

_RENEWAL_DIR = str(get_settings().RENEWAL_DIR)
if _RENEWAL_DIR not in sys.path:
    sys.path.append(_RENEWAL_DIR)

from renew import agent, engine, rules  # noqa: E402
from renew.explain import render  # noqa: E402
from renew.firewall import Secrets, check, secrets_for  # noqa: E402
from renew.llm import DEFAULT_MODEL, CachedClient, GeminiClient, ModelClient  # noqa: E402
from renew.scope import open_scope  # noqa: E402
from renew.session import Session  # noqa: E402
from renew.store import TABLES, Store, Task  # noqa: E402
from renew.timeutil import IST, parse_time  # noqa: E402
from renew.workspace import Workspace, load_workspace  # noqa: E402

ORG = "TW"
SIZES = ("1000", "10000")
DEMO_DAY = date(2026, 12, 14)
CLOCK = re.compile(r"(\d{2}):(\d{2})")
MAX_TIMELINE_CELLS = 360
CONSOLE_QUESTION = "console"
OPENING_QUESTIONS = ("x29e267e6f08b", "x3f117b2f2c07")  # pilot (1000) and rollout (10000): their tasks go first
SNIPPET = 90
MAX_SESSIONS = 200
FIREWALL_BLOCKED = "firewall blocked a supplier draft: "

# raw table -> the kind of record a name describes
_KINDS = {"staff": "staff", "tasks": "task", "documents": "document", "mail": "mail", "chat": "chat",
          "signoffs": "signoff", "policy": "policy", "handoffs": "handoff", "reminders": "reminder"}


def parse_at(text: str) -> datetime:
    """HH:MM means that clock time on 2026-12-14 India time; otherwise an ISO time with an offset."""
    try:
        clock = CLOCK.fullmatch(text)
        if clock:
            return datetime.combine(DEMO_DAY, time(int(clock[1]), int(clock[2])), tzinfo=IST)
        return parse_time(text)
    except ValueError:
        raise BadRequest("time must be HH:MM or an ISO time with a UTC offset, got {!r}".format(text)) from None


def clock_of(moment: datetime) -> str:
    """HH:MM India time on the demo day; a dated label on any other day."""
    local = moment.astimezone(IST)
    return local.strftime("%H:%M") if local.date() == DEMO_DAY else local.strftime("%d %b %H:%M")


def _rupees(amount: int) -> str:
    """Whole rupees with Indian digit grouping, e.g. INR 58,00,000."""
    digits = str(abs(amount))
    head, tail = digits[:-3], digits[-3:]
    groups = []
    while len(head) > 2:
        groups.insert(0, head[-2:])
        head = head[:-2]
    return "INR {}{}".format("-" if amount < 0 else "", ",".join(([head] if head else []) + groups + [tail]))


def _snippet(text: str) -> str:
    line = " ".join(text.split())
    return line if len(line) <= SNIPPET else line[:SNIPPET - 1].rstrip() + "…"


def _ids(value: Any) -> Iterator[str]:
    """Every string inside a row, in order (callers keep the ones that are record ids)."""
    if isinstance(value, str):
        yield value
    elif isinstance(value, dict):
        for item in value.values():
            yield from _ids(item)
    elif isinstance(value, list):
        for item in value:
            yield from _ids(item)


@dataclass
class _Data:
    """One size: the agent's workspace (and the engine's store inside it), its questions, and the raw records
    used only for human labels."""
    ws: Workspace
    questions: List[engine.Question]
    raw: Dict[str, Tuple[str, dict]] = field(default_factory=dict)      # id -> (table, record)
    staff_by_email: Dict[str, dict] = field(default_factory=dict)
    question_at: Dict[Tuple[str, str, datetime], str] = field(default_factory=dict)  # (task, viewer, at) -> id

    @property
    def store(self) -> Store:
        return self.ws.store

    @classmethod
    def load(cls, folder: Path) -> "_Data":
        ws = load_workspace(folder)
        data = cls(ws, [engine.parse_question(raw) for raw in ws.questions])
        for table in TABLES:
            for record in ws.rows(table, ORG):
                data.raw[record["id"]] = (table, record)
                if table == "staff":
                    data.staff_by_email[record["email"].lower()] = record
        for q in data.questions:
            data.question_at.setdefault((q.task, q.viewer, q.at), q.id)
        return data

    def record(self, table: str, id: str) -> Optional[dict]:
        found = self.raw.get(id)
        return found[1] if found and found[0] == table else None

    def person(self, staff_id: str) -> RenewalPerson:
        staff = self.record("staff", staff_id)
        if staff is None:
            return RenewalPerson(id=staff_id, name=staff_id, role="unknown")
        return RenewalPerson(id=staff_id, name=staff.get("name") or staff["email"], role=staff["role"])

    def _who(self, staff_id: str) -> str:
        """'Name (role)' for a staff id, or the bare id when nobody has it."""
        staff = self.record("staff", staff_id)
        return staff_id if staff is None else "{} ({})".format(staff.get("name") or staff["email"], staff["role"])

    def _sender(self, email: str) -> str:
        staff = self.staff_by_email.get(email.lower())
        return "{} <{}>".format(staff["name"], email) if staff and staff.get("name") else email

    def name(self, id: str) -> Optional[RenewalName]:
        """A plain label for one record id, or None when the id names no record."""
        found = self.raw.get(id)
        if found is None or found[0] not in _KINDS:
            return None
        table, r = found
        kind = _KINDS[table]
        when = clock_of(parse_time(r["at"])) if "at" in r else ""
        if table == "staff":
            return RenewalName(label=r.get("name") or r["email"], kind=kind, role=r["role"])
        if table == "tasks":
            return RenewalName(label=r.get("title") or id, kind=kind)
        if table == "documents":
            return RenewalName(label=r.get("title") or r["kind"], kind=kind, status=r["status"])
        if table == "mail":
            label = "{} · from {} · {}".format(r.get("subject") or "(no subject)", self._sender(r["sender"]), when)
            return RenewalName(label=label, kind=kind, status=r["delivery"])
        if table == "chat":
            return RenewalName(label="{}, {}: “{}”".format(self._who(r["writer"]), when, _snippet(r["text"])),
                               kind=kind)
        if table == "signoffs":
            return RenewalName(label="{}, {}".format(self._who(r["by"]), when), kind=kind, status=r["decision"])
        if table == "policy":
            label = "Spending policy of {}: limit {}.{:02d}%, year-one ceiling {}".format(
                when, int(r["max_bps"]) // 100, int(r["max_bps"]) % 100, _rupees(int(r["year_one_limit"])))
            return RenewalName(label=label, kind=kind)
        if table == "handoffs":
            return RenewalName(label="Hand-off to {}, {}".format(self._who(r["to"]), when), kind=kind,
                               status=r["status"])
        return RenewalName(label="Reminder for {}, rings {}".format(self._who(r["owner"]), clock_of(parse_time(r["due"]))),
                           kind=kind, status=r["status"])


def _cell(at: datetime, groups: Optional[Dict[str, Optional[dict]]]) -> RenewalCell:
    """One minute of the strip: the engine's action and states, or all null without a visible answer."""
    if groups is None:
        return RenewalCell(at=clock_of(at), action=None, followup_state=None, owner=None, over_limit=None,
                           cleared=None, paused=None, receipt=None)
    followup, approval = groups["followup"], groups["approval"]
    return RenewalCell(at=clock_of(at), action=groups["next"]["action"], followup_state=followup["state"],
                       owner=followup["owner"], over_limit=approval["over_limit"], cleared=approval["cleared"],
                       paused=approval["paused"], receipt=followup["receipt"] is not None)


def _firewall(draft: Dict[str, Any], secrets: Secrets) -> Dict[str, Any]:
    """The agent's own outbound check, re-run on one proposed draft so the console can show its verdict."""
    if draft["audience"] != "supplier":
        return {"applies": False, "ok": True, "reasons": []}
    verdict = check(draft["subject"] + "\n" + draft["body"], secrets)
    return {"applies": True, "ok": verdict.ok, "reasons": verdict.reasons()}


@dataclass
class _Chat:
    """One conversation: the agent session (episodes, outbox, ledger, costs) and its live model client, if any."""
    session: Session
    lock: threading.Lock = field(default_factory=threading.Lock)
    live_client: Optional[ModelClient] = None


class RenewalService:
    """Everything the Renewal HTTP routes need, built over one set of settings."""

    def __init__(self, settings: Settings, client_factory: Optional[Callable[[], Optional[ModelClient]]] = None) -> None:
        """client_factory (tests) supplies the model client instead of a live Gemini one."""
        self._settings = settings
        self._client_factory = client_factory
        self._data: Dict[str, _Data] = {}
        self._load_lock = threading.Lock()
        self._chats: SessionPool[_Chat] = SessionPool(MAX_SESSIONS, self._new_chat)

    # ---- data ----------------------------------------------------------------------------

    def sizes(self) -> List[str]:
        return [size for size in SIZES if self._folder(size).is_dir()]

    def _folder(self, size: str) -> Path:
        return self._settings.RENEWAL_DATA / size / "renewal"

    def _loaded(self, size: str) -> _Data:
        if size not in self.sizes():
            raise BadRequest("size must be one of {}, got {!r}".format(self.sizes(), size))
        with self._load_lock:
            if size not in self._data:
                self._data[size] = _Data.load(self._folder(size))
            return self._data[size]

    @staticmethod
    def _task(data: _Data, task_id: str) -> Task:
        task = data.store.task(ORG, task_id)
        if task is None:
            raise NotFound("no task {} in this data".format(task_id))
        return task

    @staticmethod
    def _viewer(data: _Data, viewer_id: str) -> RenewalPerson:
        if data.store.staff_by_id(ORG, viewer_id) is None:
            raise NotFound("no staff member {} in this data".format(viewer_id))
        return data.person(viewer_id)

    def _ask(self, data: _Data, task_id: str, viewer_id: str, at: datetime) -> engine.Answer:
        question_id = data.question_at.get((task_id, viewer_id, at), CONSOLE_QUESTION)
        return engine.answer(data.store, engine.Question(question_id, ORG, viewer_id, task_id, at, ""))

    # ---- reads ---------------------------------------------------------------------------

    def cases(self, size: str) -> List[RenewalCase]:
        """One case per task that has questions; the pilot or rollout opening task first."""
        data = self._loaded(size)
        by_task: Dict[str, List[engine.Question]] = {}
        for q in data.questions:
            by_task.setdefault(q.task, []).append(q)
        opening = {q.task for q in data.questions if q.id in OPENING_QUESTIONS}
        cases = [self._case(data, task_id, questions) for task_id, questions in by_task.items()
                 if data.record("tasks", task_id) is not None]
        return sorted(cases, key=lambda case: (case.task not in opening, case.agreement_title, case.title, case.task))

    @staticmethod
    def _case(data: _Data, task_id: str, questions: List[engine.Question]) -> RenewalCase:
        task = data.record("tasks", task_id) or {}
        agreement = data.record("documents", task.get("source", "")) or {}
        return RenewalCase(
            task=task_id, title=task.get("title") or task_id, agreement_title=agreement.get("title") or "",
            room=task["room"], owner=data.person(task["owner"]), due=clock_of(parse_time(task["due"])),
            questions=[RenewalQuestion(id=q.id, viewer=data.person(q.viewer), at=clock_of(q.at), text=q.text)
                       for q in sorted(questions, key=lambda q: (q.at, q.id not in OPENING_QUESTIONS))])

    def answer(self, size: str, task_id: str, viewer_id: str, at_text: str) -> RenewalAnswer:
        data, at = self._loaded(size), parse_at(at_text)
        task, viewer = self._task(data, task_id), self._viewer(data, viewer_id)
        result = self._ask(data, task_id, viewer_id, at)
        row = result.to_row()
        names: Dict[str, RenewalName] = {}
        if result.groups is not None:
            for id in _ids(row):
                if id not in names and (name := data.name(id)) is not None:
                    names[id] = name
        rows = data.store.access_rows(ORG, task.room, viewer_id)
        access = rules.latest(rules.seen(rows, at))
        return RenewalAnswer(
            row=row, authorised=rules.is_granted(rows, at), explain=render(result), names=names, viewer=viewer,
            access=RenewalAccess(state="none", at=None) if access is None else
            RenewalAccess(state=access.state, at=clock_of(access.at)))

    def timeline(self, size: str, task_id: str, viewer_id: str, start: str, end: str) -> List[RenewalCell]:
        data, first, last = self._loaded(size), parse_at(start), parse_at(end)
        count = int((last - first) / timedelta(minutes=1)) + 1
        if count < 1 or count > MAX_TIMELINE_CELLS:
            raise BadRequest("the range must run forward and cover at most {} minutes".format(MAX_TIMELINE_CELLS))
        self._task(data, task_id)
        self._viewer(data, viewer_id)
        moments = [first + timedelta(minutes=step) for step in range(count)]
        return [_cell(moment, self._ask(data, task_id, viewer_id, moment).groups) for moment in moments]

    def explain(self, question_id: str, size: str) -> ExplainResponse:
        data = self._loaded(size)
        question = next((q for q in data.questions if q.id == question_id), None)
        if question is None:
            raise NotFound("no question {} in the {} data".format(question_id, size))
        result = engine.answer(data.store, question)
        return ExplainResponse(row=result.to_row(), text=render(result))


    # ---- the agent ------------------------------------------------------------------------

    def _configured(self) -> bool:
        return bool(self._settings.GEMINI_API_KEY) or self._client_factory is not None

    def ask(self, request: RenewalAskRequest) -> RenewalAskResponse:
        """One question to the agent in a kept session, so notices and 'already proposed' work across asks."""
        data, at = self._loaded(request.size), parse_at(request.at)
        self._task(data, request.task)
        self._viewer(data, request.viewer)
        mode = request.mode or ("ai" if self._configured() else "rules")
        chat = self._chats.get(request.session_id, request.size)
        with chat.lock:
            client = None if mode == "rules" else self._client(chat)
            reply = agent.ask(chat.session, ORG, request.viewer, request.task, at, request.text, client, mode)
            model = getattr(client, "model", None) or self._settings.GEMINI_MODEL or DEFAULT_MODEL
            cost_line = chat.session.costs.line(model)
        raw = reply.to_json()
        drafts, flags = raw["drafts"], []
        if not reply.refused:
            secrets = secrets_for(open_scope(data.ws, ORG, request.viewer, request.task, at))
            drafts = [dict(draft, firewall=_firewall(draft, secrets)) for draft in drafts]
            if reply.intent == "unsafe":
                flags = sorted({hit.kind for hit in check(request.text, secrets).hits})
        blocked = [line[len(FIREWALL_BLOCKED):] for line in reply.trace if line.startswith(FIREWALL_BLOCKED)]
        return RenewalAskResponse(**{**raw, "drafts": drafts}, firewall_flags=flags, firewall_blocked=blocked,
                                  cost_line=cost_line, raw=raw)

    def reset(self, session_id: str) -> None:
        self._chats.drop(session_id)

    def _new_chat(self, size: str) -> _Chat:
        return _Chat(Session(self._loaded(size).ws))

    def _client(self, chat: _Chat) -> Optional[ModelClient]:
        """The chat's model client (injected, or a cached Gemini one), or None when no model is set up."""
        if self._client_factory is not None:
            return self._client_factory()
        key = self._settings.GEMINI_API_KEY
        if not key:
            return None
        if chat.live_client is None:
            live = GeminiClient(key, self._settings.GEMINI_MODEL or DEFAULT_MODEL)
            chat.live_client = CachedClient(live, self._settings.RENEWAL_DIR / ".cache" / "llm.jsonl", live.model)
        return chat.live_client


@lru_cache
def get_renewal_service() -> RenewalService:
    return RenewalService(get_settings())
