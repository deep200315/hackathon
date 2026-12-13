"""The offline eval suite runs as part of unittest: every case passes and nothing leaks."""
import unittest

from evals.run_evals import load_cases, run, summary


class OfflineEvalTests(unittest.TestCase):
    def test_every_case_passes_without_network(self):
        cases = load_cases()
        self.assertGreaterEqual(len(cases), 30)
        report = run(cases, offline=True)
        failed = {o.case_id: o.failures for o in report.outcomes if not o.passed}
        self.assertEqual(failed, {})
        self.assertEqual(report.leaks, 0)
        self.assertTrue(summary(report)[0].startswith("passed {}/{}".format(len(cases), len(cases))))

    def test_every_case_explains_itself_from_the_records(self):
        for case in load_cases():
            self.assertTrue(case.get("why"), case["id"])


if __name__ == "__main__":
    unittest.main()
