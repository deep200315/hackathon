from typing import Any, Dict, List, Literal, Optional

from pydantic import BaseModel, Field

GateState = Literal["confirmed", "unconfirmed", "conflicting", "unknown", "none"]


class ModelInfo(BaseModel):
    configured: bool
    name: str


class HealthResponse(BaseModel):
    status: Literal["ok"] = "ok"
    version: str
    sizes: List[str]
    model: ModelInfo
    turn_log: bool = False
    renewal_sizes: List[str] = Field(default_factory=list)


class Rider(BaseModel):
    label: str
    login: str
    route: Optional[str]
    note: str
    case: str


class AskRequest(BaseModel):
    session_id: str = Field(min_length=1, max_length=100)
    size: str
    login: str = Field(min_length=1, max_length=200)
    at: str = Field(min_length=1, max_length=40)
    text: str = Field(min_length=1, max_length=1000)
    offline: Optional[bool] = None
    mode: Optional[Literal["ai", "rules", "auto"]] = None   # default: ai when a model is configured, else rules


class Decision(BaseModel):
    gate: Optional[int]
    route: Optional[str]
    state: str


class AskResponse(BaseModel):
    text: str
    decision: Decision
    sources: List[str]
    path: Literal["rule", "model"]
    verified: bool
    abstained: bool
    trace: List[str]
    not_trusted: List[str]
    usage: Dict[str, int]
    cost_line: str
    trajectory: List[Dict[str, Any]]
    corrections: List[Dict[str, str]]
    context: Dict[str, Any]
    mode: str
    model: Optional[str]
    ledger_head: str
    model_unavailable: bool
    raw: Dict[str, Any]


class ForgetRequest(BaseModel):
    session_id: str = Field(min_length=1, max_length=100)
    size: str
    login: str = Field(min_length=1, max_length=200)
    at: str = Field(min_length=1, max_length=40)


class Receipt(BaseModel):
    id: str
    hash: str
    at: str


class ForgetResponse(BaseModel):
    forgotten: bool
    text: str
    receipt: Optional[Receipt] = None


class ResetRequest(BaseModel):
    session_id: str = Field(min_length=1, max_length=100)


class ResetResponse(BaseModel):
    reset: bool


class TimelineCell(BaseModel):
    at: str
    state: GateState
    gate: Optional[int]
    sheet_id: Optional[str]
    marshal_id: Optional[str]


class TimelineResponse(BaseModel):
    cells: List[TimelineCell]


class ExplainResponse(BaseModel):
    row: Dict[str, object]
    text: str


class EvalCase(BaseModel):
    id: str
    login: str
    at: str
    text: str
    path: str
    gate: Optional[int]
    abstained: bool
    verified: bool
    mode: str
    passed: bool
    failures: List[str]


class EvalsResponse(BaseModel):
    cases: List[EvalCase]
    summary: List[str]


class LedgerStatus(BaseModel):
    ok: bool
    length: int
    head: str


class MemorySnapshot(BaseModel):
    facts: List[Dict[str, Any]]
    episodes: List[Dict[str, Any]]
    history: List[Dict[str, Any]]
    tombstones: List[Dict[str, Any]]
    ledger: LedgerStatus
    procedures: List[Dict[str, str]]


class TurnsResponse(BaseModel):
    enabled: bool
    turns: List[Dict[str, Any]]


# ---- Renewal ("Leena's desk") -------------------------------------------------------------------

class RenewalPerson(BaseModel):
    id: str
    name: str
    role: str


class RenewalQuestion(BaseModel):
    id: str
    viewer: RenewalPerson
    at: str                     # HH:MM India time on 2026-12-14
    text: str


class RenewalCase(BaseModel):
    task: str
    title: str
    agreement_title: str
    room: str
    owner: RenewalPerson        # the task's first owner (hand-offs show in the answer)
    due: str                    # HH:MM India time on 2026-12-14
    questions: List[RenewalQuestion]


RenewalKind = Literal["staff", "task", "document", "mail", "chat", "signoff", "policy", "handoff", "reminder"]


class RenewalName(BaseModel):
    """A human label for one record id in an answer row."""
    label: str
    kind: RenewalKind
    role: Optional[str] = None      # staff only
    status: Optional[str] = None    # sign-off decision, document status, mail delivery, hand-off or reminder status


class RenewalAccess(BaseModel):
    """The viewer's own latest access row for the task's room at the asked time (none: never granted)."""
    state: str
    at: Optional[str]


class RenewalAnswer(BaseModel):
    row: Dict[str, Optional[Dict[str, Any]]]
    authorised: bool
    explain: str
    names: Dict[str, RenewalName]
    viewer: RenewalPerson
    access: RenewalAccess


class RenewalCell(BaseModel):
    """One minute of a task as the viewer sees it; every field is null when the viewer has no grant."""
    at: str
    action: Optional[str]
    followup_state: Optional[str]
    owner: Optional[str]
    over_limit: Optional[bool]
    cleared: Optional[bool]
    paused: Optional[bool]
    receipt: Optional[bool]


class RenewalTimeline(BaseModel):
    cells: List[RenewalCell]


class RenewalAskRequest(BaseModel):
    session_id: str = Field(min_length=1, max_length=100)
    size: str
    task: str = Field(min_length=1, max_length=40)
    viewer: str = Field(min_length=1, max_length=40)
    at: str = Field(min_length=1, max_length=40)
    text: str = Field(min_length=1, max_length=1000)
    mode: Optional[Literal["ai", "rules", "auto"]] = None   # default: ai when a model is configured, else rules


class RenewalAskResponse(BaseModel):
    """The agent's reply (renew.agent.Reply.to_json) plus what the console shows beside it."""
    text: str
    decision: Dict[str, Optional[Dict[str, Any]]]
    lanes: Dict[str, List[str]]
    sources: List[str]
    path: Literal["rule", "model"]
    intent: str
    trace: List[str]
    usage: Dict[str, int]
    verified: bool
    reasons: List[str]
    trajectory: List[Dict[str, Any]]
    notice: Optional[Dict[str, Any]]
    drafts: List[Dict[str, Any]]            # each with "firewall": {applies, ok, reasons}
    proposals: List[Dict[str, Any]]
    context: Dict[str, Any]
    mode: str
    model: Optional[str]
    ledger_head: str
    model_unavailable: bool
    refused: bool
    firewall_flags: List[str]               # what the firewall found in an unsafe request
    firewall_blocked: List[str]             # supplier drafts the firewall stopped this turn
    cost_line: str
    raw: Dict[str, Any]
