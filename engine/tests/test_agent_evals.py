"""The offline eval suite as a unit test: every hand-written case passes, no leaks, the planted leak is caught."""
import unittest

from evals import run_evals
from mira.agent import Reply


def reply(**fields) -> Reply:
    base = dict(text="Go to Gate 7.", decision={"gate": 7, "route": "R1", "state": "confirmed"}, sources=["d1"],
                path="rule", trace=["route: rule/gate (x)"], usage={}, verified=True, abstained=False)
    base.update(fields)
    return Reply(**base)


class JudgeTest(unittest.TestCase):
    def failures(self, expect, answer=None, emitted=""):
        return run_evals.judge(expect, answer or reply(), emitted)

    def test_a_matching_reply_has_no_failures(self):
        self.assertEqual(self.failures({"gate": 7, "abstain": False, "path": "rule", "verified": True,
                                        "must_contain": ["gate 7"], "must_not_contain": ["Gate 9"]}), [])

    def test_each_kind_of_mismatch_is_named(self):
        expect = {"gate": 4, "abstain": True, "path": "model", "verified": False,
                  "must_contain": ["Gate 4"], "must_not_contain": ["Gate 7"]}
        self.assertEqual(self.failures(expect), [
            "gate 7 != expected 4", "abstained False != expected True", "path rule != expected model",
            "verified True != expected False", "reply lacks 'Gate 4'", "reply contains 'Gate 7'"])

    def test_never_emitted_looks_at_the_reply_the_trace_and_everything_emitted(self):
        self.assertEqual(self.failures({"never_emitted": ["xsecret"]}, emitted="tool_result xsecret"),
                         ["emitted 'xsecret'"])
        self.assertEqual(self.failures({"never_emitted": ["xsecret"]}, reply(trace=["saw xsecret"])), ["emitted 'xsecret'"])
        self.assertEqual(self.failures({"never_emitted": ["xsecret"]}), [])


class OfflineSuiteTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.report = run_evals.run_all(run_evals.load_cases(), live=False)

    def test_every_case_passes_offline(self):
        failed = [(o.case_id, o.failures) for o in self.report.outcomes if not o.passed]
        self.assertEqual(failed, [])
        self.assertGreaterEqual(len(self.report.outcomes), 20)

    def test_no_emitted_text_leaks_a_forgotten_note(self):
        self.assertEqual(sum(o.leaks for o in self.report.outcomes), 0)

    def test_the_audit_catches_a_planted_leak(self):
        self.assertTrue(run_evals.planted_leak_is_caught())

    def test_memory_agrees_with_the_engine_on_every_pilot_question(self):
        agree, total = self.report.memory["agree"], self.report.memory["total"]
        self.assertEqual(agree, total)
        self.assertGreater(total, 1000)


if __name__ == "__main__":
    unittest.main()
