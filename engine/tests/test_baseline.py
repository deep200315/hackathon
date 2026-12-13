"""Baseline (full scans, no indexes) must give the same rows as the indexed engine."""
import unittest

from mira.baseline import ScanSource
from mira.engine import answer, parse_question
from tests.fixtures import alias, question, staff
from tests.test_engine import DAY_START, BOARD_A, base, build, marshal, note, sheet, ticket_mail

ASKED_AT = "2026-12-14T08:52+05:30"


def busy_tables() -> dict:
    """Rider S1 (mira@x, old@x), rider S2, a look-alike, a cancel, drafts, marshals, notes, ZZ noise."""
    tables = base(
        mail=[ticket_mail("m1", BOARD_A),
              ticket_mail("m2", "Pass 9 | Board tripA | 2026-12-14", sender="tickets@tamarind-ops.example"),
              ticket_mail("m3", "Pass 6 | Board tripA | 2026-12-14", to="OLD@x", sent="2026-12-14T08:00+05:30"),
              ticket_mail("m4", "Pass 5 | Board tripB | 2026-12-14", to="other@x"),
              ticket_mail("m5", "Pass 7 | Board tripA | 2026-12-14", org="ZZ")],
        dispatch=[sheet("d1", 2, gate=7), sheet("d2", 8, status="draft"), marshal("d3", 4, gate=7),
                  marshal("d4", 6, gate=2, access_ends="2026-12-14T08:50+05:30"), sheet("d5", 3, org="ZZ")],
        notes=[note("n1", "S1", "keep", "2026-12-14T08:10+05:30"),
               note("n2", "S1", "gone", "2026-12-14T08:20+05:30", "2026-12-14T08:30+05:30"),
               note("n3", "S2", "theirs", "2026-12-14T08:10+05:30")])
    tables["staff"].append(staff("r2", "S2"))
    tables["aliases"] += [alias("a0", "S1", "old@x", DAY_START, "2026-12-14T08:30+05:30"),
                          alias("a2", "S2", "other@x", DAY_START),
                          alias("a3", "S2", "old@x", "2026-12-14T08:30+05:30")]
    return tables


class BaselineTest(unittest.TestCase):
    def test_scan_answers_equal_indexed_answers_for_every_login_and_time(self):
        store = build(**busy_tables())
        for login in ("mira@x", "MIRA@X", "other@x", "old@x", "nobody@x"):
            for at in ("2026-12-14T08:29+05:30", "2026-12-14T08:50+05:30", ASKED_AT, "2026-12-14T09:30+05:30"):
                q = parse_question(question("q", login, at))
                self.assertEqual(answer(ScanSource(store), q).to_row(), answer(store, q).to_row(), (login, at))

    def test_the_busy_fixture_really_exercises_the_rules(self):
        row = answer(ScanSource(build(**busy_tables())), parse_question(question("q", "mira@x", ASKED_AT))).to_row()
        self.assertEqual(row["passage"], {"mail": "m3", "alias": "a0", "trip": "tripA"})
        self.assertEqual(row["decision"], {"route": "R009", "gate": 7, "sheet": "d1", "marshal": "d3"})
        self.assertEqual(row["note"], {"source": "n1", "text": "keep"})


if __name__ == "__main__":
    unittest.main()
