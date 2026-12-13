"""chief.py: one question, and a replayed script, over a small hand-written data folder (offline)."""
import contextlib
import io
import json
import tempfile
import unittest
from pathlib import Path

import chief
from tests.test_engine import BOARD_A, base, marshal, note, sheet, ticket_mail

LOGIN = "mira@x"


def data_folder() -> Path:
    tables = base(mail=[ticket_mail("m1", BOARD_A)],
                  dispatch=[sheet("d1", 2, at="2026-12-14T08:40+05:30", gate=7),
                            marshal("d2", 4, at="2026-12-14T08:50+05:30", gate=7)],
                  notes=[note("n1", "S1", "Meet under the clock", "2026-12-14T08:10+05:30")])
    folder = Path(tempfile.mkdtemp())
    for table, rows in tables.items():
        (folder / (table + ".jsonl")).write_text("".join(json.dumps(r) + "\n" for r in rows), encoding="utf-8")
    return folder


def run(argv) -> str:
    out = io.StringIO()
    with contextlib.redirect_stdout(out):
        chief.main(argv)
    return out.getvalue()


class ParseScriptTest(unittest.TestCase):
    def test_steps_directives_comments_and_default_login(self):
        steps = chief.parse_script("# a comment\n\n@data some/folder\n@login a@x\n@echo hello\n"
                                   "08:43 | Which gate?\n08:44 | b@x | forget my note\n@trace on\n")
        self.assertEqual(steps, [
            chief.Step("data", "some/folder"), chief.Step("login", "a@x"), chief.Step("echo", "hello"),
            chief.Step("ask", "Which gate?", "08:43", None), chief.Step("ask", "forget my note", "08:44", "b@x"),
            chief.Step("trace", "on")])

    def test_a_bad_line_names_its_number(self):
        with self.assertRaises(ValueError) as caught:
            chief.parse_script("08:43 | ok\nnot a step\n")
        self.assertIn("line 2", str(caught.exception))


class SingleQuestionTest(unittest.TestCase):
    def test_prints_the_reply_and_with_trace_the_route_tools_verdict_and_cost(self):
        folder = data_folder()
        text = run([str(folder), "Which gate for my shift bus?", "--login", LOGIN,
                    "--at", "2026-12-14T08:52+05:30", "--offline", "--trace"])
        self.assertIn("Go to Gate 7 on route R009.", text)
        for needle in ("route: rule/gate", "tool gate_status() -> state confirmed", "verify: ok",
                       "sources: m1, d1, d2", "0 model calls"):
            self.assertIn(needle, text)

    def test_options_may_come_before_the_question_text_as_in_the_usage_example(self):
        text = run([str(data_folder()), "--login", LOGIN, "--at", "2026-12-14T08:52+05:30",
                    "Which gate for my shift bus?", "--trace", "--offline"])
        self.assertIn("Go to Gate 7 on route R009.", text)

    def test_without_trace_only_the_reply_is_printed(self):
        text = run([str(data_folder()), "Which gate?", "--login", LOGIN, "--at", "2026-12-14T08:52+05:30", "--offline"])
        self.assertEqual(text.strip().splitlines(), [
            "Go to Gate 7 on route R009. The transport sheet and the boarding marshal agree. Your bus leaves at 09:10."])

    def test_free_form_question_offline_gets_the_safe_template(self):
        text = run([str(data_folder()), "Which door should I head to?", "--login", LOGIN,
                    "--at", "2026-12-14T08:52+05:30", "--offline"])
        self.assertIn("I can't answer that offline; please ask the transport desk.", text)


class ScriptReplayTest(unittest.TestCase):
    def test_replay_shows_each_turn_the_forget_and_a_clean_leak_audit(self):
        folder = data_folder()
        script = Path(tempfile.mkdtemp()) / "story.txt"
        script.write_text("@data {}\n@login {}\n08:45 | Which gate?\n08:52 | what is my note?\n"
                          "08:53 | forget my note\n08:54 | what is my note?\n08:54 | what did my note say at 8:52\n"
                          .format(folder, LOGIN), encoding="utf-8")
        lines = run(["--script", str(script), "--offline"]).splitlines()
        self.assertIn("[08:45] mira@x> Which gate?", lines)
        self.assertIn("Chief: We're still checking your gate. Please ask the transport desk.", lines)
        self.assertIn('Chief: Your note: "Meet under the clock".', lines)
        self.assertIn("Chief: You have no note right now.", lines)
        self.assertIn("Chief: As of 08:52 you had no note.", lines)
        self.assertTrue(lines[-2].startswith("leak audit: 0 leaks"))
        self.assertNotIn("clock", "\n".join(lines[lines.index("[08:53] mira@x> forget my note"):]))


if __name__ == "__main__":
    unittest.main()
