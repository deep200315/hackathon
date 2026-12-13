# Decisions and evidence

No spec hypothesis had to be changed: the first full run passed both sizes (20.00/20). Each entry below records the
reading, the GUIDE sentence, what the checker showed when the alternative reading was tried (ablations run on a
scratch copy, pilot size, graded with `check.py` only), and the test that pins it.

1. **"Procurement lead" for a receipt = any staff with role `lead` in the same org** (plus the then-owner).
   GUIDE: "a message was delivered from the then-owner or lead to the agreement's desk". Dropping leads: 119/121
   complete (followup and next fail on x4db1b0aff3e0 and one more). Receipts in the pilot were sent by buyers 13,
   backups 2, leads 2. Test: `test_sender_must_be_the_then_owner_or_the_lead`.
2. **"Then-owner" is evaluated at the mail's own time**, not at question time. GUIDE: "the then-owner ... even when
   someone else delivered the message". Using owner-at-question-time: 117/121 complete (e.g. x629ed5eaa91c).
   Test: `test_then_owner_is_evaluated_at_mail_time`.
3. **A `withdrawn` sign-off is still the latest sign-off** and returns its id (but never counts as cleared). GUIDE:
   "find the latest sign-off by each officer ... Return sign-off IDs". Skipping withdrawn rows: approval 115/121.
   Test: `test_latest_signoff_wins_and_future_ones_are_invisible`.
4. **A reminder is live only if the latest visible row (including closed rows) is `open`.** GUIDE: "`ledger` is the
   latest recorded reminder ID ... including a closed row ... Only an open row is live." Treating any non-null ledger
   as live: next 111/121. Test: `test_closed_latest_row_is_ledger_but_not_live`.
5. **`over_limit` compares the exact Fraction rate, not rounded bps.** GUIDE: "Compare the exact increase rate with
   `max_bps`". Example: increase 528,204 on 5,280,000 is 1000.39 bps, which rounds to 1000 but exceeds a 1000 limit.
   Test: `test_exact_rate_not_rounded_bps_is_compared`; strict `>` at the limit is pinned by
   `test_exactly_at_the_limit_is_not_over`.
6. **Typed `lot` field wins over title or letter text.** GUIDE: "Treat typed fields as authoritative". Opening case:
   r6 `xd227f43e2ef8` has lot PN-N12-B, so it is rejected. Test: `test_typed_lot_beats_the_title_and_wrong_lot_is_rejected`.
7. **Quote r5 `xafe475799c66` is rejected because its only email came from `copperleaf-freight`**; r8 `x1620943281ba`
   was never emailed; r7 is a draft. GUIDE: "must appear in `files` on a received email from the supplier sender named
   in the agreement". Sender match is exact, case-insensitive. Test: `test_lookalike_sender_does_not_qualify`.
8. **`access_ends` is exclusive; `effective` and `at` are inclusive.** GUIDE: "End times ... are exclusive. Start
   times are inclusive." Tests: `test_access_ends_is_exclusive`, `test_recorded_after_question_time_is_invisible_and_effective_is_inclusive`.
9. **Receipt window is `task.at <= mail.at < cutoff`.** GUIDE: "from task creation until strictly before the cut-off".
   The lower bound did not change any pilot result; pinned by `test_window_is_task_creation_to_strictly_before_cutoff`.
10. **Ties on `at`** (rider series, policies, sign-offs, chat, reminders, handoffs) pick the larger id. The GUIDE is
    silent and no pilot or rollout question depends on it; this is an unverified convention.
    Test: `test_equal_recording_time_prefers_the_larger_id`.
11. **No valid quote** gives `price: null`, not over limit, `vp`/`finance` null. The GUIDE promises one eligible offer per
    case, so this never happens in the data. Test: `test_no_valid_quote_gives_null_price_and_not_over_limit`.
12. **No access means all five groups JSON null**, also for unknown task, wrong org, or a revoke at exactly question
    time (`at <= t`). Opening-case analyst x1c2d4486a21a: revoked 15:40, asked 16:12. Test: `AccessTests`.
13. **Agreement source must be visible (`at <= t`) and in the task's room**, otherwise all null. Not exercised by data.
14. **The 8% email counts fleet only.** The explanation shows the supplier's percentage next to the real one:
    Fleet + mandatory Dispatch is 1000 bps for x29e267e6f08b. `--explain` also names the rejected r5.

## Performance (this machine, Python 3.9.6, median of 3 runs; peak RSS from `resource.getrusage`)

| People | Approach | Total s | Peak MiB | Checker |
| ---: | --- | ---: | ---: | ---: |
| 1,000 | Baseline (full scans) | 0.096 | 18.7 | 20.00/20 |
| 1,000 | Entry (indexed) | 0.035 | 18.7 | 20.00/20 |
| 10,000 | Baseline (full scans) | 6.43 | 48.3 | 20.00/20 |
| 10,000 | Entry (indexed) | 0.374 | 48.3 | 20.00/20 |

Baseline and entry outputs are byte-identical at both sizes (`cmp`). Peak RSS is dominated by loading, so it is the
same for both.

## Live changes (`--update`, apply + re-answer one question, no rebuild)

Files in `demo/updates/`: `policy-changed-<size>.jsonl` (the real policy line with `max_bps` and `year_one_limit`
doubled) and `mail-duplicate-<size>.jsonl` (a real mail line, unchanged).

| People | Question | Update | Result | Time |
| ---: | --- | --- | --- | ---: |
| 1,000 | x29e267e6f08b | changed policy | 1 replaced, approval changed | 0.00027 s |
| 1,000 | x29e267e6f08b | exact duplicate mail | ignored, nothing changed | 0.00026 s |
| 10,000 | x3f117b2f2c07 | changed policy | 1 replaced, approval changed | 0.00029 s |
| 10,000 | x3f117b2f2c07 | exact duplicate mail | ignored, nothing changed | 0.00029 s |

Only the replaced record's own index buckets are touched; the question is answered again from its room, task and
reminder buckets.
