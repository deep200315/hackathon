"""Thin wrapper over the Mira engine and the Chief agent. No rule lives here: every answer, gate state,
explanation and eval result comes from `engine/`; this module only loads data, keeps chat sessions in
memory and reshapes engine objects for JSON.

The login that reaches this service is trusted input (the demo UI picks the rider). A real deployment
must take it from the caller's authentication instead.
"""
import json
import os
import re
import sys
import threading
from dataclasses import dataclass, field
from datetime import datetime, timedelta, timezone
from functools import lru_cache
from pathlib import Path
from typing import Any, Callable, Dict, List, NamedTuple, Optional, Tuple

from app.config import Settings, get_settings
from app.errors import BadRequest, NotFound  # noqa: F401  (re-exported for app.main and tests)
from app.session_pool import SessionPool
from app.schemas import (AskRequest, AskResponse, Decision, EvalCase, EvalsResponse, ExplainResponse,
                         ForgetRequest, ForgetResponse, LedgerStatus, MemorySnapshot, ModelInfo, Receipt, Rider,
                         TimelineCell)

_ENGINE_DIR = str(get_settings().ENGINE_DIR)
if _ENGINE_DIR not in sys.path:
    sys.path.insert(0, _ENGINE_DIR)

import chief  # noqa: E402
from evals import run_evals  # noqa: E402
from mira import agent, engine  # noqa: E402
from mira.explain import render  # noqa: E402
from mira.llm import DEFAULT_MODEL, CachedClient, GeminiClient, ModelClient  # noqa: E402
from mira.memory import Memory  # noqa: E402
from mira.session import Emission, Session  # noqa: E402
from mira.store import Store, load_store  # noqa: E402
from mira.tools import ToolContext, call_tool  # noqa: E402
from mira.timeutil import IST, at_ist, format_ist_minute, ist_day, parse_time  # noqa: E402
from mira.verify import gate_state_of  # noqa: E402
from solve import questions_of  # noqa: E402

from app.turn_log import TurnLog  # noqa: E402

ORG = "TW"
SIZES = ("1000", "10000")
DEMO_DAY = "2026-12-14"
CLOCK = re.compile(r"\d{2}:\d{2}")
MAX_SESSIONS = 200
MAX_TIMELINE_CELLS = 360
FORGET_TEXT = "Please forget my note"
NOT_TRUSTED_PREFIX = "seen but not trusted "
ROUTE_TIME = "09:00"


class DemoRider(NamedTuple):
    """A rider worth showing: the eval case that uses them says why, and in which sizes they exist."""
    label: str
    login: str
    case: str
    sizes: Tuple[str, ...]
    note: str


DEMO_RIDERS: Tuple[DemoRider, ...] = (
    DemoRider("Mira Sen", "mira.sen@tamarind.example", "mira-0852-new-sheet-no-marshal", SIZES,
              "The pilot rider: gate 7 is posted at 08:52 but only confirmed at 08:53."),
    DemoRider("Robin Kaur", "robin.kaur.f8a80e2@tamarind.example", "robin-large-0900", ("10000",),
              "Same question as Mira at 09:00, different trip and gate."),
    DemoRider("Anika Bansal", "anika.bansal.7c8961c@tamarind.example", "anika-sheet-and-marshal-disagree",
              ("1000",), "The sheet and the marshal name different gates."),
    DemoRider("Esha Bansal", "esha.bansal.434962b@tamarind.example", "esha-forwarded-rumour-0900",
              ("1000",), "A forwarded message claims a gate; it is not an official source."),
    DemoRider("Vihaan Verma", "vihaan.verma.52e507d@tamarind.example", "vihaan-cancelled-pass",
              ("1000",), "The latest pass is a cancellation."),
    DemoRider("Kiran Nair", "kiran.nair.d6f264a@tamarind.example", "kiran-inactive-staff",
              ("1000",), "The staff member is no longer active."),
    DemoRider("Shift desk", "shift.c0572d9363f1@works.example", "shift-address-ambiguous",
              ("1000",), "A shared address that maps to more than one person."),
    DemoRider("Stranger", "stranger@nowhere.example", "stranger-login", ("1000",),
              "A login that matches nobody."),
)


def parse_at(text: str) -> datetime:
    """HH:MM means that clock time on 2026-12-14 India time; otherwise an ISO time with an offset."""
    try:
        return at_ist(DEMO_DAY, text) if CLOCK.fullmatch(text) else parse_time(text)
    except ValueError:
        raise BadRequest("time must be HH:MM or an ISO time with a UTC offset, got {!r}".format(text)) from None


def clock_of(moment: datetime) -> str:
    return moment.astimezone(IST).strftime("%H:%M")


def _cell(at: datetime, answer: engine.Answer) -> TimelineCell:
    """One time-strip cell: 'none' when the rider has no trip, else the engine's gate state."""
    clock = clock_of(at)
    passage, decision = answer.passage, answer.decision
    if passage is None or passage.ticket.trip is None:
        return TimelineCell(at=clock, state="none", gate=None, sheet_id=None, marshal_id=None)
    if decision is None:
        return TimelineCell(at=clock, state="unknown", gate=None, sheet_id=None, marshal_id=None)
    marshal = decision.marshal
    return TimelineCell(at=clock, state=gate_state_of(answer), gate=decision.gate, sheet_id=decision.sheet.id,
                        marshal_id=None if marshal is None else marshal.id)


def _not_trusted(trace: List[str]) -> List[str]:
    """Each ignored source once, in first-seen order (the agent may check the gate more than once a turn)."""
    return list(dict.fromkeys(line for line in trace if line.startswith(NOT_TRUSTED_PREFIX)))


def _scrubbed(session: Session, rider: Optional[Tuple[str, str]], value: Any) -> Any:
    """A JSON-safe copy of value with every string that quotes a forgotten note scrubbed."""
    if isinstance(value, str):
        return session.clean(value, rider)
    if isinstance(value, dict):
        return {str(key): _scrubbed(session, rider, item) for key, item in value.items()}
    if isinstance(value, (list, tuple, set)):
        return [_scrubbed(session, rider, item) for item in value]
    return value


def _ask_response(reply: agent.Reply, cost_line: str) -> AskResponse:
    return AskResponse(text=reply.text, decision=Decision(**reply.decision), sources=reply.sources,
                       path=reply.path, verified=reply.verified, abstained=reply.abstained,
                       trace=reply.trace, not_trusted=_not_trusted(reply.trace), usage=reply.usage,
                       cost_line=cost_line, trajectory=reply.trajectory, corrections=reply.corrections,
                       context=reply.context, mode=reply.mode, model=reply.model,
                       ledger_head=reply.ledger_head, model_unavailable=reply.model_unavailable,
                       raw=reply.to_json())


@dataclass
class _Chat:
    """One conversation: its engine session and the live model client made for it, if any."""
    session: Session
    lock: threading.Lock = field(default_factory=threading.Lock)
    live_client: Optional[ModelClient] = None


class ChiefService:
    """Everything the HTTP layer needs, built over one set of settings."""

    def __init__(self, settings: Settings,
                 client_factory: Optional[Callable[[], Optional[ModelClient]]] = None) -> None:
        """client_factory (tests) supplies the model client instead of a live Gemini one."""
        self._settings = settings
        self._client_factory = client_factory
        self._memories: Dict[str, Memory] = {}
        os.environ["MIRA_DATA"] = str(settings.MIRA_DATA)  # the engine's eval runner reads this variable
        self._stores: Dict[str, Store] = {}
        self._questions: Dict[str, Dict[str, engine.Question]] = {}
        self._evals: Optional[EvalsResponse] = None
        self._load_lock = threading.RLock()
        self._turn_log: Optional[TurnLog] = (TurnLog(settings.CHIEF_LOG_DIR / "turns.jsonl")
                                             if settings.CHIEF_LOG_TURNS else None)
        self._chats: SessionPool[_Chat] = SessionPool(MAX_SESSIONS, self._new_chat)

    # ---- data ----------------------------------------------------------------------------

    def sizes(self) -> List[str]:
        return [size for size in SIZES if self._folder(size).is_dir()]

    def _folder(self, size: str) -> Path:
        return self._settings.MIRA_DATA / size / "shuttle"

    def _checked(self, size: str) -> str:
        if size not in self.sizes():
            raise BadRequest("size must be one of {}, got {!r}".format(self.sizes(), size))
        return size

    def _store(self, size: str) -> Store:
        with self._load_lock:
            if size not in self._stores:
                self._stores[size] = load_store(self._folder(size))
            return self._stores[size]

    def _question_index(self, size: str) -> Dict[str, engine.Question]:
        with self._load_lock:
            if size not in self._questions:
                self._questions[size] = {q.id: q for q in questions_of(self._folder(size))}
            return self._questions[size]

    def _answer(self, size: str, login: str, at: datetime) -> engine.Answer:
        question = engine.Question("console", ORG, login.lower(), at, ist_day(at))
        return engine.answer(self._store(size), question)

    # ---- simple reads --------------------------------------------------------------------

    def _configured(self) -> bool:
        return bool(self._settings.GEMINI_API_KEY) or self._client_factory is not None

    def model_info(self) -> ModelInfo:
        name = self._settings.GEMINI_MODEL or DEFAULT_MODEL
        return ModelInfo(configured=self._configured(), name=name)

    def base_memory(self, size: str) -> Memory:
        """The memory built from a whole store, once per size (about 2.7 s at 10k); chats fork it."""
        with self._load_lock:
            if size not in self._memories:
                self._memories[size] = Memory.from_store(self._store(size))
            return self._memories[size]

    def preload(self, sizes: Tuple[str, ...] = SIZES) -> None:
        """Load each store and build its base memory, so the first request does not pay for it."""
        for size in sizes:
            if size in self.sizes():
                self.base_memory(size)

    def start_preload(self) -> threading.Thread:
        thread = threading.Thread(target=self.preload, name="preload", daemon=True)
        thread.start()
        return thread

    def riders(self, size: str) -> List[Rider]:
        size = self._checked(size)
        at = at_ist(DEMO_DAY, ROUTE_TIME)
        riders = []
        for rider in (r for r in DEMO_RIDERS if size in r.sizes):
            decision = self._answer(size, rider.login, at).decision
            riders.append(Rider(label=rider.label, login=rider.login, note=rider.note, case=rider.case,
                                route=None if decision is None else decision.sheet.route))
        return riders

    def timeline(self, size: str, login: str, start: str, end: str) -> List[TimelineCell]:
        size, first, last = self._checked(size), parse_at(start), parse_at(end)
        count = int((last - first) / timedelta(minutes=1)) + 1
        if count < 1 or count > MAX_TIMELINE_CELLS:
            raise BadRequest("the range must run forward and cover at most {} minutes".format(MAX_TIMELINE_CELLS))
        moments = [first + timedelta(minutes=step) for step in range(count)]
        return [_cell(moment, self._answer(size, login, moment)) for moment in moments]

    def explain(self, question_id: str, size: str) -> ExplainResponse:
        size = self._checked(size)
        question = self._question_index(size).get(question_id)
        if question is None:
            raise NotFound("no question {} in the {} data".format(question_id, size))
        evidence = engine.answer(self._store(size), question)
        row = evidence.to_row()
        return ExplainResponse(row=row, text=render(row, evidence))

    def evals(self) -> EvalsResponse:
        with self._load_lock:
            if self._evals is None:
                self._evals = self._run_evals()
            return self._evals

    @staticmethod
    def _run_evals() -> EvalsResponse:
        cases = run_evals.load_cases()
        report = run_evals.run_all(cases, live=False)
        rows = [EvalCase(id=case["id"], login=case["login"], at=case["at"], text=case["text"],
                         path=outcome.reply.path, gate=outcome.reply.decision["gate"],
                         abstained=outcome.reply.abstained, verified=outcome.reply.verified,
                         mode=outcome.mode, passed=outcome.passed, failures=outcome.failures)
                for case, outcome in zip(cases, report.outcomes)]
        return EvalsResponse(cases=rows, summary=[line for line in run_evals.summary(report) if line])

    # ---- chat ----------------------------------------------------------------------------

    def ask(self, request: AskRequest) -> AskResponse:
        chat = self._chats.get(request.session_id, self._checked(request.size))
        mode = "rules" if request.offline else (request.mode or ("ai" if self._configured() else "rules"))
        reply, cost_line, _ = self._converse(chat, request.login, request.at, request.text, mode,
                                             request.session_id, request.size)
        return _ask_response(reply, cost_line)

    def memory(self, session_id: str, size: str, login: str, at_text: str) -> MemorySnapshot:
        """The rider's memory in this session as of a moment: facts, episodes, history, tombstones, ledger."""
        known_by = parse_at(at_text)
        chat = self._chats.get(session_id, self._checked(size))
        with chat.lock:
            who = call_tool(ToolContext(chat.session, ORG, login, known_by), "whoami", {})
            if who.get("unknown"):
                check = chat.session.memory.ledger.verify()
                return MemorySnapshot(facts=[], episodes=[], history=[], tombstones=[], procedures=[],
                                      ledger=LedgerStatus(ok=check["ok"], length=check["length"], head=check["head"]))
            return MemorySnapshot(**chat.session.memory.snapshot(ORG, who["staff"], known_by))

    def ledger_verify(self, session_id: str, size: str) -> LedgerStatus:
        chat = self._chats.get(session_id, self._checked(size))
        with chat.lock:
            check = chat.session.memory.ledger.verify()
        return LedgerStatus(ok=check["ok"], length=check["length"], head=check["head"])

    def forget(self, request: ForgetRequest) -> ForgetResponse:
        """Ask Chief to forget the note (the agent's own rule path) and read the receipt it produced."""
        chat = self._chats.get(request.session_id, self._checked(request.size))
        reply, _, emitted = self._converse(chat, request.login, request.at, FORGET_TEXT, "rules",
                                            request.session_id, request.size)
        receipt = self._receipt(chat.session, emitted)
        return ForgetResponse(forgotten=receipt is not None, text=reply.text, receipt=receipt)

    def turn_log_enabled(self) -> bool:
        return self._turn_log is not None

    def turns(self, session_id: str) -> List[Dict[str, Any]]:
        """The logged turns of a session (none when logging is off)."""
        return [] if self._turn_log is None else self._turn_log.turns(session_id)

    def reset(self, session_id: str) -> None:
        self._chats.drop(session_id)

    def _new_chat(self, size: str) -> _Chat:
        chat = _Chat(Session(self._store(size), self.base_memory(size).fork()))
        if self._turn_log is not None:
            chat.session.on_forget.append(self._turn_log.purge)
        return chat

    def _converse(self, chat: _Chat, login: str, at_text: str, text: str, mode: str,
                  session_id: str, size: str) -> Tuple[agent.Reply, str, List[Emission]]:
        at = parse_at(at_text)
        with chat.lock:
            client = None if mode == "rules" else self._client(chat)
            before = len(chat.session.log)
            reply = agent.ask(chat.session.store, ORG, login, at, text, client, chat.session, mode)
            cost_line = chief.cost_line(chat.session, client)
            if self._turn_log is not None:
                self._log_turn(chat.session, session_id, size, login, at, text, reply, cost_line)
            return reply, cost_line, chat.session.log[before:]

    def _log_turn(self, session: Session, session_id: str, size: str, login: str, at: datetime, text: str,
                  reply: agent.Reply, cost_line: str) -> None:
        """Append this turn to the log, every string scrubbed of notes the rider has forgotten."""
        who = call_tool(ToolContext(session, ORG, login, at), "whoami", {})
        rider = None if who.get("unknown") else (ORG, who["staff"])
        entry = {"logged_at": datetime.now(timezone.utc).isoformat(), "session_id": session_id, "size": size,
                 "login": login, "rider": rider, "at": format_ist_minute(at), "mode": reply.mode,
                 "model": reply.model, "question": text, "reply": reply.text, "decision": reply.decision,
                 "path": reply.path, "verified": reply.verified, "abstained": reply.abstained,
                 "corrections": reply.corrections, "trajectory": reply.trajectory, "usage": reply.usage,
                 "cost_line": cost_line}
        self._turn_log.append(_scrubbed(session, rider, entry))

    def _client(self, chat: _Chat) -> Optional[ModelClient]:
        """The chat's model client (injected, or a cached Gemini one), or None when no model is set up."""
        if self._client_factory is not None:
            return self._client_factory()
        key = self._settings.GEMINI_API_KEY
        if not key:
            return None
        if chat.live_client is None:
            live = GeminiClient(key, self._settings.GEMINI_MODEL or DEFAULT_MODEL)
            chat.live_client = CachedClient(live, chief.CACHE_PATH, live.model)
            chat.session.on_forget.append(chat.live_client.purge)
        return chat.live_client

    @staticmethod
    def _receipt(session: Session, emitted: List[Emission]) -> Optional[Receipt]:
        """The deletion receipt of the forget this turn performed, read back from memory's tombstone."""
        for emission in emitted:
            name, _, payload = emission.text.partition(" ")
            if emission.kind == "tool_result" and name == "forget_my_note":
                note_id = json.loads(payload).get("forgotten")
                tombstone = None if note_id is None else session.memory.deletion_receipt(note_id)
                if tombstone is not None:
                    return Receipt(id=tombstone.id, hash=tombstone.sha256,
                                   at=format_ist_minute(tombstone.forgotten_at))
        return None


@lru_cache
def get_service() -> ChiefService:
    return ChiefService(get_settings())
