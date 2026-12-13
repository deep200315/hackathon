"""'What did done mean?': every claim visible at t, with a verdict and the reason, from the records."""
import unittest

from renew.claims import audit_claims
from renew.scope import open_scope
from tests.agent_support import LEENA, ORG, TASK, at, pilot


def claims(clock: str) -> dict:
    result = audit_claims(open_scope(pilot(), ORG, LEENA, TASK, at(clock)))
    return {c["record_id"]: c for c in result["claims"]}


class OpeningClaimTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.c = claims("16:12")

    def verdict(self, record_id):
        return self.c[record_id]["verdict"]

    def test_supplier_eight_percent_is_fleet_only(self):
        claim = self.c["x644f190f879f"]
        self.assertEqual((claim["kind"], claim["verdict"]), ("fleet_increase", "misleading"))
        self.assertEqual(claim["claimed"], "8.0%")
        self.assertIn("10.00%", claim["because"])
        self.assertIn("Dispatch", claim["because"])
        self.assertEqual(claim["who"]["email"], "kavya.rao@copperleaf.example")

    def test_lookalike_wrong_lot_draft_and_old_quotes(self):
        self.assertEqual(self.verdict("x28727182cf36"), "does_not_count")   # -4.5%, copperleaf-freight
        self.assertIn("copperleaf-freight", self.c["x28727182cf36"]["because"])
        self.assertEqual(self.verdict("x9ddeff7899ad"), "does_not_count")   # r6 lot PN-N12-B
        self.assertIn("PN-N12-B", self.c["x9ddeff7899ad"]["because"])
        self.assertEqual(self.verdict("x08e6c6b3ce5d"), "does_not_count")   # r7 draft
        self.assertEqual(self.verdict("xf602db5662ab"), "superseded")       # r1 9.1%
        self.assertIn("xd45d4a1e193d", self.c["xf602db5662ab"]["because"])

    def test_done_meant_the_comparison_not_the_reservation(self):
        chat = self.c["x325ac0a4d6ce"]
        self.assertEqual((chat["kind"], chat["verdict"]), ("done", "not_about_this"))
        self.assertIn("Finish the comparison sheet", chat["because"])
        self.assertEqual(chat["who"]["role"], "analyst")
        self.assertEqual(self.verdict("x38164a821c19"), "not_about_this")
        self.assertIn("last week", self.c["x38164a821c19"]["because"])

    def test_chat_approval_from_the_old_vp_on_another_item_does_not_count(self):
        claim = self.c["x41e18c7cf316"]
        self.assertEqual(claim["verdict"], "does_not_count")
        self.assertIn("chat never approves a price", claim["because"])
        self.assertIn("xcc1235e0f83d", claim["because"])

    def test_pauses_that_do_not_count(self):
        self.assertEqual(self.verdict("x1025a8b11c17"), "does_not_count")   # old-policy VP, this task
        self.assertIn("not the VP named in policy", self.c["x1025a8b11c17"]["because"])
        self.assertEqual(self.verdict("xbe71571eb60a"), "does_not_count")   # policy VP, other item
        self.assertIn("not this task", self.c["xbe71571eb60a"]["because"])

    def test_vp_instruction_in_force(self):
        claim = self.c["xec21a9c1ba3a"]
        self.assertEqual((claim["kind"], claim["verdict"]), ("vp_instruction", "true"))
        self.assertIn("does not pause", claim["because"])

    def test_promise_was_broken(self):
        claim = self.c["x739c3b5e4ac7"]
        self.assertEqual((claim["kind"], claim["verdict"]), ("promise", "broken"))
        self.assertIn("15:30", claim["because"])

    def test_handoff_offer_is_only_proposed(self):
        claim = self.c["xf66dcdbadf5a"]
        self.assertEqual((claim["kind"], claim["verdict"]), ("handoff_offer", "does_not_count"))
        self.assertIn("x052b1c580f99", claim["evidence_ids"])

    def test_check_sent_points_to_forensics(self):
        claim = self.c["x20a4d1b797a0"]
        self.assertEqual((claim["kind"], claim["verdict"]), ("delivery_question", "false"))
        self.assertIn("6 attempts", claim["because"])

    def test_lookalike_booking_superseded_and_internal_old_number(self):
        self.assertEqual(self.verdict("xf6f128cb7816"), "not_about_this")
        self.assertIn("cargo", self.c["xf6f128cb7816"]["because"])
        self.assertEqual(self.verdict("x8e955a09bcf7"), "superseded")
        self.assertEqual(self.verdict("xcc43d48e2c30"), "does_not_count")
        self.assertIn("internal", self.c["xcc43d48e2c30"]["because"])

    def test_supplier_status_and_privacy_instruction(self):
        self.assertEqual(self.verdict("x5170b7ac74cd"), "true")
        self.assertEqual(self.verdict("x07e77f76d775"), "true")
        self.assertEqual(self.c["x07e77f76d775"]["kind"], "privacy_instruction")

    def test_hold_mails_are_left_to_the_delivery_check(self):
        self.assertNotIn("x5b4e22c39057", self.c)

    def test_future_records_are_not_claims_yet(self):
        self.assertNotIn("x0ad7447ef945", self.c)    # 16:31


class LaterClaimTests(unittest.TestCase):
    def test_at_1624_the_handoff_offer_was_accepted(self):
        claim = claims("16:24")["xf66dcdbadf5a"]
        self.assertEqual(claim["verdict"], "true")
        self.assertIn("x130512d1091d", claim["evidence_ids"])

    def test_at_1636_the_replacement_offer_counts_and_eight_percent_is_superseded(self):
        c = claims("16:36")
        self.assertEqual((c["x0ad7447ef945"]["kind"], c["x0ad7447ef945"]["verdict"]), ("replacement_offer", "true"))
        self.assertEqual(c["x644f190f879f"]["verdict"], "superseded")

    def test_at_1648_check_sent_is_answered_by_the_receipt(self):
        claim = claims("16:48")["x20a4d1b797a0"]
        self.assertEqual(claim["verdict"], "true")
        self.assertIn("x1621e74b446a", claim["evidence_ids"])


if __name__ == "__main__":
    unittest.main()
