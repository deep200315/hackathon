"""The chief.py command line: the scripted live test and a single question, offline."""
import contextlib
import io
import unittest

import chief
from tests.agent_support import PILOT, ROOT


def run(argv) -> str:
    out = io.StringIO()
    with contextlib.redirect_stdout(out):
        chief.main(argv)
    return out.getvalue()


class CliTests(unittest.TestCase):
    def test_the_leena_script_replays_the_live_test(self):
        text = run(["--script", str(ROOT / "demo" / "leena.txt"), "--offline"])
        for expected in ("[16:12] Leena Das (lead)>", "NOT reserved", "You do not currently have access",
                         "I will not do that", "Update since 16:12: Nisha Paul now owns the follow-up",
                         "already proposed", "RESERVED: x1621e74b446a", "| HOLD PN-N12 / Monday night shift",
                         "chain ok", "0 blocked by the firewall", "100.0% of 12 questions needed no model"):
            self.assertIn(expected, text)
        self.assertEqual(text.count("reminder replace -> nisha.paul.09ec3b00@tamarind.example: proposed"), 1)

    def test_one_question(self):
        text = run([str(PILOT), "Did we actually reserve the buses?", "--viewer", "xaa10b75e30fd", "--task",
                    "x79d7179279ab", "--at", "2026-12-14T16:12+05:30", "--offline"])
        self.assertIn("NOT reserved", text)
        self.assertIn("intent: secured", text)

    def test_parse_script_rejects_bad_lines(self):
        with self.assertRaises(ValueError):
            chief.parse_script("4pm | hello")


if __name__ == "__main__":
    unittest.main()
