"""CLI: output rows, baseline equality, update replay (duplicate vs change), explain."""
import io
import json
import tempfile
import unittest
from contextlib import redirect_stdout
from pathlib import Path

import solve
from tests import fixtures as fx


def write_folder(root: Path, tables: dict, questions: list) -> Path:
    for name, rows in dict(tables, questions=questions).items():
        (root / (name + ".jsonl")).write_text("".join(json.dumps(r) + "\n" for r in rows), encoding="utf-8")
    return root


class SolveTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.folder = write_folder(Path(self.tmp.name), fx.scenario(),
                                   [fx.question("Q1"), fx.question("Q2", viewer="nobody")])

    def run_cli(self, *args) -> str:
        out = io.StringIO()
        with redirect_stdout(out):
            solve.main([str(self.folder), *args])
        return out.getvalue()

    def test_one_json_line_per_question_in_order_with_only_the_listed_keys(self):
        rows = [json.loads(l) for l in self.run_cli().splitlines()]
        self.assertEqual([r["q"] for r in rows], ["Q1", "Q2"])
        self.assertEqual(sorted(rows[0]), ["agreement", "approval", "followup", "next", "price", "q"])
        self.assertIsNone(rows[1]["agreement"])

    def test_baseline_output_is_byte_identical(self):
        self.assertEqual(self.run_cli(), self.run_cli("--baseline"))

    def test_duplicate_update_changes_nothing_and_a_changed_record_changes_groups(self):
        extra = Path(self.tmp.name) / "extra.jsonl"
        extra.write_text(json.dumps(fx.task()) + "\n")
        text = self.run_cli("--update", str(extra), "--table", "tasks", "--replay", "Q1")
        self.assertIn("1 duplicate ignored", text)
        self.assertIn("Changed groups: none", text)
        extra.write_text(json.dumps(fx.task(owner="N")) + "\n")
        text = self.run_cli("--update", str(extra), "--table", "tasks", "--replay", "Q1")
        self.assertIn("1 replaced", text)
        self.assertIn("Changed groups: followup", text)

    def test_explain_prefers_the_lookalike_sender_quote_as_the_rejected_record(self):
        tables = fx.scenario()
        tables["documents"].append(fx.quote("Q5", 5, fx.Q2_LINES, "2026-12-14T15:35+05:30"))
        tables["mail"].append(fx.mail("M5", "2026-12-14T15:40+05:30", "kavya@copperleaf-freight.example", files=["Q5"]))
        tables["documents"].append(fx.quote("Q8", 8, fx.Q2_LINES, "2026-12-14T15:49+05:30"))
        write_folder(Path(self.tmp.name), tables, [fx.question("Q1")])
        text = self.run_cli("--explain", "Q1")
        self.assertIn("Rejected: offer Q5", text)
        self.assertIn("kavya@copperleaf-freight.example", text)

    def test_explain_names_the_answer_ids_and_one_rejected_record(self):
        text = self.run_cli("--explain", "Q1")
        for needle in ("Q2", "M2", "8.0%", "10.00%", "Rejected", "Name B"):
            self.assertIn(needle, text)


if __name__ == "__main__":
    unittest.main()
