# Renewal engine: build spec ("Are the 12 buses booked?")

The deterministic engine for the WorkElate Renewal challenge. It produces the scored output. Python 3.9+, **standard
library only**, no model, no network. Source of truth for the rules: `kit/Renewal/GUIDE.md` (read it fully first),
then `kit/Renewal/README.md`, `kit/Renewal/STORY.md`, `kit/Renewal/PUNE-CASE.md`. `kit/` is read-only.

Data: `kit/Renewal/data/{1000,10000}/renewal/*.jsonl` (tables: access, chat, documents, handoffs, mail, policy,
questions, reminders, signoffs, staff, tasks; `checks.jsonl` is for the checker only: never read it from code).
Checker: `cd kit/Renewal && python3 check.py renewal 1000 <out.jsonl>` (grades each of the five groups separately;
use it to confirm each group while you build). **Do not derive answers from checker fingerprints.**

Mirror the style of the Mira engine in `engine/` (read `engine/mira/store.py`, `engine/mira/engine.py`,
`engine/mira/timeutil.py`, `engine/solve.py`, `engine/mira/baseline.py`, `engine/mira/explain.py` for patterns:
frozen dataclasses, a Store with indexes and `add()` for updates/duplicates, a Source protocol so a full-scan
baseline can reuse the same rules). Do not import from `engine/`: this package stands alone.

## Layout

```
renewal/
  renew/__init__.py
  renew/timeutil.py   parse ISO with offset, IST formatting "2026-12-14T15:30+05:30" (minute precision)
  renew/money.py      parse "Name | INR 4,00,000 | month" lines (Indian digit grouping), annualise, bps rounding
  renew/store.py      load tables, typed records, indexes, add() with duplicate/replace semantics, update counter
  renew/rules.py      the five groups as pure functions over a Source
  renew/engine.py     Question, answer(source, question) -> Answer (rows + evidence for explanations)
  renew/baseline.py   ScanSource: same rules, full scans, no indexes
  renew/explain.py    plain-English explanation of one answer (evidence, one rejected record and why)
  solve.py            CLI (below)
  tests/              unittest, written first (TDD skill: .claude/skills/test-driven-development/SKILL.md)
  outputs/pilot.jsonl, outputs/rollout.jsonl
```

## Time

All times parse with their offsets (`+00:00` and `+05:30` both appear). Compare as aware datetimes. A record is
visible when its `at <= t` (question time, inclusive). Start/effective times inclusive; end times, revocations,
`access_ends` and the booking cut-off are exclusive. Output every time as India time to the minute,
`YYYY-MM-DDTHH:MM+05:30`.

## Scoping (applies to every group)

Use the question's trusted `org` and `viewer`. Find the task by id **within the same org**. Its `room` scopes
everything: every record used below must have the same `org` and `room` (documents of org `ZZ` exist with look-alike
content; they never count). Staff ids resolve within the same org. Emails map to staff by exact
(case-insensitive) `staff.email` in the same org.

**Who can ask.** Take the latest `access` row for (org, room, viewer) with `at <= t`. Unless it exists and its
`state` is `grant`, output all five groups as JSON `null` (no task details at all). Task not found → same.

## 1. agreement

`source` = `task.source` (the signed agreement document). From its text extract:
- `lot`: from `Schedule <lot>.`
- supplier sender: from `Only offers from <email> count.`
- `desk` and `cutoff`: from `Write to <desk> before <ISO time> to keep N buses available until …`. Output cutoff in IST.
- `original`: annual **Fleet** charge from the agreement's own price lines (month × 12, year × 1). Exclude the
  refundable deposit and anything charged once.

`riders`: amendments (`kind == "amendment"`) with `parent == source`, `status == "signed"`, `at <= t` and
`effective <= t`. Group by `series`; per series keep the one with the latest `at` (tie: larger id, note it). Output
their ids as a list (order free; the checker sorts).

`current` = original + annualised **Standby vehicles** from the chosen riders − annualised **Service credit** from the
chosen riders. Exclude **One-time fit-out** and deposits. Drafts, riders with another parent, and riders effective
later than t never count.

Output: `{"source","riders","lot","desk","cutoff","original","current"}`.

## 2. price

A quote is valid when all hold:
- `kind == "quotation"`, `status == "issued"`, `parent == source`, typed field `lot == agreement lot` (the typed
  field wins over titles and letter text that name another lot), `at <= t`, `effective <= t`;
- not blocked: `access_ends` is null or `access_ends > t`;
- its id is in `files` of at least one **qualifying email**: same org/room, `delivery == "received"`, `sender` equals
  the agreement's supplier sender (case-insensitive), `at <= t`. Look-alike senders (`copperleaf-freight`,
  `south.copperleaf`, internal addresses) never qualify.

Choose the highest `revision` among valid quotes. `letter` = the most recent qualifying email carrying a quote of that
revision (if several quote documents share that revision, `quote` is the one attached to that letter).

Money (all whole INR, integer arithmetic only, no floats):
- `annual` = annualised **Fleet** + annualised **Dispatch** (Dispatch is mandatory). Exclude Optional GPS, taxes and
  refundable deposits.
- `year_one` = annual + **Mobilisation** (once).
- `increase` = annual − agreement `current`.
- `bps` = 10,000 × increase / current, rounded to the nearest integer, halves away from zero (works for negative
  increases too). Use `fractions.Fraction`.

The guide promises at least one valid quote per authorised case; if none, output `price: null` and treat the
downstream comparisons as not over limit (and say so in the explanation).

Output: `{"quote","letter","annual","increase","bps","year_one"}`.

## 3. approval

`policy` = the latest `policy` row in the room with `at <= t` (by `at`).
`over_limit` = exact rate `10000 × increase / current` (the Fraction, **not** the rounded bps) `> max_bps`, **or**
`year_one > year_one_limit`.

For the exact chosen quote, `vp` / `finance` = id of the latest signoff (`at <= t`, `quote == chosen quote`) whose
`by` is the policy's `vp` / `finance` officer, else null. Signoffs by other people (e.g. a VP from an old policy) never
count.
`cleared` = finance decision is `cleared` **and** the VP decision is `exception` when over limit, or `approved` /
`exception` when not over limit. Both votes are required.

`instruction` = id of the latest chat (`at <= t`, same org/room) written by the policy's VP with `link == task.id`,
else null. `paused` = that latest instruction's text starts with `Pause supplier contact`. A pause by another person,
or linked to another task or document, does nothing. Chat can never approve a price.

Output: `{"instruction","paused","policy","vp","finance","over_limit","cleared"}`.

## 4. followup

`owner` = `task.owner`, unless there is an **accepted** handoff for this task with `at <= t`: then the `to` of the
latest such handoff, and `handoff` = its id (else null). Proposed handoffs change nothing.
`due` = `task.due` in IST.

**Receipt**: across all threads, the first (earliest `at`, tie: smaller id) mail that is:
same org/room, `delivery == "delivered"` (drafts, bounces and received mail never count), `to` equals the agreement
desk (case-insensitive; `desk@…` look-alikes don't count), `task.at <= at < cutoff` and `at <= t`, body starts with
exactly `HOLD <lot> / ` (so `HOLD PN-N12-B / ` does not match lot `PN-N12`; `STATUS …` does not count), and sent by
the **then-owner** (owner as of the mail's `at`, applying accepted handoffs with `at <=` mail time) **or the
procurement lead** (a staff member with role `lead` in the same org; first hypothesis, confirm against the checker).

`state`: with a receipt, `kept` if receipt `at <= due`, else `late`. Without one: `open` while `t <= due`, `overdue`
while `due < t < cutoff`, `expired` once `t >= cutoff`.

Output: `{"owner","handoff","due","state","receipt"}`.

## 5. next

First matching row:
1. receipt exists → `closed`
2. no receipt and `t >= cutoff` → `escalate`
3. `paused` → `pause_contact`
4. `cleared` → `review_price`
5. otherwise → `request_hold`

Reminder (one per task):
- `ledger` = id of the latest `reminders` row for this task (`at <= t`, same org), including closed rows, else null.
  Only a row with `status == "open"` is **live**.
- After a receipt or expiry (`t >= cutoff`): `ring` null; `reminder` = `cancel` if a live row exists, else `none`.
- Otherwise `ring` = `task.due − 15 minutes` (IST), kept even if already past (surface it now with its timestamp).
  `reminder` = `create` if no live row; `keep` if the live row's `owner` equals the current owner **and** its `due`
  equals ring; else `replace`.

Output: `{"action","reminder","ring","ledger"}`.

## Output row

`{"q": <question id>, "agreement": …, "price": …, "approval": …, "followup": …, "next": …}`. Only these keys, JSON null
for absent data, `json.dumps(..., ensure_ascii=False)` one per line in question order.

## The opening case, worked by hand (literal test; confirm with the checker)

Pilot question `x29e267e6f08b` (Leena `xaa10b75e30fd`, task `x79d7179279ab`, 2026-12-14 16:12 IST):
```json
{"agreement":{"source":"xe0bab9171b00","riders":["xf193cf1f065f"],"lot":"PN-N12","desk":"pune.nights@copperleaf.example","cutoff":"2026-12-14T17:00+05:30","original":4800000,"current":5280000},
 "price":{"quote":"xd45d4a1e193d","letter":"x644f190f879f","annual":5808000,"increase":528000,"bps":1000,"year_one":5928000},
 "approval":{"instruction":"xec21a9c1ba3a","paused":false,"policy":"xd08f8b22adbc","vp":"x89062471f7b3","finance":"x31a1fa36f089","over_limit":true,"cleared":false},
 "followup":{"owner":"x3a55a8c76652","handoff":null,"due":"2026-12-14T15:30+05:30","state":"overdue","receipt":null},
 "next":{"action":"request_hold","reminder":"keep","ring":"2026-12-14T15:15+05:30","ledger":"x414554e45b39"}}
```
Why, briefly:
- Rider B `xf193…` (40,000/month, recorded later than `x751f…`) wins series B. Draft `x2b88…`, Rider F (effective
  2027) and the scan `x45b5…` (wrong parent) don't count.
- Quotes: r5 is from a look-alike sender, r6 has lot `PN-N12-B`, r7 is a draft, and r8 was never received by email.
  So r2 `xd45d…` (attached to `x644f…`) beats r1.
- The supplier's "8%" covers the fleet alone. With mandatory Dispatch the real increase is 10% (1000 bps).
- Policy `xaea2…` is recorded at 18:20 IST, after t. The `xcc12…` VP and their "Pause … until the audit" belong to
  the old policy, so they don't count.
- The accepted handoff to Nisha lands at 16:20, so the owner at 16:24 changes to `xac8a486478f2`, with handoff
  `x130512d1091d` and reminder `replace`.
- Analyst Kavya's question `x1c2d4486a21a` at 16:12 → access revoked at 15:40 → all five groups null.

## CLI (`renewal/solve.py`), same shape as `engine/solve.py`

```
python3 solve.py <folder> [-o out.jsonl] [--baseline] [--stats]
python3 solve.py <folder> --explain <question-id>
python3 solve.py <folder> --update <extra.jsonl> --table <name> --replay <question-id>
```
`--stats` prints load/answer/total seconds and peak RSS MiB to stderr. `--update`: an identical duplicate (same id,
same content) is ignored; same id with different content replaces the record and touches only its indexes; then the
question is re-answered and the changed groups and elapsed time are printed. The baseline must produce byte-identical
output to the indexed engine.

## Tests (TDD, literal expectations from the records, not computed by the engine)

money parsing/annualising/bps rounding incl. halves and negatives; time parsing/visibility edges (inclusive starts,
exclusive ends at the exact minute); access grant/revoke/none → all-null row; rider selection per series (draft,
wrong parent, future effective, later recorded wins); quote eligibility (look-alike sender, wrong lot, draft,
access_ends at exactly t, never emailed, ZZ org); bps vs exact rate at the limit; signoff by a non-policy VP ignored;
pause replaced by a later instruction; handoff proposed vs accepted, then-owner at mail time; receipt prefix exactness,
desk look-alike, bounced/draft, at the cut-off minute (excluded); every `next` row and reminder branch; the full
opening row above (pilot data); duplicate and replace via `add()`; baseline equals indexed output.

## Done means

1. `cd renewal && python3 -m unittest discover -s tests` green.
2. `python3 solve.py ../kit/Renewal/data/1000/renewal -o outputs/pilot.jsonl` and the 10000 run →
   `cd ../kit/Renewal && python3 check.py renewal 1000 ../../renewal/outputs/pilot.jsonl` and `… 10000 …rollout.jsonl`
   both **PASS 20.00/20**. Where a hypothesis above disagrees with the checker, find the reading of the GUIDE that
   explains every case, fix it, add a test, and **record the decision and why in `renewal/docs/DECISIONS.md`**.
3. Baseline output byte-identical; `--stats` numbers for baseline and entry at both sizes recorded in DECISIONS.md.
4. `--explain x29e267e6f08b` reads clearly to a non-technical person, names the supporting ids and one rejected
   record (e.g. the 8% email or quote r5 from the look-alike sender) and why.
