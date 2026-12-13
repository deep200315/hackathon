import tempfile
import unittest
from pathlib import Path

from tracks import common


class P95Test(unittest.TestCase):
    def test_twenty_samples_take_nineteenth(self):
        # ceil(0.95 * 20) = 19 -> the 19th smallest of 1..20
        self.assertEqual(common.p95(list(range(20, 0, -1))), 19)

    def test_twenty_one_samples_take_twentieth(self):
        # ceil(0.95 * 21) = ceil(19.95) = 20
        self.assertEqual(common.p95(list(range(1, 22))), 20)

    def test_single_sample(self):
        self.assertEqual(common.p95([7]), 7)


class TimedLookupsTest(unittest.TestCase):
    def test_each_item_is_called_once_per_pass(self):
        seen = []
        samples = common.time_lookups(seen.append, ["a", "b", "c"], passes=5)
        self.assertEqual(seen, ["a", "b", "c"] * 5)
        self.assertEqual(len(samples), 15)


class JsonlTest(unittest.TestCase):
    def test_round_trip_skips_blank_lines_and_keeps_null(self):
        with tempfile.TemporaryDirectory() as d:
            path = Path(d) / "x.jsonl"
            common.write_jsonl(path, [{"a": None, "b": "é"}, {"a": 1}])
            with path.open("a", encoding="utf-8") as f:
                f.write("\n")
            self.assertEqual(common.read_jsonl(path), [{"a": None, "b": "é"}, {"a": 1}])
            self.assertEqual(path.read_text(encoding="utf-8").splitlines()[0], '{"a":null,"b":"é"}')


if __name__ == "__main__":
    unittest.main()
