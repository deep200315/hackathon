"""'Can you check Sent?': every internal mail to a supplier address, with the first reason it failed."""
import unittest

from renew.forensics import delivery_check
from renew.scope import open_scope
from tests import fixtures as fx
from tests.agent_support import LEENA, ORG, TASK, at, pilot
from renew.workspace import Workspace


def check(clock: str) -> dict:
    return delivery_check(open_scope(pilot(), ORG, LEENA, TASK, at(clock)))


class PilotSentTests(unittest.TestCase):
    def test_at_1612_every_attempt_fails_and_there_is_no_receipt(self):
        result = check("16:12")
        self.assertIsNone(result["receipt"])
        codes = [(a["id"], a["code"]) for a in result["attempts"]]
        self.assertEqual(codes, [
            ("x1a9f7e83fac9", "not_delivered"),     # 15:27 draft
            ("xae6c6cc6e6b2", "not_delivered"),     # 15:32 bounced
            ("x79b73aca416f", "not_hold_for_lot"),  # 15:40 STATUS PN-N12
            ("xf95fe0476911", "not_hold_for_lot"),  # 15:43 HOLD PN-N12-B
            ("x4c1a9cfbfebc", "wrong_sender"),      # 15:48 analyst Kavya
            ("x5b4e22c39057", "wrong_desk"),        # 15:49 desk@copperleaf.example
        ])
        self.assertTrue(all(a["verdict"] == "failed" for a in result["attempts"]))

    def test_reasons_are_specific(self):
        reasons = {a["id"]: a["reason"] for a in check("16:12")["attempts"]}
        self.assertIn("draft", reasons["x1a9f7e83fac9"])
        self.assertIn("bounced", reasons["xae6c6cc6e6b2"])
        self.assertIn("STATUS", reasons["x79b73aca416f"])
        self.assertIn("PN-N12-B", reasons["xf95fe0476911"])
        self.assertIn("Kavya Rao", reasons["x4c1a9cfbfebc"])
        self.assertIn("Arjun Mehta", reasons["x4c1a9cfbfebc"])
        self.assertIn("desk@copperleaf.example", reasons["x5b4e22c39057"])
        self.assertIn("pune.nights@copperleaf.example", reasons["x5b4e22c39057"])

    def test_other_org_and_future_mail_never_appear(self):
        ids = {a["id"] for a in check("16:12")["attempts"]}
        self.assertNotIn("x987d3c8e69cb", ids)   # ZZ copy of a valid-looking HOLD
        self.assertNotIn("x1621e74b446a", ids)   # Nisha's HOLD at 16:47

    def test_at_1648_nishas_hold_is_the_receipt(self):
        result = check("16:48")
        self.assertEqual(result["receipt"], "x1621e74b446a")
        last = result["attempts"][-1]
        self.assertEqual((last["id"], last["verdict"], last["code"]), ("x1621e74b446a", "receipt", "ok"))
        self.assertIn("Nisha Paul", last["sender"])

    def test_summary_names_the_desk(self):
        self.assertIn("pune.nights@copperleaf.example", check("16:12")["summary"])
        self.assertIn("x1621e74b446a", check("16:48")["summary"])


def small(mails) -> Workspace:
    tables = fx.scenario()
    tables["mail"] += mails
    ws = Workspace()
    for name, rows in tables.items():
        for raw in rows:
            ws.add(name, raw)
    return ws


def hold(id, at_, sender="arjun@tamarind.example", body="HOLD PN-N12 / Monday night shift", to=fx.DESK,
         delivery="delivered"):
    return fx.mail(id, at_, sender, to, body, delivery)


class EdgeTests(unittest.TestCase):
    def codes(self, mails, clock="16:59"):
        scope = open_scope(small(mails), fx.ORG, "L", "T", at(clock))
        return [(a["id"], a["code"], a["verdict"]) for a in delivery_check(scope)["attempts"]]

    def test_before_task_creation_and_at_cutoff_are_outside_the_window(self):
        found = self.codes([hold("E1", "2026-12-12T08:59+05:30"), hold("E2", "2026-12-14T17:00+05:30")], "17:05")
        self.assertEqual(found, [("E1", "outside_window", "failed"), ("E2", "outside_window", "failed")])

    def test_first_reason_wins_in_order(self):
        # bounced AND wrong desk AND wrong lot: reported as not delivered
        found = self.codes([hold("E3", "2026-12-14T15:00+05:30", to="x@other.example", body="STATUS x",
                                 delivery="bounced")])
        self.assertEqual(found, [("E3", "not_delivered", "failed")])

    def test_lead_may_send_and_a_second_valid_mail_is_not_the_receipt(self):
        found = self.codes([hold("E4", "2026-12-14T15:00+05:30", sender="leena@tamarind.example"),
                            hold("E5", "2026-12-14T15:10+05:30")])
        self.assertEqual(found, [("E4", "ok", "receipt"), ("E5", "ok", "valid_later")])

    def test_unknown_sender_on_our_domain_is_listed_as_wrong_sender(self):
        found = self.codes([hold("E8", "2026-12-14T15:00+05:30", sender="ghost@tamarind.example")])
        self.assertEqual(found, [("E8", "wrong_sender", "failed")])

    def test_mail_to_internal_addresses_is_not_listed(self):
        self.assertEqual(self.codes([hold("E6", "2026-12-14T15:00+05:30", to="neha@tamarind.example")]), [])

    def test_receipt_agrees_with_the_engine(self):
        ws = small([hold("E7", "2026-12-14T15:00+05:30")])
        scope = open_scope(ws, fx.ORG, "L", "T", at("16:59"))
        self.assertEqual(delivery_check(scope)["receipt"], scope.row()["followup"]["receipt"])


if __name__ == "__main__":
    unittest.main()
