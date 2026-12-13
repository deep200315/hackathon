"""The opening case on the shipped pilot data (read-only kit), plus indexed == baseline on every question."""
import json
import unittest
from pathlib import Path

from renew.baseline import ScanSource
from renew.engine import answer, parse_question
from renew.store import load_store, read_jsonl

PILOT = Path(__file__).resolve().parents[2] / "kit" / "Renewal" / "data" / "1000" / "renewal"

OPENING = json.loads("""{
 "agreement":{"source":"xe0bab9171b00","riders":["xf193cf1f065f"],"lot":"PN-N12","desk":"pune.nights@copperleaf.example","cutoff":"2026-12-14T17:00+05:30","original":4800000,"current":5280000},
 "price":{"quote":"xd45d4a1e193d","letter":"x644f190f879f","annual":5808000,"increase":528000,"bps":1000,"year_one":5928000},
 "approval":{"instruction":"xec21a9c1ba3a","paused":false,"policy":"xd08f8b22adbc","vp":"x89062471f7b3","finance":"x31a1fa36f089","over_limit":true,"cleared":false},
 "followup":{"owner":"xac8a486478f2","handoff":"x130512d1091d","due":"2026-12-14T15:30+05:30","state":"overdue","receipt":null},
 "next":{"action":"request_hold","reminder":"replace","ring":"2026-12-14T15:15+05:30","ledger":"x414554e45b39"}}""")


@unittest.skipUnless(PILOT.exists(), "kit pilot data not present")
class PilotTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.store = load_store(PILOT)
        cls.questions = [parse_question(r) for r in read_jsonl(PILOT / "questions.jsonl")]

    def row(self, qid: str) -> dict:
        return answer(self.store, next(q for q in self.questions if q.id == qid)).to_row()

    def test_opening_question_at_the_question_time(self):
        row = self.row("x29e267e6f08b")
        self.assertEqual(row["agreement"], OPENING["agreement"])
        self.assertEqual(row["price"], OPENING["price"])
        self.assertEqual(row["approval"], OPENING["approval"])
        self.assertEqual(row["followup"]["due"], OPENING["followup"]["due"])
        self.assertEqual(row["followup"]["state"], "overdue")

    def test_analyst_whose_access_was_revoked_sees_nothing(self):
        self.assertEqual(self.row("x1c2d4486a21a"), dict.fromkeys(["agreement", "price", "approval", "followup", "next"]))

    def test_baseline_gives_identical_rows_for_every_question(self):
        scan = ScanSource(self.store)
        for q in self.questions:
            self.assertEqual(answer(scan, q).to_row(), answer(self.store, q).to_row(), q.id)


if __name__ == "__main__":
    unittest.main()
