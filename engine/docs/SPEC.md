# Mira engine — build spec

Goal: a deterministic, standard-library-only Python 3.9+ program that answers every question in
`data/<size>/shuttle/questions.jsonl` and scores 20/20 on `check.py` at both sizes, fast, with
**zero** network/API calls on the scoring path.

Authoritative rules: `GUIDE.md` (read it fully). This spec pins down how we read it and
what we already learned from the data. Where the spec and GUIDE disagree, GUIDE wins — report it.

## Layout (all under `Mira/`)

```
solve.py                 CLI entry point (one command for any data folder)
mira/__init__.py
mira/timeutil.py         parse ISO with offsets -> aware datetime; format IST minute
mira/store.py            load jsonl, de-duplicate by record id, build indexes
mira/engine.py           identity, passage, decision, note, answer()
mira/explain.py          plain-English explanation of one answer (template; no network)
mira/baseline.py         naive full-scan implementation of the same rules (for perf comparison)
tests/test_*.py          unittest (stdlib) — run with `python3 -m unittest discover -s tests`
```

Do not modify `check.py`, `starter.py`, or anything in `data/`. Never read `checks.jsonl`
except through running `check.py`.

## CLI

```
python3 solve.py <folder>                       # writes JSON Lines answers to stdout
python3 solve.py <folder> -o pilot.jsonl        # or to a file
python3 solve.py <folder> --explain <qid>       # human-readable answer + evidence + rejected record
python3 solve.py <folder> --baseline -o x.jsonl # naive engine, same output
python3 solve.py <folder> --stats               # print to stderr: load s, answer s, total s, peak MiB (tracemalloc + resource.ru_maxrss)
python3 solve.py <folder> --update <extra.jsonl> --table <name> --replay <qid>
                                                # apply extra records (may contain duplicates) and
                                                # re-answer one question; print before/after and timing
```

Output rows contain exactly `q, identity, passage, decision, note` (explicit `null`s). No prose in output.
Stats/explanations go to stderr or only in `--explain` mode.

## Time rules (critical)

- Every timestamp has an offset (`+05:30` or `+00:00`). Parse with `datetime.fromisoformat` → aware datetimes; compare only aware datetimes.
- "Visible at question time t": `start/at <= t` (inclusive). `end`, `access_ends`, `forgot`: visible only while `t < end` (exclusive). `null` end = open.
- The question's "day" is the date of `t` in India time (`2026-12-14`).
- Output times (if any) in IST to the minute: `2026-12-14T13:45+05:30`.

## Data facts already verified (pilot)

- `questions`: all org `TW`; logins may be UPPERCASE → compare emails lowercased.
- Other organisation `ZZ` exists in staff/aliases/mail/dispatch and **reuses TW trip ids and routes**. Always filter every table by the question's `org`.
- `staff.active` false for 20 people. Alias rows carry `org, staff, email, start, end`.
- Identity matching: 1080 questions match exactly one active alias row; 20 match one row whose staff is inactive; 13 match two active rows (→ all null).
- `mail` senders: `tickets@tamarind.example` (real), `tickets@tamarind-ops.example` (look-alike — never counts), `dispatch-chat@works.example` (forwards / rumours — never counts). Recipient `to` can be uppercase.
- Ticket first lines: `Pass N | Board tripXXXXXXXXXXXX | 2026-12-14` or `Pass N | Cancel | 2026-12-14`. 980 lines are dated `2026-12-13` → not valid for the 14th. Some bodies start with other text → not a pass.
- `dispatch`: kinds `sheet` (status approved|draft) and `marshal` (status confirmed). Some rows are `day: 2026-12-13`. `revision` is an int. `at` mixes UTC and IST.
- `notes`: `owner` is a staff key; `start`, `forgot` (nullable).
- Record ids are unique in the shipped files, but the loader must still de-dupe by `id` (duplicate events are part of the judged demo). Identical duplicate → ignore. Same id with different content → keep the later line and count it as an update.

## The four result groups

Let `t` = question time, `org` = question org, `login` = question login lowercased.

### 1. identity
Alias rows with `org == org`, `email.lower() == login`, `start <= t < end`, whose staff (same org) is `active`.
Exactly one such row → `{"staff": row.staff, "alias": row.id}`. Otherwise **all four groups are null**.
(Verify the "two rows, same staff" edge case against the checker; GUIDE says "no single active alias row".)

### 2. passage
Candidate mails: `org == org`, `sender.lower() == "tickets@tamarind.example"`, `sent <= t` and `received <= t`.
Resolve recipient at **sent** time: alias rows in same org with `email.lower() == to.lower()` and `start <= sent < end`.
Counts only if that resolution is a **unique** row and its staff equals the identity staff.
First line of body must fully match `^Pass (\d+) \| (?:Board (\S+)|Cancel) \| <day>$` where `<day>` is the question day.
Pick highest pass number (numeric); tie → latest `sent`.
Result `{"mail": mail.id, "alias": recipient_alias_row.id, "trip": token or null}`.
No valid pass → passage null. If trip is null (cancel or no pass) → decision null and note null.
(Open question to settle with the checker: must the recipient's staff be active at sent time? Start with "no extra active check beyond identity".)

### 3. decision
Dispatch rows: `org == org`, `trip == trip`, `day == question day`, `at <= t`, and (`access_ends` null or `t < access_ends`).
- best sheet = highest `revision` among `kind=="sheet" and status=="approved"`; tie → later `at`.
- best marshal = highest `revision` among `kind=="marshal" and status=="confirmed"`; tie → later `at`. Independently of the sheet.
- No eligible sheet → decision null (GUIDE: "A sheet is available in these cases" — confirm).
- `{"route": sheet.route, "sheet": sheet.id, "marshal": marshal.id or null, "gate": sheet.gate if marshal and marshal.gate == sheet.gate else null}`.
- An email's gate or a quoted reply never authorises movement.

### 4. note (only when trip is non-null)
Notes with `org == org`, `owner == identity staff`, `start <= t`, (`forgot` null or `t < forgot`).
Latest by `start` (tie → settle with checker) → object with source id and exact text. Otherwise null.
Field names are not given in GUIDE: try `{"id": ..., "text": ...}` first; if the checker rejects every
note, try `{"source": ..., "text": ...}`. Report which one passes.
Forgotten notes must never appear in output, explanations, or anything sent to a model.

## Performance

`store.py` builds, once per run:
- `aliases_by_email[(org, email_lower)]` → rows sorted by start
- `tickets_by_staff[(org, staff)]` → ticket mails whose recipient resolves uniquely at sent time to that staff (precompute resolution once per mail, not per question)
- `dispatch_by_trip[(org, trip, day)]` → rows
- `notes_by_owner[(org, staff)]` → rows
- `active[(org, staff)]`
Answering is then per-question index lookups + time filtering. Parse each timestamp once at load.
Target at 10k: well under 10 s total, modest memory. `baseline.py` re-scans the raw lists per question
(same rules, no indexes) — it must produce identical output (test this on the pilot).

Incremental update: `Store.add(table, record)` updates only the affected index entries; re-answering a
question afterwards reuses everything else. Duplicate add (same id, same content) is a no-op and returns False.

## Explain mode (`--explain qid`)

Plain text for the rider. Example shape:
```
Question x… at 08:52 IST from mira.sen@tamarind.example
Rider: staff U00… (alias row x…)
Ticket: mail x… "Pass 5 | Board trip… | 2026-12-14" (recipient alias x… at send time)
Gate: sheet x… rev 5 says Gate 7; no confirmed marshal visible → "We're still checking your gate. Please ask the transport desk."
Rejected: mail x… from tickets@tamarind-ops.example (look-alike sender)    <- one tempting record and why
Note: none
```
Pick the "rejected" record deterministically (e.g. a higher-numbered pass that failed a rule, a look-alike sender,
an expired marshal, or a draft sheet for the same trip). Template only — no network. Leave a single function
`render(answer_dict, evidence) -> str` so an optional LLM phrasing layer can be added later.

## Tests (TDD — follow `.claude/skills/test-driven-development/SKILL.md` in the repo root)

Use small hand-written fixtures in the tests (literal expected values), not the shipped data, for unit tests:
- time parsing across `+00:00`/`+05:30`; inclusive start, exclusive end/access_ends/forgot at the exact instant
- uppercase login; inactive staff; two matching rows → all null; other org ignored
- look-alike sender, rumour forward, day-13 pass, malformed first line, received after t, recipient resolved at sent time (address changed owner between sent and received), highest pass wins, tie on latest sent, Cancel → trip null and decision/note null
- draft sheet ignored, highest revision wins, marshal disagreement → gate null but ids returned, expired marshal, day-13 dispatch ignored, ZZ dispatch ignored
- note forgotten at exactly t → null; latest note wins
- store de-dupe: identical duplicate no-op; update changes the answer
- baseline == engine on a fixture
Plus one integration test that runs the engine over `data/1000/shuttle` and asserts the story case: question
`xea9e1cec7cb9` (8:52) vs `x038050d17e3f` (8:53) for `mira.sen@tamarind.example` differ in decision as the rules dictate (derive expected by reading the records by hand, not from the engine).

## Done means

1. `python3 -m unittest discover -s tests` green.
2. `python3 solve.py data/1000/shuttle -o pilot.jsonl && python3 check.py shuttle 1000 pilot.jsonl` → PASS 20/20.
3. Same for 10000 → `rollout.jsonl` PASS 20/20.
4. `--stats` numbers for engine and baseline at both sizes.
5. A short report: anything ambiguous and how the checker settled it, final numbers, anything still failing.
