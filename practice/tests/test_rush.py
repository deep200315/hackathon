import unittest

from tracks import rush


def job(user, gate=7, fail_first=False, route="R017"):
    return {"user": user, "route": route, "gate": gate, "fail_first": fail_first}


def event(user, trigger="schedule"):
    return {"id": "e" + user + trigger, "user": user, "trigger": trigger, "at_ms": 0}


def att(user, worker, start, mode="full", gate=7):
    return {"user": user, "worker": worker, "start_ms": start, "mode": mode, "gate": gate}


def by_user(attempts):
    out = {}
    for a in attempts:
        out.setdefault(a["user"], []).append(a)
    return {u: sorted(rows, key=lambda a: a["start_ms"]) for u, rows in out.items()}


class FMaxTest(unittest.TestCase):
    def test_capacity_bound_floors_and_caps_at_user_count(self):
        # 24 workers * 300000 = 7,200,000; minus 250*9800 and 400*490, over 950 per upgrade
        self.assertEqual(rush.f_max(24, 9800, 490), 4793)
        self.assertEqual(rush.f_max(1, 300, 0), 236)  # (300000 - 75000) / 950 = 236.8
        self.assertEqual(rush.f_max(24, 10, 0), 10)  # plenty of room: capped at N


class SchedulerTest(unittest.TestCase):
    def test_single_hold_user_gets_full_with_null_gate(self):
        out = rush.schedule([job("U1", gate=None)], [event("U1")], 24)
        self.assertEqual(out, [att("U1", 0, 0, "full", None)])

    def test_failed_first_attempt_then_retry_after_exact_backoff(self):
        out = rush.schedule([job("U1", fail_first=True)], [event("U1")], 24)
        self.assertEqual(out, [att("U1", 0, 0, "full", None), att("U1", 1, 2400, "full", 7)])

    def test_events_are_deduplicated_to_one_job_per_user(self):
        events = [event("U1"), event("U1"), event("U1", "open"), event("U1", "open")]
        out = rush.schedule([job("U1")], events, 24)
        self.assertEqual(len(out), 1)

    def test_perfect_packing_when_everyone_fits_as_full_exactly(self):
        # 1000 full jobs * 1200 ms = 4 workers * 300000 ms exactly
        jobs = [job("U%04d" % i) for i in range(1000)]
        events = [event(j["user"]) for j in jobs]
        out = rush.schedule(jobs, events, 4)
        self.assertEqual(rush.validate(out, jobs, events, 4), [])
        self.assertEqual(sum(a["mode"] == "full" for a in out), 1000)
        self.assertEqual(max(a["start_ms"] for a in out) + 1200, 300000)

    def test_capacity_limited_maximises_full_deliveries(self):
        jobs = [job("U%03d" % i) for i in range(300)]
        events = [event(j["user"]) for j in jobs]
        out = rush.schedule(jobs, events, 1)
        self.assertEqual(rush.validate(out, jobs, events, 1), [])
        self.assertEqual(sum(a["mode"] == "full" for a in out), 236)

    def test_open_users_get_full_before_deadline_even_when_alphabetically_last(self):
        jobs = [job("U%03d" % i) for i in range(300)]
        events = [event(j["user"]) for j in jobs] + [event("U298", "open"), event("U299", "open")]
        out = rush.schedule(jobs, events, 1)
        self.assertEqual(rush.validate(out, jobs, events, 1), [])
        for user in ("U298", "U299"):
            last = by_user(out)[user][-1]
            self.assertEqual(last["mode"], "full")
            self.assertLessEqual(last["start_ms"] + 1200, 120000)

    def test_open_user_who_fails_first_still_gets_full_retry_in_time(self):
        jobs = [job("U1", fail_first=True)]
        events = [event("U1"), event("U1", "open")]
        out = rush.schedule(jobs, events, 24)
        self.assertEqual(out, [att("U1", 0, 0, "full", None), att("U1", 1, 2400, "full", 7)])

    def test_twenty_workers_never_use_worker_twenty(self):
        jobs = [job("U%02d" % i, fail_first=i % 3 == 0) for i in range(60)]
        events = [event(j["user"]) for j in jobs]
        out = rush.schedule(jobs, events, 20)
        self.assertEqual(rush.validate(out, jobs, events, 20), [])
        self.assertLess(max(a["worker"] for a in out), 20)

    def test_impossible_open_deadline_is_reported(self):
        jobs = [job("U%03d" % i) for i in range(101)]  # 101 opens * 1200 > 120000 on one worker
        events = [event(j["user"], "open") for j in jobs]
        with self.assertRaises(ValueError):
            rush.schedule(jobs, events, 1)


class ValidatorTest(unittest.TestCase):
    JOBS = [job("U1"), job("U2", gate=None, fail_first=True)]
    EVENTS = [event("U1"), event("U2")]

    def check(self, attempts, events=None, workers=24):
        return rush.validate(attempts, self.JOBS, events or self.EVENTS, workers)

    def good(self):
        return [att("U1", 0, 0), att("U2", 1, 0, "full", None), att("U2", 1, 2400, "full", None)]

    def test_valid_log_has_no_violations(self):
        self.assertEqual(self.check(self.good()), [])

    def test_overlap_on_one_worker_is_rejected(self):
        bad = self.good()
        bad[0] = att("U1", 1, 200)  # 200 < 400: overlaps U2's failed attempt on worker 1
        self.assertTrue(any("overlap" in v for v in self.check(bad)))

    def test_back_to_back_on_one_worker_is_allowed(self):
        ok = [att("U1", 1, 400), att("U2", 1, 0, "full", None), att("U2", 0, 2400, "full", None)]
        self.assertEqual(self.check(ok), [])

    def test_retry_one_ms_early_is_rejected_and_exact_is_accepted(self):
        early = [att("U1", 0, 0), att("U2", 1, 0, "full", None), att("U2", 1, 2399, "full", None)]
        self.assertTrue(any("backoff" in v for v in self.check(early)))
        exact = [att("U1", 0, 0), att("U2", 1, 0, "full", None), att("U2", 1, 2400, "full", None)]
        self.assertEqual(self.check(exact), [])

    def test_open_deadline_exactly_120000_passes_and_one_ms_later_fails(self):
        events = self.EVENTS + [event("U1", "open")]
        on_time = [att("U1", 0, 118800), att("U2", 1, 0, "full", None), att("U2", 1, 2400, "full", None)]
        late = [att("U1", 0, 118801), att("U2", 1, 0, "full", None), att("U2", 1, 2400, "full", None)]
        self.assertEqual(self.check(on_time, events), [])
        self.assertTrue(any("open" in v for v in self.check(late, events)))

    def test_open_user_with_basic_is_rejected(self):
        events = self.EVENTS + [event("U1", "open")]
        bad = [att("U1", 0, 0, "basic"), att("U2", 1, 0, "full", None), att("U2", 1, 2400, "full", None)]
        self.assertTrue(any("open" in v for v in self.check(bad, events)))

    def test_everyone_must_finish_by_300000(self):
        edge = [att("U1", 0, 298800), att("U2", 1, 0, "full", None), att("U2", 1, 2400, "full", None)]
        late = [att("U1", 0, 298801), att("U2", 1, 0, "full", None), att("U2", 1, 2400, "full", None)]
        self.assertEqual(self.check(edge), [])
        self.assertTrue(any("300000" in v for v in self.check(late)))

    def test_failed_attempt_must_carry_null_gate_and_success_the_job_gate(self):
        bad = [att("U1", 0, 0, gate=8), att("U2", 1, 0, "full", 5), att("U2", 1, 2400, "full", None)]
        self.assertEqual(len([v for v in self.check(bad) if "gate" in v]), 2)

    def test_wrong_attempt_count_missing_user_and_bad_worker(self):
        self.assertTrue(any("attempt" in v for v in self.check([att("U1", 0, 0), att("U1", 0, 5000),
                                                                 att("U2", 1, 0, "full", None)])))
        self.assertTrue(any("missing" in v for v in self.check([att("U1", 0, 0)])))
        self.assertTrue(any("worker" in v for v in self.check([att("U1", 20, 0)] + self.good()[1:], workers=20)))


class BriefTest(unittest.TestCase):
    def test_full_brief_with_gate(self):
        self.assertEqual(rush.brief(job("U1"), "full"),
                         "Route R017. Your bus leaves from Gate 7 at 09:10. Dispatch has confirmed this gate for your route.")

    def test_full_brief_on_hold_uses_the_standard_wording(self):
        self.assertEqual(rush.brief(job("U1", gate=None), "full"),
                         "Route R017. We're still checking your gate. Please ask the transport desk. "
                         "Your bus leaves at 09:10. Dispatch has not cleared this route yet.")

    def test_basic_brief_is_route_and_gate_or_hold_only(self):
        self.assertEqual(rush.brief(job("U1"), "basic"), "Route R017. Gate 7.")
        self.assertEqual(rush.brief(job("U1", gate=None), "basic"),
                         "Route R017. We're still checking your gate. Please ask the transport desk.")


class ExplainTest(unittest.TestCase):
    def test_explain_lists_attempts_and_the_brief(self):
        jobs = [job("U1", fail_first=True)]
        attempts = rush.schedule(jobs, [event("U1", "open")], 24)
        text = "\n".join(rush.explain(jobs, attempts, "U1"))
        self.assertIn("worker 0 start 0 ms end 400 ms failed", text)
        self.assertIn("worker 1 start 2400 ms end 3600 ms full delivered", text)
        self.assertIn("Your bus leaves from Gate 7 at 09:10", text)


if __name__ == "__main__":
    unittest.main()
