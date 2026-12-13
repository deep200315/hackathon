"""Story case on the shipped pilot data (expected values read from the records by hand).

Trip26344870def3 for rider U00803 (mira.sen@tamarind.example):
  sheet xbc3fdffec541 (rev 5, gate 7) is posted at 08:52 IST, inclusive, replacing the rev 4 sheet (gate 4);
  marshal xd05aec2f7ba4 (gate 4) stops at 08:52 exclusive; marshal x05a9ea6c97a7 (rev 5, gate 7) is
  posted at 03:23 UTC = 08:53 IST. So at 08:52 no marshal is visible and at 08:53 the gates agree.
"""
import unittest
from pathlib import Path

from mira.engine import answer, parse_question
from mira.store import load_store
from tests.fixtures import question
from mira.paths import shuttle_data

PILOT = shuttle_data("1000")
PASSAGE = {"mail": "x8856150b7694", "alias": "xbe4f3cfa73f6", "trip": "trip26344870def3"}


@unittest.skipUnless(PILOT.is_dir(), "pilot data not present")
class PilotStoryTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.store = load_store(PILOT)

    def ask(self, login: str, at: str) -> dict:
        return answer(self.store, parse_question(question("q", login, at))).to_row()

    def test_at_0852_the_new_sheet_is_visible_but_no_marshal_so_gate_is_null(self):
        row = self.ask("mira.sen@tamarind.example", "2026-12-14T08:52+05:30")
        self.assertEqual(row["identity"], {"staff": "U00803", "alias": "xbe4f3cfa73f6"})
        self.assertEqual(row["passage"], PASSAGE)
        self.assertEqual(row["decision"],
                         {"route": "R017", "gate": None, "sheet": "xbc3fdffec541", "marshal": None})

    def test_at_0853_the_marshal_confirms_gate_7_for_the_uppercase_login(self):
        row = self.ask("MIRA.SEN@TAMARIND.EXAMPLE", "2026-12-14T08:53+05:30")
        self.assertEqual(row["passage"], PASSAGE)
        self.assertEqual(row["decision"],
                         {"route": "R017", "gate": 7, "sheet": "xbc3fdffec541", "marshal": "x05a9ea6c97a7"})


if __name__ == "__main__":
    unittest.main()
