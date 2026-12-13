"""Time parsing and India-time formatting."""
import unittest

from mira.timeutil import at_ist, format_ist_minute, ist_day, parse_time


class ParseTimeTest(unittest.TestCase):
    def test_utc_and_ist_spellings_of_one_instant_are_equal(self):
        # 03:22 UTC is 08:52 in India (+05:30).
        self.assertEqual(parse_time("2026-12-14T03:22+00:00"), parse_time("2026-12-14T08:52+05:30"))

    def test_offset_is_not_ignored_when_ordering(self):
        # 08:52+05:30 is 03:22 UTC, which is BEFORE 04:00+00:00 even though 08:52 > 04:00 as text.
        self.assertLess(parse_time("2026-12-14T08:52+05:30"), parse_time("2026-12-14T04:00+00:00"))

    def test_timestamp_without_offset_is_rejected(self):
        with self.assertRaises(ValueError):
            parse_time("2026-12-14T08:52")


class IndiaTimeTest(unittest.TestCase):
    def test_format_converts_utc_to_ist_minute(self):
        self.assertEqual(format_ist_minute(parse_time("2026-12-14T08:15+00:00")), "2026-12-14T13:45+05:30")

    def test_format_drops_seconds(self):
        self.assertEqual(format_ist_minute(parse_time("2026-12-14T08:52:59+05:30")), "2026-12-14T08:52+05:30")

    def test_day_is_the_india_date_not_the_utc_date(self):
        # 20:00 UTC on the 13th is 01:30 on the 14th in India.
        self.assertEqual(ist_day(parse_time("2026-12-13T20:00+00:00")), "2026-12-14")


class AtIstTest(unittest.TestCase):
    def test_clock_time_on_a_day_is_india_time(self):
        self.assertEqual(at_ist("2026-12-14", "08:43"), parse_time("2026-12-14T03:13+00:00"))

    def test_the_result_prints_in_india_time(self):
        self.assertEqual(format_ist_minute(at_ist("2026-12-14", "09:03")), "2026-12-14T09:03+05:30")


if __name__ == "__main__":
    unittest.main()
