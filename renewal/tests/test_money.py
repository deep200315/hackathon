"""Money lines: Indian digit grouping, month x 12, year x 1, once excluded, bps rounding."""
import unittest

from renew.money import annual_charge, once_charge, parse_lines, rate_bps, rate_exact


class MoneyTests(unittest.TestCase):
    TEXT = ("Intro text | not money\n"
            "Fleet | INR 4,00,000 | month\n"
            "Refundable deposit | INR 1,25,000 | once\n"
            "Standby vehicles | INR 60,000 | month")

    def test_parse_lines_reads_only_priced_lines(self):
        lines = parse_lines(self.TEXT)
        self.assertEqual([(l.name, l.amount, l.term) for l in lines],
                         [("Fleet", 400000, "month"), ("Refundable deposit", 125000, "once"),
                          ("Standby vehicles", 60000, "month")])

    def test_monthly_is_times_twelve_yearly_is_unchanged(self):
        self.assertEqual(annual_charge(parse_lines("Fleet | INR 4,00,000 | month"), "Fleet"), 4800000)
        self.assertEqual(annual_charge(parse_lines("Fleet | INR 57,60,000 | year"), "Fleet"), 5760000)

    def test_once_lines_are_not_annual(self):
        self.assertEqual(annual_charge(parse_lines("Mobilisation | INR 1,20,000 | once"), "Mobilisation"), 0)
        self.assertEqual(once_charge(parse_lines("Mobilisation | INR 1,20,000 | once"), "Mobilisation"), 120000)

    def test_missing_line_is_zero(self):
        self.assertEqual(annual_charge(parse_lines(self.TEXT), "Dispatch"), 0)

    def test_bps_rounds_halves_away_from_zero(self):
        self.assertEqual(rate_bps(1, 20000), 1)      # 0.5 -> 1
        self.assertEqual(rate_bps(-1, 20000), -1)    # -0.5 -> -1
        self.assertEqual(rate_bps(3, 20000), 2)      # 1.5 -> 2
        self.assertEqual(rate_bps(528000, 5280000), 1000)
        self.assertEqual(rate_bps(-3, 40000), -1)    # -0.75 -> -1

    def test_exact_rate_keeps_the_fraction(self):
        self.assertEqual(rate_exact(1, 3), rate_exact(10000, 30000))
        self.assertEqual(rate_exact(601, 10000), 601)
        self.assertGreater(rate_exact(6001, 100000), 600)  # 600.1 bps is over a 600 limit even though bps rounds to 600
        self.assertEqual(rate_bps(6001, 100000), 600)


if __name__ == "__main__":
    unittest.main()
