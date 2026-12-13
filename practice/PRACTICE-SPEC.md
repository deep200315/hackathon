# Practice tracks 01–04 — build spec

Authoritative rules: `practice/README.md` (read the whole file). This spec fixes layout, interfaces and
what we already learned from the data. Where they disagree, README wins — report it.
Standard library only, Python 3.9+, no network, no API calls. Never open `*_checks.jsonl`; only use
`python3 check.py <track> <size> <file>` from the `practice/` folder. Do not modify `check.py` or `data/`.

## Layout (all under `practice/`)

```
run.py                    one command: python3 run.py <track> <data_dir> [-o out.jsonl] [--baseline] [--stats] [--workers 24|20] [--explain <id>]
tracks/__init__.py
tracks/common.py          jsonl io, HH:MM / ISO time helpers, p95 timing helper (5 passes, ceil(0.95*n), 1-based), peak memory
tracks/people.py          01
tracks/memory.py          02
tracks/context.py         03
tracks/rush.py            04
tests/test_*.py           unittest, TDD, hand-written fixtures with literal expectations
outputs/{track}-{size}.jsonl   final outputs (rush 10000 also: outputs/rush-10000-w20.jsonl)
```
`data_dir` is e.g. `data/1000` (any folder with the same schema must work — judges swap datasets).
Each track exposes `prepare(dir) -> Index` and `answer(index, query) -> dict` (rush: `schedule(jobs, events, workers) -> list[attempt]`),
plus a naive `baseline_answer(raw_tables, query)` for 01–03 that scans everything (same output, for the perf comparison).

## Data facts (pilot, verified)

- directory: states `member` / `invite` / `orphan`; `active` true/false; roles rider / marshal / coordinator; one `ZZ` org shares names and routes.
- people_queries: `role` is null / marshal / coordinator; names come in odd case/spacing ("PRIYA RAO"), partial names ("Hamid Varghes.") and `me`.
- facts: fields `gate` (owner null = shared) and `note` (owner = a user). Times are `HH:MM` strings (same day, India). `forgot_at`, `revoked_at` nullable.
- memory_queries: `at` request time, `as_of` null or an earlier HH:MM (two clocks). Stream is sorted by `at`; consume in order.
- blocks: kinds docs(approved|draft), board(confirmed|pending), mail(forwarded), guide(approved, with `topic` walk/landmark/shelter/contact). `readable`, `cost`, `rev`, `gate`.
- jobs: one per user; `gate` may be null (hold); `fail_first`. events: `schedule` and `open` triggers, repeated per user (duplicates).

## 01 people
Per README. Eligible set = directory rows with query org, `state=="member"`, `active`, same route, and role if given.
Name match: `" ".join(name.split()).casefold()` equality on full name; `me` → caller id in the eligible set.
1 → `{"action":"match","user":id}`, ≥2 → `ask`/null, 0 → `none`/null.
Index: `(org, route, normalised_name)` → eligible rows, plus `(org, route, id)`. Stats: candidate rows inspected per lookup (index vs baseline).
`--explain`: for `ask`, list the useful distinction (role) between the matches without exposing excluded people (inactive/invite/orphan/other org).
Demo helper: `deactivate(index, user)` then re-answer the same query — preview must change (e.g. match → none).

## 02 memory
Per README. For each query: plan time = `as_of or at`; request time = `at`.
Eligible fact: same org and route; owner null or == viewer; `start <= plan < end` (null end open);
and at **request** time neither `forgot_at` nor `revoked_at` has arrived (`x is not None and x <= at` → excluded, inclusive minute).
Output `{"gate": value of the gate fact or null, "note": the viewer's note value or null, "sources": ids of the contributing facts}`.
Gate values may be strings in data — output whatever type makes the checker pass (README example uses int); report it.
Cache: answers cached by (org, route, viewer, plan); every cache hit is rechecked against request-time suppression before use
(show this in `--explain` and a test: cached answer at 08:43 with note, same plan asked at 08:58 after a forget → note gone).
Suppressed note text must never appear in output, explain text or traces.

## 03 context
Per README. Eligible blocks: same org, route, day, `readable`.
Best docs = highest rev with state approved; best board = highest rev with state confirmed (independently).
Both exist and gates agree → `print`, gate; else `hold`, gate null. `citations` = the selected eligible records that exist.
`packed` = citations + (print only) extra readable approved `guide` blocks with same org/route/day and `gate == printed gate`,
at most one per topic, total cost (each id once) ≤ `budget`. Choose extras to maximise the number of distinct topics
(small knapsack over ≤4 topics: try combinations, cheapest block per topic first; deterministic tie-break by cost then id).
The checker prints `guide topics added` and mean units — maximise topics. If the checker's hash rejects a valid-but-different
choice of extras, find the rule (e.g. cheapest per topic) that passes and report it.
`--explain`: why print/hold, what was packed and its cost, without revealing unreadable content.

## 04 rush
Per README and the checker logic (read `schedule()` in check.py to understand constraints, not answers).
- One job per user (events de-duplicated). Opens (any `open` event) must get a `full` delivery ending ≤ 120000 ms.
  Everyone must finish ≤ 300000 ms. Maximise the number of full deliveries.
- Durations: full 1200, basic 250, failed first attempt 400 (any mode; its row's `gate` must be null). Retry starts ≥ failure end + 2000. Exactly one success per user. The successful attempt's `gate` = job gate (null = hold, stays null).
- Workers 0..W-1, no overlap on a worker, integer ms. Must work for W=24 and W=20.
Approach: compute the capacity upper bound on full deliveries
`F_max = floor((W*300000 - 250*N - 400*fails) / 950)` (also bounded by N), report it next to the achieved count.
Schedule: (1) failed first attempts of open users first, (2) open users' full deliveries, packed to finish by 120000,
(3) remaining failed first attempts early so their 2 s back-off overlaps other work, (4) decide how many of the rest can be full
(start from F_max and decrease until the schedule fits), (5) list-scheduling on the earliest-free worker. Verify every constraint in
code before writing (assert-style validator in tracks/rush.py, tested), then confirm with the checker.
`--explain <user>`: that user's brief (full mode: route, gate or hold wording "We're still checking your gate. Please ask the transport desk.", departure 09:10; built only from job data) and their attempts.
Stats: real simulator run time and peak memory; checker's simulated p95, last finish and full share.

## Tests (TDD — follow /Users/deeptanushkapaka/hackathon/.claude/skills/test-driven-development/SKILL.md)
One test file per track with small hand-written fixtures and literal expectations covering every rule bullet above
(incl. inclusive/exclusive edges at the exact minute, other-org isolation, partial names, `me`, cache recheck after forget,
budget edge exactly at 800, duplicate topic, hold with one citation, fail_first back-off exactly 2000 ms, open deadline exactly 120000).
Plus the rush validator rejecting overlap, early retry and late opens.

## Done means
1. `python3 -m unittest discover -s tests` (from practice/) green.
2. Each of people/memory/context passes `check.py` at 1000 and 10000. Rush passes at 1000 and 10000 with 24 workers, and 10000 with `--workers 20`.
3. `--stats` for index vs baseline at both sizes for 01–03 (load time, total run time, peak memory, warm p95 lookup µs per README method); rush run time, peak memory, checker p95/last/full share, and full count vs F_max.
4. `--explain` samples: R017 Priya Rao (01), Mira 08:58 as_of 08:43 (02), one print and one hold (03), one open user (04).
5. Report: interpretations made, checker-settled choices, anything failing.
