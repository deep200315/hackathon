"""Time helpers: offsets are honoured and output is India time to the minute."""
import unittest

from renew.timeutil import format_ist_minute, parse_time


class TimeTests(unittest.TestCase):
    def test_utc_and_ist_spellings_of_one_instant_are_equal(self):
        self.assertEqual(parse_time("2026-12-14T10:42+00:00"), parse_time("2026-12-14T16:12+05:30"))

    def test_output_is_india_time_to_the_minute(self):
        self.assertEqual(format_ist_minute(parse_time("2026-12-14T10:00+00:00")), "2026-12-14T15:30+05:30")

    def test_missing_offset_is_rejected(self):
        with self.assertRaises(ValueError):
            parse_time("2026-12-14T10:00")


if __name__ == "__main__":
    unittest.main()
