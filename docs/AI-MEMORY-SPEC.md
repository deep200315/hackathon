# AI mode + Chief's memory v2 — spec

Two goals:
1. **AI mode.** Gemini is the agent: it reads every question, decides which tools to call (including memory tools),
   and drafts the reply. The deterministic verifier still checks every reply before the rider sees it.
   "Rules only" stays available as a toggle and remains the path for scored output (`solve.py` never changes).
2. **Memory v2.** Memory goes from "a time-filtered fact store" (everyone can build that) to a memory that
   **remembers what it told you, notices when that stops being true, and corrects itself** — with a
   tamper-evident ledger and an explicit context budget.

Plus UI: a raw-JSON dropdown and an agent-trajectory dropdown (collapsed by default, expandable, and openable in a modal).

Hard rules (unchanged): no new gate/identity/passage rules outside `engine/mira/engine.py`; scored outputs
byte-identical; all existing tests stay green; future events, other orgs and forgotten notes never reach output,
trace, trajectory, JSON, prompt or UI; the Gemini key is never printed, logged, returned or written.

Ideas borrowed, credited in the README:
CoALA (episodic / semantic / procedural memory for language agents), bitemporal databases (valid time vs transaction
time — already built), Graphiti/Zep (facts that get *invalidated* by newer facts rather than deleted), MemGPT
(explicit context paging into a fixed window), Certificate Transparency (append-only hash-chained log).

---

## Part A — engine (`engine/mira/`)

### A1. Three memory stores (`memory.py`, new `episodes.py`, `ledger.py`)
- **Semantic** — the existing two-clock `Fact` store. Unchanged behaviour.
- **Episodic** (`episodes.py`) — every reply Chief gives is recorded as an `Episode`:
  `{id, org, staff, asked_at (t), as_of, question_text_hash, claim: {kind: "gate"|"no_gate"|"note"|"no_note", gate, route}, depends_on: [fact ids], status: "current"|"stale"|"corrected", superseded_by: fact id | None}`.
  Only the rider's own episodes are visible to them. Episodes store the question as a hash plus the claim, never raw note text.
- **Procedural** — the router table + verifier rules, exposed read-only via `memory.procedures()` (names + one-line descriptions) so the UI can show "how Chief decides". No learning.

### A2. Supersession chains (Graphiti-style invalidation)
For each dispatch subject (org, trip, day) and kind, link facts into a chain ordered by the engine's own ranking:
`fact.supersedes = previous best id`. Expose `memory.history(org, trip, day, known_by)` →
ordered list of `{at, kind, id, gate, revision, trust, valid_from, valid_to, superseded_by}` **visible at known_by only**.
This answers "why did my gate change?" from records, e.g. "sheet rev 5 (08:52) replaced rev 4 (Gate 4); marshal rev 4 expired at 08:52; marshal rev 5 confirmed Gate 7 at 08:53".

### A3. Self-correcting memory (the headline feature)
On every new question from a rider at time `t`, before answering:
1. Re-check each of the rider's `current` episodes whose `as_of` was "now" when asked (past-time questions are history and never go stale):
   recompute what the engine says **at t** for the same kind of claim.
2. If it differs, mark the episode `stale`, set `superseded_by` to the fact that changed it (from A2), and attach a notice to the reply:
   `{kind, episode_id, was, now, because, fact_id}`.
   - `kind: "correction"` when something Chief stated as confirmed is no longer true (told Gate 4 at 08:43; at 08:52 the gate is not confirmed).
   - `kind: "update"` when Chief said "not confirmed" and now there is a confirmed gate (08:52 → 08:53 Gate 7).
   Example: `{kind: "correction", was: "Gate 4 at 08:43", now: "not confirmed", because: "sheet rev 5 posted 08:52", fact_id: "xbc3fdffec541"}`.
3. The reply text is prefixed with one sentence: "Heads up: at 08:43 I told you Gate 4. That changed at 08:52 (new transport sheet)."
   (for an update: "Update: Gate 7 is now confirmed.") Then the normal answer. Once shown, the episode becomes `corrected`.
4. Corrections are computed by the engine (rules), never by the model; in AI mode they are passed to the model as data and the
   verifier checks the final text still contains the correction sentence (or the safe fallback adds it).
Forgetting: a forget also marks note episodes stale without ever re-showing the note text.

### A4. Hash-chained ledger (`ledger.py`)
Every memory write (ingest, episode, forget, correction) appends `{seq, kind, ref_id, at, prev_hash, hash}` where
`hash = sha256(prev_hash + canonical_json(entry_without_hash))`. Entries never contain note text (ids/hashes only).
`ledger.verify()` recomputes the chain → `{ok, length, head}`; a test tampers with one entry and verify fails at that seq.
Deletion receipts gain `ledger_seq` and `ledger_head`, so a receipt proves *when* the forget happened in the log.

### A5. Context budget (MemGPT-style paging) for AI mode
`memory.pack_context(rider, t, budget_tokens=600)` → the facts the model may see this turn, chosen by priority:
identity → current ticket → gate state + history (latest first) → open corrections → note (if visible) → recent episodes.
Token cost = `ceil(len(canonical_json(item))/4)` (documented estimate). Return `{packed: [...], dropped: [...ids], used, budget}`.
In AI mode the packed context is sent with the first user message; tools remain available for anything else.

### A6. New memory tools for the model (`tools.py`)
`recall_my_history()` → the rider's own episodes (claims + status, no raw text);
`why_did_it_change(as_of?)` → A2 history for the rider's trip; `memory_receipt()` → last deletion receipt if any.
Model tool allow-list becomes: `my_ticket, gate_status, my_note, recall_my_history, why_did_it_change`.
`forget_my_note` stays rule-only (an injected prompt must not trigger deletion). `whoami` stays rule-run first.

### A7. AI mode in the agent (`agent.py`)
`ask(..., mode="auto"|"ai"|"rules")`. `auto` = today's behaviour. `ai` = every question except forget requests and unknown riders
goes to the model path with the packed context; `rules` = never call the model. No key in `ai` mode → rules answer plus a
`model_unavailable` flag (never crash). Raise `MAX_TOOL_ROUNDS` to 5.
System prompt additions: use corrections when given; prefer `why_did_it_change` for "why"; keep the JSON output contract
(prose still accepted via the existing prose-draft path).

### A8. Structured trajectory (`agent.py`)
Alongside the string trace, return `trajectory: List[Step]`, each
`{n, kind, title, detail (JSON-safe dict), started_ms, duration_ms, tokens?: {in, out}, cached?: bool}` with kinds:
`identity, route, memory_pack, correction_check, tool_call, tool_result, model_call, model_draft, verify, fallback, ledger, final`.
`detail` holds exact args/results (ids, gate numbers, states) — already privacy-filtered by the session's emit choke point.
Everything in the trajectory goes through `session.emit` (or an equivalent audited path) so the leak audit covers it.
`Reply` gains: `trajectory, corrections, context (pack summary), mode, model (name|None), ledger_head`.

### Engine tests (TDD, `engine/tests/test_agent_memory_v2.py` etc.)
Literal expectations: Mira asks 08:43 (Gate 4) then 08:52 → one correction citing sheet `xbc3fdffec541`, text prefix present;
asking again at 08:52 → no duplicate correction; 08:53 → one notice of kind "update" (now Gate 7). History for Mira at 08:53 lists
rev 4→rev 5 chain and the expired marshal. Ledger verifies; tamper breaks at the right seq; receipts carry seq/head.
Pack respects budget and priority; dropped ids reported. AI mode with ScriptedClient: model calls `why_did_it_change` then answers;
verifier still overrides a wrong gate; a model that omits the correction gets it added. Trajectory kinds in order, durations ≥ 0,
no forgotten text / future ids anywhere in `json.dumps(reply)`. `solve.py` outputs unchanged.

---

## Part B — backend + frontend

### Backend
- `/api/ask` body gains `mode: "ai"|"rules"|"auto"` (default `"ai"` when a key is configured, else `"rules"`) and returns the new
  Reply fields (`trajectory, corrections, context, mode, model, ledger_head`) plus `raw` = the full JSON-safe reply.
- `/api/memory?session_id&size&login&at` → the rider's memory snapshot: semantic facts visible now (id, kind, trust, valid_from,
  valid_to, known_at, supersedes), episodes, history chain, tombstones (no text), ledger `{length, head, ok}`.
- `/api/ledger/verify?session_id&size` → `{ok, length, head}`.
- Key: read `GEMINI_API_KEY` from env or `backend/.env` (gitignored). `/health` says `model.configured` true/false only.
- Tests: mode switch, trajectory shape, corrections across two asks in one session, memory snapshot has no forgotten text.
  Model calls in tests use the engine's ScriptedClient injected through the service (no network).

### Frontend
- **Mode toggle** in the control panel: "AI agent" / "Rules only" pill switch; disabled AI with a tooltip when the model is not configured.
  Header shows `Model: gemini-2.5-flash-lite` or `offline`.
- **Reply card** additions (all collapsed by default, native `<details>` or accessible disclosure, keyboard friendly):
  1. **Correction banner** (amber) when `corrections` is non-empty: "Heads up: …" with the fact id chip.
  2. **"Agent trajectory"** disclosure: vertical timeline of steps — icon per kind, title, duration, tokens; each step expands to show
     its `detail` as pretty JSON. Summary line when closed: "7 steps · 2 model calls · 1,240 tokens · 1.6 s · verified".
     An **"Open full view"** button opens a modal (shadcn Dialog — re-add `ui/dialog.tsx`) with the same timeline larger,
     plus the packed context (what entered the model's window, used/budget bar, dropped ids).
  3. **"Raw JSON"** disclosure: syntax-highlighted pretty JSON of `raw` with a Copy button.
- **Memory panel** (new tab or side drawer "Memory"): three columns — Semantic (facts with two-clock times + trust badge +
  supersession arrows), Episodic (what Chief told you, status current/stale/corrected), Ledger (length, head hash, ✓ verified,
  tombstones with receipt). Refreshes after each ask.
- Keep the design guide (teal, pills, hairline shadows). No new dependencies except what shadcn Dialog needs.
- Demo default: AI mode on when configured.

### Done means
1. Engine: all tests green (old + new); `solve.py` outputs byte-identical; offline evals 28/28 plus new memory-v2 eval cases pass.
2. Backend tests green; frontend lint + build clean.
3. Browser walk-through (rules mode, offline): Mira 08:43 → Gate 4; 08:52 → correction banner + "still checking"; 08:53 → update to Gate 7;
   trajectory dropdown opens, modal opens, Raw JSON shows and copies; Memory panel shows the rev 4 → rev 5 chain, the episode statuses
   and a verified ledger; forget → tombstone + receipt with ledger seq.
4. AI mode path proven with ScriptedClient in tests; live Gemini left for the user to run (key in their env or backend/.env).
