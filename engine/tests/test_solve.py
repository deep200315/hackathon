"""Command line: answers, baseline parity, output file."""
import io
import json
import tempfile
import unittest
from contextlib import redirect_stderr, redirect_stdout
from pathlib import Path

import solve
from tests.fixtures import note, question
from tests.test_baseline import ASKED_AT, busy_tables

TABLE_FILES = ("aliases", "dispatch", "mail", "notes", "staff")


def write_folder(root: Path, questions: list) -> Path:
    folder = root / "shuttle"
    folder.mkdir()
    tables = busy_tables()
    for name in TABLE_FILES:
        rows = tables.get(name, [])
        (folder / (name + ".jsonl")).write_text("".join(json.dumps(r) + "\n" for r in rows), encoding="utf-8")
    (folder / "questions.jsonl").write_text("".join(json.dumps(q) + "\n" for q in questions), encoding="utf-8")
    return folder


def run_both(argv: list) -> tuple:
    out, err = io.StringIO(), io.StringIO()
    with redirect_stdout(out), redirect_stderr(err):
        code = solve.main(argv)
    assert code == 0
    return out.getvalue(), err.getvalue()


def run(argv: list) -> str:
    return run_both(argv)[0]


class SolveCliTest(unittest.TestCase):
    def setUp(self):
        self._dir = tempfile.TemporaryDirectory()
        self.root = Path(self._dir.name)
        self.folder = write_folder(self.root, [question("q1", "MIRA@x", ASKED_AT),
                                               question("q2", "nobody@x", ASKED_AT)])

    def tearDown(self):
        self._dir.cleanup()

    def test_stdout_has_one_row_per_question_with_exactly_the_five_fields(self):
        rows = [json.loads(line) for line in run([str(self.folder)]).splitlines()]
        self.assertEqual([r["q"] for r in rows], ["q1", "q2"])
        self.assertEqual(list(rows[1]), ["q", "identity", "passage", "decision", "note"])
        self.assertEqual(rows[1], {"q": "q2", "identity": None, "passage": None, "decision": None, "note": None})
        self.assertEqual(rows[0]["decision"], {"route": "R009", "gate": 7, "sheet": "d1", "marshal": "d3"})

    def test_output_file_option_writes_the_same_bytes_as_stdout(self):
        target = self.root / "out.jsonl"
        self.assertEqual(run([str(self.folder), "-o", str(target)]), "")
        self.assertEqual(target.read_text(encoding="utf-8"), run([str(self.folder)]))

    def test_baseline_output_is_byte_identical(self):
        self.assertEqual(run([str(self.folder), "--baseline"]), run([str(self.folder)]))

    def test_explain_prints_the_story_for_one_question(self):
        text = run([str(self.folder), "--explain", "q1"])
        self.assertIn("Question q1 at 2026-12-14T08:52+05:30 from mira@x", text)
        self.assertIn("Gate: Gate 7 on route R009 (sheet d1 rev 2 and marshal d3 rev 4 agree)", text)
        self.assertIn('Rejected: mail m2 "Pass 9 | Board tripA | 2026-12-14" - not sent by the official ticket address', text)

    def test_nothing_is_printed_to_stderr_without_stats(self):
        self.assertEqual(run_both([str(self.folder)])[1], "")

    def test_stats_go_to_stderr_and_leave_stdout_untouched(self):
        out, err = run_both([str(self.folder), "--stats"])
        self.assertEqual(out, run([str(self.folder)]))
        self.assertRegex(err, r"load \d+\.\d{3} s \| answer \d+\.\d{3} s \| total \d+\.\d{3} s \| peak RSS \d+\.\d MiB")


class UpdateDemoTest(unittest.TestCase):
    def setUp(self):
        self._dir = tempfile.TemporaryDirectory()
        self.root = Path(self._dir.name)
        self.folder = write_folder(self.root, [question("q1", "mira@x", ASKED_AT)])

    def tearDown(self):
        self._dir.cleanup()

    def update(self, records: list, table: str = "notes") -> str:
        extra = self.root / "extra.jsonl"
        extra.write_text("".join(json.dumps(r) + "\n" for r in records), encoding="utf-8")
        return run([str(self.folder), "--update", str(extra), "--table", table, "--replay", "q1"])

    def test_duplicate_record_changes_nothing(self):
        text = self.update([note("n1", "S1", "keep", "2026-12-14T08:10+05:30")])
        self.assertIn("1 records read: 0 applied, 1 duplicate ignored, 0 replaced", text)
        self.assertIn("Changed groups: none", text)

    def test_changed_record_changes_exactly_one_group(self):
        text = self.update([note("n1", "S1", "bring umbrella", "2026-12-14T08:10+05:30")])
        self.assertIn("1 records read: 1 applied, 0 duplicate ignored, 1 replaced", text)
        self.assertIn("Changed groups: note", text)
        self.assertIn('"note": {"source": "n1", "text": "bring umbrella"}', text.split("After:")[1])
        self.assertIn('"note": {"source": "n1", "text": "keep"}', text.split("After:")[0])

    def test_replay_time_is_reported(self):
        text = self.update([note("n1", "S1", "keep", "2026-12-14T08:10+05:30")])
        self.assertRegex(text, r"Re-answered q1 in \d+\.\d{6} s")


if __name__ == "__main__":
    unittest.main()
