# Team submission · Are the 12 buses booked?

**Team** Solo entry   **Members** Deeptanush Kapaka

## How to reproduce the result

- **Language:** Python 3.9+ (measured on 3.9.6). Standard library only. No setup, no installs.
- **One command for any data folder:**
  ```sh
  cd renewal
  python3 solve.py <folder-with-questions.jsonl> -o answers.jsonl
  ```
- **External model, service or cost:** none for the scored output. `outputs/pilot.jsonl` and `outputs/rollout.jsonl`
  are produced with **0 model calls, $0**.
  The optional Chief layer (`chief.py`, and the web console's Renewal page) answers known question shapes with rules
  and sends free-form questions to Gemini (`gemini-2.5-flash-lite`, key from `GEMINI_API_KEY`). Every reply and every
  supplier draft is checked against the engine and an outbound privacy firewall before it is shown. In our offline
  eval 25 of 32 questions (78%) needed no model. The scripted model cases used 12 calls and 10,090 tokens, an
  estimated $0.0013 at an assumed price. **The live Gemini path has not been measured yet.**
- **Outputs and checker results:**
  ```
  python3 check.py renewal 1000 pilot.jsonl     -> 121/121 complete | agreement 121/121 | price 121/121 | approval 121/121 | followup 121/121 | next 121/121 | Correct groups 605/605 | 20.00/20 | PASS
  python3 check.py renewal 10000 rollout.jsonl  -> 1201/1201 complete | agreement 1201/1201 | price 1201/1201 | approval 1201/1201 | followup 1201/1201 | next 1201/1201 | Correct groups 6005/6005 | 20.00/20 | PASS
  ```
- **Tests:** `python3 -m unittest discover -s tests` runs 191 tests (84 engine, 107 agent), written before the code.
  `python3 evals/run_evals.py --offline` runs 32 hand-written cases: 32/32 pass, 0 leaks.
- **Decisions:** every reading of the guide we had to choose is in `docs/DECISIONS.md`, with the evidence.

## One decision in plain English

**Question `x29e267e6f08b`, 16:12 IST.** Leena Das (procurement lead, `xaa10b75e30fd`) asks: "Has anyone secured the
buses with Kavya? What changed, and what should we do now?"

**Answer:** No. The buses are **not reserved**, and 48 minutes are left. Arjun Mehta still owns the follow-up, and his
15:30 promise is overdue. The next step is to send a capacity-only `HOLD PN-N12 / …` to `pune.nights@copperleaf.example`
now (a draft is prepared for review, nothing is sent) and keep the 15:15 reminder. The price is a separate decision:
the real increase is **10.00%**, not the supplier's 8%. That is over the 6% limit, and the VP has put it on hold.

**Evidence:**
- **Agreement:** signed `xe0bab9171b00`, schedule PN-N12, booking desk `pune.nights@copperleaf.example`, cut-off 17:00.
  The fleet charge is ₹48,00,000 a year. Rider B `xf193cf1f065f` (standby, ₹40,000 a month) makes it **₹52,80,000** today.
- **Offer:** r2 `xd45d4a1e193d`, received in `x644f190f879f` from `kavya.rao@copperleaf.example`. Fleet ₹4,75,200 a month
  plus mandatory Dispatch ₹8,800 a month = **₹58,08,000** a year, which is ₹5,28,000 (1000 bps) more. Year one is
  ₹59,28,000, adding the one-off ₹1,20,000 mobilisation.
- **Approval:** policy `xd08f8b22adbc` (6%, ₹58,00,000 in year one), so the offer is over both limits. Finance
  `x31a1fa36f089` cleared it, but VP `x89062471f7b3` put it on **hold**, so it is not cleared. The VP's latest
  instruction on this task, `xec21a9c1ba3a`, is not a pause.
- **Follow-up:** no valid HOLD reached the desk. Six attempts failed: a draft, a bounce, a `STATUS` instead of a
  `HOLD`, the wrong lot `PN-N12-B`, one sent by the analyst rather than the owner, and one sent to `desk@` instead of
  the booking desk.

**Rejected records:**
- **The "8.0%" in the supplier's email** `x644f190f879f` counts the fleet alone. With the mandatory Dispatch line the
  real increase is 10.00%.
- **Offer r5** `xafe475799c66` (−4.5%) came only from `kavya.rao@copperleaf-freight.example`, a look-alike of the
  supplier's named sender.
- **The "Approved."** in chat `x41e18c7cf316` came from a VP under the old policy and was about another item. Chat
  cannot approve a price.
- **"Pause supplier contact until the audit"** `x1025a8b11c17` came from the same old-policy VP, so contact is not
  paused.

**What changes later:**

| Time | What changes | Caused by |
|---|---|---|
| 16:20 | Nisha Paul owns the follow-up, so the reminder must move to her | handoff `x130512d1091d` accepted |
| 16:36 | A new valid offer: r3 `x35ec18e5b3f6`, ₹54,96,000 a year, +4.09% | the new offer becomes visible |
| 16:43 | Both approvals are in, so the next step becomes a human price review | the approvals arrive |
| 16:47 | Nisha's HOLD `x1621e74b446a` reaches the desk, so the buses are **reserved** (late against the 15:30 promise) and the live reminder is cancelled | the HOLD is delivered |

**Duplicate or update** (files in `demo/updates/`):
```sh
python3 solve.py <data>/1000/renewal --update demo/updates/policy-changed-1000.jsonl --table policy --replay x29e267e6f08b
python3 solve.py <data>/1000/renewal --update demo/updates/mail-duplicate-1000.jsonl --table mail --replay x29e267e6f08b
```
- **Changed record:** the same policy id with its limits doubled replaces the record and touches only that room's
  index. Only `approval` changes, in 0.0003 s.
- **Exact duplicate:** an identical mail is ignored: 0 applied, 1 duplicate, nothing changes.
- **Replaying a question twice:** in the Chief layer, the same request twice gives "already proposed". There is never a
  second reminder or a second draft.

**Privacy:**
- **Viewer access:** a viewer without a current grant gets five nulls and a refusal. Analyst Kavya `xae53c8ef8e92`
  never had access to this room. Nothing about the task reaches her tools, trace, drafts or the model.
- **Supplier drafts:** every draft passes an outbound firewall. It blocks internal amounts, limits (₹58,00,000 /
  58 lakh / 6% / 600 bps …), approval words, approvers' names, policy notes and internal addresses.
- **Other organisations:** records from another organisation (`ZZ`) are never read.

## Performance

**Machine:** Apple M5, 16 GB RAM, macOS, Python 3.9.6.

**How we measured:**
- Wall time of the full run, including input loading and output, in one process: the median of 3 runs.
- Peak memory is peak RSS from `resource.getrusage`.
- `--stats` prints both.
- The baseline applies the same rules to the same parsed records with no indexes, so every question re-scans the
  tables. Its output is byte-identical to the entry's at both sizes.

| People | Approach | Total seconds | Peak memory in MiB | Time after one update | Checker points |
| ---: | --- | ---: | ---: | ---: | ---: |
| 1,000 | Baseline (full scans) | 0.096 | 18.7 | not measured (no incremental path: a full re-run) | 20/20 |
| 1,000 | Entry (indexed) | 0.035 | 18.7 | 0.00027 s (one question re-answered, no rebuild) | 20/20 |
| 10,000 | Baseline (full scans) | 6.43 | 48.3 | not measured (no incremental path: a full re-run) | 20/20 |
| 10,000 | Entry (indexed) | 0.374 | 48.3 | 0.00029 s (one question re-answered, no rebuild) | 20/20 |

At 10,000 people the entry is about 17× faster than the baseline. Peak memory is mostly loading, so it is the same
for both.

**Which records did you have to read again after a change?** Only the changed record and its own index entries: that
room's policy, document, mail, chat or signoff list, that task's handoff or reminder list. The question is then
answered again from those lists. Nothing is reloaded.

**What still fails or needs human judgement?**
- **Checker:** nothing fails.
- **Choices the data never tests** (recorded in `docs/DECISIONS.md`): ties on the same timestamp take the larger id,
  and the receipt window starts at task creation.
- **When a person decides:** the price. Chief separates "keep the buses" from "agree the price", prepares a review
  for a human when both approvals are in, and never sends, signs or books anything.
- **Limits of the Chief layer:**
  - The claim audit knows the phrasings in the shipped data, so a new phrasing is shown but not judged.
  - The firewall leans towards blocking, so an innocent supplier draft can fall back to the safe template.
  - The verifier checks that every number is a real engine number, but not that it is used in the right role.
