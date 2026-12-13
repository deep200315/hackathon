const API_URL = (process.env.NEXT_PUBLIC_API_URL || "http://localhost:8000").replace(/\/$/, "");

export const START_BACKEND_COMMAND =
  "cd backend && .venv/bin/uvicorn app.main:app --port 8000";

export type Size = "1000" | "10000";
export type GateState = "confirmed" | "unconfirmed" | "conflicting" | "unknown" | "none";

export class ApiError extends Error {
  status: number;
  constructor(message: string, status: number) {
    super(message);
    this.name = "ApiError";
    this.status = status;
  }
}

export interface Health {
  status: "ok";
  version: string;
  sizes: Size[];
  model: { configured: boolean; name: string };
  turn_log: boolean;
  renewal_sizes: Size[];
}

export interface TurnsResponse {
  enabled: boolean;
  turns: Record<string, unknown>[];
}

export interface Rider {
  label: string;
  login: string;
  route: string | null;
  note: string;
  case: string;
}

export interface AskBody {
  session_id: string;
  size: Size;
  login: string;
  at: string;
  text: string;
  offline?: boolean;
  mode?: Mode;
}

export type Mode = "ai" | "rules";

export type StepKind =
  | "identity"
  | "route"
  | "correction_check"
  | "memory_pack"
  | "tool_call"
  | "tool_result"
  | "model_call"
  | "model_draft"
  | "verify"
  | "fallback"
  | "firewall"
  | "outbox"
  | "ledger"
  | "final";

export interface TrajectoryStep {
  n: number;
  kind: StepKind;
  title: string;
  detail: Record<string, unknown>;
  started_ms: number;
  duration_ms: number;
  tokens?: { in: number; out: number };
  cached?: boolean;
}

export interface Correction {
  kind: "correction" | "update";
  episode_id: string;
  was: string;
  now: string;
  because: string;
  fact_id: string;
  text: string;
}

export interface ContextPack {
  used: number;
  budget: number;
  dropped: string[];
  /** Mira packs token counts; the Renewal agent packs the text itself. */
  packed: { id: string; kind: string; tokens?: number; text?: string }[];
}

export interface AskResponse {
  text: string;
  decision: { gate: number | null; route: string | null; state: string };
  sources: string[];
  path: "rule" | "model";
  verified: boolean;
  abstained: boolean;
  trace: string[];
  not_trusted: string[];
  usage: Record<string, number>;
  cost_line: string;
  trajectory: TrajectoryStep[];
  corrections: Correction[];
  context: ContextPack;
  mode: "auto" | Mode;
  model: string | null;
  ledger_head: string;
  model_unavailable: boolean;
  raw: Record<string, unknown>;
}

export interface MemoryFact {
  id: string;
  kind: string;
  trust: string;
  label: string;
  valid_from: string;
  valid_to: string | null;
  known_at: string;
  supersedes: string | null;
}

export interface MemoryEpisode {
  id: string;
  asked_at: string;
  as_of: string;
  claim: { kind: string; gate: number | null; route: string | null };
  depends_on: string[];
  status: "current" | "stale" | "corrected";
  superseded_by: string | null;
}

export interface Tombstone {
  id: string;
  forgotten_at: string;
  receipt: string;
  ledger_seq: number;
  ledger_head: string;
}

export interface MemorySnapshot {
  facts: MemoryFact[];
  episodes: MemoryEpisode[];
  history: Record<string, unknown>[];
  tombstones: Tombstone[];
  ledger: { ok: boolean; length: number; head: string };
  procedures: { name: string; kind: string; description: string }[];
}

export interface ForgetBody {
  session_id: string;
  size: Size;
  login: string;
  at: string;
}

export interface ForgetResponse {
  forgotten: boolean;
  text: string;
  receipt: { id: string; hash: string; at: string } | null;
}

export interface TimelineCell {
  at: string;
  state: GateState;
  gate: number | null;
  sheet_id: string | null;
  marshal_id: string | null;
}

export interface EvalCase {
  id: string;
  login: string;
  at: string;
  text: string;
  path: string;
  gate: number | null;
  abstained: boolean;
  verified: boolean;
  mode: string;
  passed: boolean;
  failures: string[];
}

export interface EvalsReport {
  cases: EvalCase[];
  summary: string[];
}

// ---- Renewal ("Leena's desk"): rules only, no model call ------------------------------------

export interface RenewalPerson {
  id: string;
  name: string;
  role: string;
}

export interface RenewalQuestion {
  id: string;
  viewer: RenewalPerson;
  /** HH:MM India time on 2026-12-14. */
  at: string;
  text: string;
}

export interface RenewalCase {
  task: string;
  title: string;
  agreement_title: string;
  room: string;
  owner: RenewalPerson;
  /** HH:MM India time on 2026-12-14. */
  due: string;
  questions: RenewalQuestion[];
}

export type RenewalAction = "request_hold" | "pause_contact" | "review_price" | "escalate" | "closed";
export type FollowupState = "open" | "overdue" | "kept" | "late" | "expired";
export type ReminderPlan = "create" | "keep" | "replace" | "cancel" | "none";

/** The engine's five result groups, exactly as it outputs them. Times are ISO minutes in India time. */
export interface RenewalRow {
  agreement: {
    source: string;
    riders: string[];
    lot: string;
    desk: string;
    cutoff: string;
    original: number;
    current: number;
  } | null;
  price: {
    quote: string;
    letter: string;
    annual: number;
    increase: number;
    bps: number;
    year_one: number;
  } | null;
  approval: {
    instruction: string | null;
    paused: boolean;
    policy: string | null;
    vp: string | null;
    finance: string | null;
    over_limit: boolean;
    cleared: boolean;
  } | null;
  followup: {
    owner: string;
    handoff: string | null;
    due: string;
    state: FollowupState;
    receipt: string | null;
  } | null;
  next: {
    action: RenewalAction;
    reminder: ReminderPlan;
    ring: string | null;
    ledger: string | null;
  } | null;
}

export type RenewalNameKind =
  | "staff"
  | "task"
  | "document"
  | "mail"
  | "chat"
  | "signoff"
  | "policy"
  | "handoff"
  | "reminder";

export interface RenewalName {
  label: string;
  kind: RenewalNameKind;
  /** Staff only. */
  role: string | null;
  /** Sign-off decision, document status, mail delivery, hand-off or reminder status. */
  status: string | null;
}

export interface RenewalAnswer {
  row: RenewalRow;
  authorised: boolean;
  explain: string;
  names: Record<string, RenewalName>;
  viewer: RenewalPerson;
  /** The viewer's own latest access row for the task's room ("none" when there is none). */
  access: { state: string; at: string | null };
}

export interface RenewalCell {
  at: string;
  action: RenewalAction | null;
  followup_state: FollowupState | null;
  owner: string | null;
  over_limit: boolean | null;
  cleared: boolean | null;
  paused: boolean | null;
  receipt: boolean | null;
}

/** A draft Chief prepared for a person to review; nothing is ever sent. */
export interface RenewalDraft {
  kind: string;
  audience: "internal" | "supplier";
  to: string;
  to_label: string;
  sender: string;
  subject: string;
  body: string;
  op: string;
  action: string;
  ring: string | null;
  owner: string | null;
  written_by: string;
  org: string;
  task: string;
  /** The agent's outbound firewall, re-run on this draft (applies to supplier-bound drafts only). */
  firewall: { applies: boolean; ok: boolean; reasons: string[] };
}

/** What the simulated outbox did with a draft. */
export interface RenewalProposal {
  id: string;
  kind: string;
  op: string;
  audience: string;
  to: string;
  created: boolean;
  message: string;
  stamp: string;
}

/** Self-correction: what changed since this viewer's previous answer on the task. */
export interface RenewalNotice {
  since: string;
  episode: string;
  text: string;
  fields: string[];
  sources: string[];
}

export interface RenewalAskBody {
  session_id: string;
  size: Size;
  task: string;
  viewer: string;
  at: string;
  text: string;
  mode?: Mode;
}

export interface RenewalAskResponse {
  text: string;
  decision: RenewalRow;
  lanes: { buses?: string[]; price?: string[] };
  sources: string[];
  path: "rule" | "model";
  intent: string;
  trace: string[];
  usage: Record<string, number>;
  verified: boolean;
  reasons: string[];
  trajectory: TrajectoryStep[];
  notice: RenewalNotice | null;
  drafts: RenewalDraft[];
  proposals: RenewalProposal[];
  /** Empty for a refused viewer. */
  context: ContextPack | Record<string, never>;
  mode: "auto" | Mode;
  model: string | null;
  ledger_head: string;
  model_unavailable: boolean;
  refused: boolean;
  firewall_flags: string[];
  firewall_blocked: string[];
  cost_line: string;
  raw: Record<string, unknown>;
}

async function request<T>(path: string, init?: RequestInit): Promise<T> {
  let response: Response;
  try {
    response = await fetch(`${API_URL}${path}`, {
      ...init,
      headers: { "Content-Type": "application/json", Accept: "application/json" },
    });
  } catch {
    throw new ApiError(`Cannot reach the Chief backend at ${API_URL}.`, 0);
  }
  const body: unknown = await response.json().catch(() => null);
  if (!response.ok) {
    const detail =
      body && typeof body === "object" && "detail" in body && typeof body.detail === "string"
        ? body.detail
        : response.statusText;
    throw new ApiError(detail || `Request failed (${response.status})`, response.status);
  }
  return body as T;
}

const post = <T>(path: string, body: unknown) =>
  request<T>(path, { method: "POST", body: JSON.stringify(body) });

export const getHealth = () => request<Health>("/health");

export const getRiders = (size: Size) => request<Rider[]>(`/api/riders?size=${size}`);

export const ask = (body: AskBody) => post<AskResponse>("/api/ask", body);

export const forget = (body: ForgetBody) => post<ForgetResponse>("/api/forget", body);

export const resetSession = (sessionId: string) =>
  post<{ reset: boolean }>("/api/session/reset", { session_id: sessionId });

export const getTimeline = (size: Size, login: string, from: string, to: string) =>
  request<{ cells: TimelineCell[] }>(
    `/api/timeline?${new URLSearchParams({ size, login, from, to })}`,
  ).then((body) => body.cells);

export const getEvals = () => request<EvalsReport>("/api/evals");

export const getMemory = (sessionId: string, size: Size, login: string, at: string) =>
  request<MemorySnapshot>(
    `/api/memory?${new URLSearchParams({ session_id: sessionId, size, login, at })}`,
  );

export const getTurns = (sessionId: string) =>
  request<TurnsResponse>(`/api/turns?${new URLSearchParams({ session_id: sessionId })}`);

export const getRenewalCases = (size: Size) =>
  request<RenewalCase[]>(`/api/renewal/cases?${new URLSearchParams({ size })}`);

export const getRenewalAnswer = (size: Size, task: string, viewer: string, at: string) =>
  request<RenewalAnswer>(`/api/renewal/answer?${new URLSearchParams({ size, task, viewer, at })}`);

export const getRenewalTimeline = (size: Size, task: string, viewer: string, from: string, to: string) =>
  request<{ cells: RenewalCell[] }>(
    `/api/renewal/timeline?${new URLSearchParams({ size, task, viewer, from, to })}`,
  ).then((body) => body.cells);

export const getRenewalExplain = (size: Size, questionId: string) =>
  request<{ row: RenewalRow; text: string }>(
    `/api/renewal/explain/${encodeURIComponent(questionId)}?${new URLSearchParams({ size })}`,
  );

export const askRenewal = (body: RenewalAskBody) => post<RenewalAskResponse>("/api/renewal/ask", body);

export const resetRenewalSession = (sessionId: string) =>
  post<{ reset: boolean }>("/api/renewal/session/reset", { session_id: sessionId });
