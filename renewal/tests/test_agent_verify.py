"""The verifier: a reply may phrase the engine's facts, never change a number, an action or the booking state."""
import unittest

from renew.scope import open_scope
from renew.verify import Facts, verify_reply
from tests.agent_support import LEENA, ORG, TASK, at, pilot


def facts(clock: str) -> Facts:
    return Facts.of(open_scope(pilot(), ORG, LEENA, TASK, at(clock)))


def check(message, clock="16:12", action=None, reserved=None, sources=(), draft=None, extra=()):
    f = facts(clock)
    decision = {"action": action or f.row["next"]["action"],
                "buses_reserved": f.row["followup"]["receipt"] is not None if reserved is None else reserved}
    return verify_reply(message, decision, list(sources), f, supplier_draft=draft, tool_numbers=list(extra))


class VerifyTests(unittest.TestCase):
    def test_engine_numbers_pass(self):
        verdict = check("The real increase is INR 5,28,000 a year (10.00%); the offer is INR 58,08,000 a year and "
                        "year one INR 59,28,000. The limit is 6% and 58 lakh.")
        self.assertTrue(verdict.ok, verdict.reasons)

    def test_a_wrong_number_fails(self):
        verdict = check("The real increase is 8% (INR 4,22,400).")
        self.assertFalse(verdict.ok)
        self.assertTrue(any("8%" in r for r in verdict.reasons))
        self.assertTrue(any("4,22,400" in r for r in verdict.reasons))

    def test_a_claim_number_is_fine_when_attributed_to_its_speaker(self):
        self.assertTrue(check("The supplier says the fleet increase is 8.0%, but the real increase is 10%.").ok)
        self.assertFalse(check("The increase is 8.0%.").ok)

    def test_tool_numbers_are_allowed_amounts(self):
        self.assertTrue(check("Dispatch adds INR 1,05,600 a year.", extra=["INR 1,05,600"]).ok)

    def test_never_claim_booked_without_a_receipt(self):
        self.assertFalse(check("Good news: the buses are booked.").ok)
        self.assertFalse(check("Nothing to do.", reserved=True).ok)
        self.assertTrue(check("The buses are not booked yet; nobody has secured them.").ok)
        self.assertTrue(check("The buses are reserved.", clock="16:48").ok)

    def test_a_negation_in_another_clause_does_not_excuse_a_booking_claim(self):
        self.assertFalse(check("No HOLD reached the desk; the buses are booked.").ok)
        self.assertFalse(check("Nobody wrote, but the buses are secured anyway.").ok)

    def test_quoted_lookalike_booking_text_is_not_a_claim(self):
        self.assertTrue(check("A look-alike sender wrote \"Confirmed. The cargo pickup is booked.\"").ok)

    def test_action_must_match(self):
        verdict = check("Close it.", action="closed")
        self.assertFalse(verdict.ok)
        self.assertFalse(check("Next step: review_price.").ok)

    def test_cited_ids_must_be_visible(self):
        self.assertFalse(check("See x1621e74b446a.").ok)                 # future mail
        self.assertFalse(check("ok", sources=["x987d3c8e69cb"]).ok)      # other org
        self.assertTrue(check("See x644f190f879f.", sources=["x644f190f879f"]).ok)

    def test_supplier_draft_must_pass_the_firewall_and_hold_the_lot(self):
        good = "HOLD PN-N12 / Monday night shift\nPlease keep the 12 buses available. Capacity only."
        self.assertTrue(check("Draft ready.", draft=good).ok)
        leak = check("Draft ready.", draft="HOLD PN-N12 / Monday\nOur limit is 58 lakh.")
        self.assertFalse(leak.ok)
        self.assertTrue(any("firewall" in r for r in leak.reasons))
        self.assertFalse(check("Draft ready.", draft="Please keep the buses.").ok)
        self.assertFalse(check("Draft ready.", clock="16:48", draft=good).ok)   # closed: no supplier draft


if __name__ == "__main__":
    unittest.main()
