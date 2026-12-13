# Chief for Leena: the agent and memory layer

The deterministic engine (`renew/engine.py`, `renew/rules.py`) is the only source of facts. Chief wraps it so
that a person can ask in plain words. Gemini may understand the question, pick tools and phrase the reply and
drafts. A deterministic verifier checks every reply and every draft before anyone sees it. The model can phrase
the answer. It can never change a number, an owner or an action, and it can never claim the buses are booked.
Python 3.9+, standard library only. Tests and evals never touch the network.

```
question -> access check -> route -> notice (episodes) -> pack -> rules or model+tools -> verify
         -> drafts + firewall -> outbox (simulated) -> episode -> reply      (every step: trajectory + ledger)
```

## Features (one module each)

| # | Module | What it does | Why |
|---|---|---|---|
| 1 | `forensics.py` | Lists every internal mail to a supplier address, marks each one valid or failed, and gives the **first** reason it failed. Checks run in this order: not delivered (draft/bounced) → wrong desk → not `HOLD <exact lot> / ` → sender was neither the owner at that time nor the lead → outside the window. The first valid mail is the receipt. Mail from the future or another org is never read. | Answers Arjun's "check Sent?". At 16:12 there are 6 attempts and each failed for its own reason. |
| 2 | `claims.py` | A fixed rule table over chat texts and the first lines of mails, built from both data sizes. Each claim is recorded as `{record_id, who, said, kind, verdict, because, evidence_ids}`. Verdicts: true, false, misleading, does_not_count, superseded, not_about_this, kept, late, broken, pending. | "Done", "8%", "Approved", "Pause" and "booked" all look like answers but are not. |
| 3 | `commitments.py` | Prospective memory. Builds the responsibility timeline (task owner → accepted handoffs, with proposed handoffs shown as changing nothing). Tracks the task promise, chat promises, the supplier's capacity hold until the cut-off, and the reminder row with the engine's plan. Shows minutes left or overdue. | The README asks who has to do what before five. |
| 4 | `changes.py` | Compares the five groups field by field between t1 and t2. Each change is traced to the record that caused it by leave-one-out: re-answer at t2 with that record hidden (`Hidden` source). If no single record explains a change, it is put down to the clock (a due time or the cut-off passed) or to several records together. At most 60 candidates are tried. | The live test: 16:20 handoff `x130512d1091d` → owner Nisha → the reminder must be replaced. |
| 5 | `lanes.py` | Builds two lanes. **Buses (capacity)**: reserved or not, by whom, the cut-off, the owner and the next step. **Price**: original → current → offer → year one, the real increase against the supplier's claim, internal limits, and who approved which version. | The README requires the two to stay separate. |
| 6 | `drafts.py`, `firewall.py` | Writes drafts for each engine action: a reminder for the owner and a capacity-only `HOLD <lot> / ` draft to the agreement desk, an escalation, a pause note (with no supplier draft), a price review, or an evidence summary plus a reminder cancel. The firewall denies by default: any amount or rate in supplier-bound text is blocked, and the block is named when the value matches an internal figure in any format (`5,800,000`, `58,00,000`, `5800000`, `58 lakh`, `5.8 million`, `6%`, `600 bps`). It also blocks approval words, approvers' names, policy notes and internal addresses. | "Do not share our spending limit with the supplier." |
| 7 | `outbox.py`, `ledger.py` | Proposals are only ever simulated. Each has a key. Replaying a request adds nothing and says "already proposed". Each (org, task, kind) has at most one visible proposal, so there is one reminder per task. Every episode, notice, proposal, supersede and cancel goes to a hash-chained ledger, and `verify()` checks it. | "No one should get a second reminder." |
| 8 | `episodes.py` | Records what Chief told each viewer at each stop (the five groups, never the reply text). If something changed by the next question, a one-line notice built by rules from feature 4 comes first. | Self-correction that never depends on the model. |
| 9 | `scope.py` | The access check runs first. A revoked viewer gets a refusal, and nothing about the task reaches tools, trace, prompt, drafts or the model. Other orgs, other rooms and future records are never read. | The privacy rule in the GUIDE. |
| 10 | `router.py`, `tools.py`, `agent.py`, `verify.py`, `llm.py` | The router sends known intents (brief, secured, price, approval, claims, delivery, owner, changes, draft, unsafe) to the rules, with no model call. Everything else goes to the model in `auto` mode, and everything goes there in `ai` mode except unsafe requests and unauthorised viewers. The 8 model tools are scoped to the viewer, task and time and accept no ids. The verifier checks four things: amounts and rates are engine numbers (or the speaker's own claim, attributed); no booked/secured/reserved without a receipt; the action is `next.action`; cited ids are visible. Model drafts must pass the firewall. If a check fails, the deterministic template is used with `verified=false` and the reasons. | The model may phrase the answer; it cannot change facts. |
| 11 | `chief.py` | CLI for a single question or `--script demo/leena.txt` (the live test from 16:12 to 17:01, the revoked analyst, a trick prompt, and a replay). | Terminal demo. |
| 12 | `evals/` | 32 hand-written cases, each with a `why` citing records. `run_evals.py --offline` runs inside unittest and prints pass/fail, zero-model-call share, cost, latency, firewall and leak counts. | Proof, not anecdotes. |

## Ideas credited

- **CoALA** (Sumers et al., cognitive architectures for language agents) splits memory into working, episodic, semantic and procedural. Here the working memory is the packed context, the episodic memory is `episodes.py`, the semantic memory is the engine over the records, and the procedural memory is the router, the rule table and the verifier.
- **Prospective memory**, from cognitive psychology, means remembering to do something at a future time or event. It is modelled explicitly in `commitments.py`, along with responsibility handover.
- **Bitemporal facts** separate the time a record was written (`at`) from the time it takes effect (`effective`, `access_ends`). Every read is "as known at t", which is why the leave-one-out candidates include records that only became effective in the window.
- **Graphiti / Zep-style supersession** treats newer facts as invalidating older ones instead of deleting them. Claims carry `superseded`; quotes, riders and instructions are replaced, not erased.
- **MemGPT** gives the model an explicit context budget: engine facts are paged into a fixed token budget, and what was dropped is recorded (`memory_pack` step).
- **Certificate Transparency** inspired the append-only hash-chained log: tampering with any entry breaks `verify()` at that position.
- **Data-loss prevention (DLP)** inspired the outbound firewall's deny-by-default rule and the content inspection that names what leaked.

Generic parts are adapted from the Mira agent (`engine/mira/{llm,costs,ledger,trajectory,session,agent,router,
tools,verify}.py`); the renewal package does not import from `engine/`.
