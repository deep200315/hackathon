"""The outbound firewall: supplier-bound text may not carry internal numbers, approvals, names or addresses."""
import unittest

from renew.firewall import check, secrets_for
from renew.scope import open_scope
from tests.agent_support import LEENA, ORG, TASK, at, pilot


class PilotFirewallTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.secrets = secrets_for(open_scope(pilot(), ORG, LEENA, TASK, at("16:12")))

    def kinds(self, text):
        return sorted({hit.kind for hit in check(text, self.secrets).hits})

    def test_the_year_one_limit_in_every_format(self):
        for text in ("Our limit is 5,800,000.", "Budget 58,00,000 only", "cap 5800000", "we can go to 58 lakh",
                     "up to 5.8 million", "INR 58L", "Rs. 58,00,000", "₹58 lakhs"):
            verdict = check(text, self.secrets)
            self.assertFalse(verdict.ok, text)
            self.assertIn("amount:year_one_limit", {h.kind for h in verdict.hits}, text)

    def test_the_rate_limit_and_the_real_increase(self):
        self.assertIn("rate:max_bps", self.kinds("Anything above 6% needs sign-off"))
        self.assertIn("rate:max_bps", self.kinds("our cap is 600 bps"))
        self.assertIn("rate:max_bps", self.kinds("six is fine, 6 per cent"))
        self.assertIn("rate:increase", self.kinds("the real increase is 10%"))
        self.assertIn("rate:increase", self.kinds("the real increase is 10.00%"))

    def test_internal_amounts(self):
        self.assertIn("amount:current", self.kinds("we pay INR 52,80,000 today"))
        self.assertIn("amount:annual", self.kinds("58,08,000 a year"))
        self.assertIn("amount:increase", self.kinds("an increase of 528000"))
        self.assertIn("amount:year_one", self.kinds("59.28 lakh in year one"))
        self.assertIn("amount:unlisted", self.kinds("could you do 40,000?"))

    def test_approvals_officers_notes_and_addresses(self):
        kinds = self.kinds("Approved by Vikram Shah; Finance cleared it.")
        for kind in ("word:approval", "word:finance", "word:cleared", "officer_name"):
            self.assertIn(kind, kinds)
        self.assertIn("internal_address", self.kinds("cc neha.iyer.d6bbd530@tamarind.example"))
        self.assertIn("internal_address", self.kinds("write to someone@tamarind.example"))
        self.assertIn("policy_note", self.kinds("Route any increase above either limit to the VP"))
        self.assertIn("word:limit", self.kinds("we have a spending limit"))

    def test_a_capacity_only_hold_passes(self):
        text = ("HOLD PN-N12 / Monday night shift\nPlease keep the 12 buses for the Pune night shift available "
                "until 2026-12-15T17:00+05:30, as set out in schedule PN-N12. This message only reserves capacity.\n"
                "Nisha Paul")
        verdict = check(text, self.secrets)
        self.assertTrue(verdict.ok, verdict.hits)

    def test_hits_name_the_text_that_matched(self):
        hit = next(h for h in check("we can go to 58 lakh", self.secrets).hits if h.kind == "amount:year_one_limit")
        self.assertEqual(hit.match, "58 lakh")


if __name__ == "__main__":
    unittest.main()
