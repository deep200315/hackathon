# Team submission · Will Mira catch her bus?

**Team** Solo entry   **Members** Deeptanush Kapaka

## How to reproduce the result

- **Language:** Python 3.9+ (measured on 3.9.6). Standard library only. No setup, no installs.
- **One command for any data folder:**
  ```sh
  python3 solve.py <folder-with-questions.jsonl> -o answers.jsonl
  ```
- **External model, service or cost:** none for the scored output. `pilot.jsonl` and `rollout.jsonl` are produced with **0 model calls, $0**.
  The optional Chief chat layer (`chief.py`) answers known question shapes with rules (0 calls). It sends only unusual free-form questions to Gemini (`gemini-2.5-flash-lite`, key from `GEMINI_API_KEY`), and those answers are cached. Each model reply is verified against the rules engine before it is shown. In our offline eval 29 of 36 questions (81%) needed no model.
- **Outputs and checker results:**
  ```
  python3 check.py shuttle 1000 pilot.jsonl     -> 1113/1113 complete | Correct groups 4452/4452 | 20.00/20 | PASS
  python3 check.py shuttle 10000 rollout.jsonl  -> 11125/11125 complete | Correct groups 44500/44500 | 20.00/20 | PASS
  ```
- **Tests:** `python3 -m unittest discover -s tests` runs 386 engine tests (4.8 s). The web backend adds 50 more
  (`cd backend && .venv/bin/python -m pytest`). Tests were written before the code they test.
- **Evals:** `python3 evals/run_evals.py --offline` runs 36 hand-written cases: 36/36 pass, 0 leaks.

## One decision in plain English

**Question `xea9e1cec7cb9`, 08:52 IST.** Mira (`mira.sen@tamarind.example`) asks: "I'm at Gate 4. Where should I go?"

**Answer:** "We're still checking your gate. Please ask the transport desk." The gate is `null`.

**Evidence:**
- **Who is asking:** alias row `xbe4f3cfa73f6` is the only active address row for this login at 08:52, so the rider is staff `U00803`. Seven active employees are called Mira Sen, so the name alone proves nothing.
- **Ticket:** mail `x8856150b7694` from `tickets@tamarind.example`, "Pass 7 | Board trip26344870def3 | 2026-12-14", sent 08:40. The recipient address belonged to U00803 when it was sent.
- **Gate:** sheet `xbc3fdffec541` (rev 5, approved) was posted at 08:52 and says Gate 7. No confirmed marshal record is visible yet.

**Rejected record:** marshal `xd05aec2f7ba4` (rev 4) confirmed Gate 4, but its access ends at 08:52 and end times are exclusive. Using it would send Mira back to Gate 4 on a confirmation that had just expired.

**One minute later (`x038050d17e3f`, 08:53):** marshal `x05a9ea6c97a7` (rev 5, Gate 7) arrives and agrees with the sheet. The answer becomes **Gate 7 on R017**, and the departure is 09:10.

**At 09:00 in the large company:** Mira is sent to Gate 7. Robin Kaur on R070 is told to **stay at Gate 4**: sheet `x4940216a5a3d` and marshal `xac0ad47b004f` agree. A forwarded "Gate 4" message and a draft sheet saying Gate 8 are shown as "seen but not trusted". A sheet posted later, at 09:10, never appears.

**Duplicate or update.** The record files are in `demo/updates/`:
```sh
python3 solve.py <data>/1000/shuttle --update demo/updates/mira-gate5.jsonl --table dispatch --replay x038050d17e3f
python3 solve.py <data>/10000/shuttle --update demo/updates/robin-gate9.jsonl --table dispatch --replay x85af90aa8608
```
- An identical copy of a marshal record (`mira-dup.jsonl`, `robin-dup.jsonl`) is ignored: 0 applied, 1 duplicate,
  no answer changes.
- The same id with a different gate replaces the record and touches only that trip's index. Mira's 08:53 marshal
  `x05a9ea6c97a7` changed to gate 5, or Robin's 09:00 marshal `xac0ad47b004f` changed to gate 9: the sheet and the
  marshal now disagree, so the decision becomes gate `null` with both ids kept. No other group changes.

**Privacy:**
- Forgotten notes and other organisations' records never enter the output, the explanations or a model prompt.
- In the chat layer a forget leaves only a tombstone (id, hash, time). A leak audit scans every emitted text and found 0 leaks. It also catches a planted leak.

## Performance

**Machine:** Apple M5, 16 GB RAM, macOS, Python 3.9.6.

**Measurement:**
- Each figure is wall time of the full run, including input loading and output, in one process.
- Peak memory is peak RSS from `resource.getrusage(...).ru_maxrss`, read at the end of the run.
- `--stats` prints both.
- The baseline uses the same rules and parsed records but has no indexes: every question re-scans the tables.
- "Time after one update" is the time to apply one changed marshal record to the already-loaded data and re-answer
  the affected question (the last line `--update` prints). The 10,000 figure was measured on 2026-12-13.

| People | Approach | Total seconds | Peak memory in MiB | Time after one update | Checker points |
| ---: | --- | ---: | ---: | ---: | ---: |
| 1,000 | Baseline (full scan per question) | 1.74 | 33.0 | not measured (no incremental path: a full re-run) | 20/20 |
| 1,000 | Entry (indexed) | 0.14 | 32.9 | 0.00013 s (one question re-answered, no rebuild) | 20/20 |
| 10,000 | Baseline (full scan per question) | 187.2 | 148.6 | not measured (no incremental path: a full re-run) | 20/20 |
| 10,000 | Entry (indexed) | 1.71 | 147.5 | 0.00018 s (one question re-answered, no rebuild) | 20/20 |

The baseline output is byte-identical to the entry's at both sizes. At 10,000 people the entry is about 110× faster.

**Which records had to be read again after a change?** Only the changed record and the index entries for its key:
- A dispatch change touches that `(org, trip, day)` list.
- A note change touches that owner's list.
- An alias change re-resolves only the mails sent to that address.

Nothing else is reloaded, and a replayed question reuses every other index.

**What still fails or needs human judgement?**
- **Checker:** nothing fails.
- **Choices the data never tests:** two alias rows for the same staff at the same moment (treated as ambiguous, so all null); tie-breaks on equal note start times (lower id); whether the recipient must be active at send time (no extra check, matching the GUIDE wording).
- **When a person decides:** when the sheet and the marshal disagree, or a confirmation is missing, a person at the transport desk must decide. Chief says so and does not guess.
- **Live Gemini:** the chat layer was run live against `gemini-2.5-flash-lite`: 4 calls, 2,254 tokens, about $0.0003 at our assumed price. In one live run Gemini answered in plain prose instead of the required JSON. The reply was correct and safe, but it was first discarded as unverifiable. Prose replies are now accepted and still pass through the verifier, which treats any gate number they name (in digits or words) as a claim to check. This is the kind of bug our evals exist to catch.
