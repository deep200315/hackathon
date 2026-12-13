"""Drafts per next action, the hash-chained ledger, and the idempotent simulated outbox."""
import unittest

from renew.drafts import drafts_for
from renew.firewall import check, secrets_for
from renew.ledger import Ledger
from renew.outbox import Outbox
from renew.scope import open_scope
from renew.workspace import Workspace
from tests import fixtures as fx
from tests.agent_support import LEENA, ORG, TASK, at, pilot


def scope_at(clock: str):
    return open_scope(pilot(), ORG, LEENA, TASK, at(clock))


def kinds(clock: str) -> dict:
    return {d.kind: d for d in drafts_for(scope_at(clock))}


def small(edit) -> Workspace:
    tables = fx.scenario()
    edit(tables)
    ws = Workspace()
    for name, rows in tables.items():
        for raw in rows:
            ws.add(name, raw)
    return ws


class DraftTests(unittest.TestCase):
    def test_1612_request_hold_reminds_arjun_and_drafts_a_capacity_only_hold(self):
        d = kinds("16:12")
        self.assertEqual(sorted(d), ["reminder", "supplier_hold"])
        self.assertEqual((d["reminder"].op, d["reminder"].ring, d["reminder"].to),
                         ("keep", "2026-12-14T15:15+05:30", "arjun.mehta.cceb75b3@tamarind.example"))
        hold = d["supplier_hold"]
        self.assertEqual((hold.audience, hold.to), ("supplier", "pune.nights@copperleaf.example"))
        self.assertTrue(hold.body.startswith("HOLD PN-N12 / "))
        self.assertIn("2026-12-15T17:00+05:30", hold.body)
        self.assertTrue(check(hold.subject + "\n" + hold.body, secrets_for(scope_at("16:12"))).ok)

    def test_1624_the_reminder_is_replaced_for_nisha(self):
        d = kinds("16:24")
        self.assertEqual((d["reminder"].op, d["reminder"].owner), ("replace", "xac8a486478f2"))
        self.assertIn("Nisha Paul", d["supplier_hold"].body)
        self.assertEqual(d["supplier_hold"].sender, "nisha.paul.09ec3b00@tamarind.example")

    def test_1643_review_price_shows_approved_figures_internally(self):
        d = kinds("16:43")
        self.assertIn("price_review", d)
        review = d["price_review"]
        self.assertEqual(review.audience, "internal")
        for text in ("xdbe476a463e2", "xeec63472343e", "INR 54,96,000", "4.09%", "still open"):
            self.assertIn(text, review.body)
        self.assertIn("supplier_hold", d)

    def test_1648_closed_summarises_evidence_and_cancels_the_reminder(self):
        d = kinds("16:48")
        self.assertEqual(sorted(d), ["cancel_reminder", "evidence_summary"])
        self.assertIn("x1621e74b446a", d["evidence_summary"].body)
        self.assertEqual(d["cancel_reminder"].op, "cancel")

    def test_pause_contact_has_no_supplier_draft(self):
        ws = small(lambda t: t["chat"].append(fx.chat("C1", "2026-12-14T16:00+05:30", "V", "Pause supplier contact now.")))
        d = {x.kind: x for x in drafts_for(open_scope(ws, fx.ORG, "L", "T", at("16:12")))}
        self.assertIn("pause_note", d)
        self.assertNotIn("supplier_hold", d)
        self.assertIn("C1", d["pause_note"].body)

    def test_escalate_never_claims_the_buses_are_secured(self):
        ws = small(lambda t: t["reminders"].append(fx.reminder("R1", "2026-12-14T15:00+05:30", "B",
                                                               "2026-12-14T15:15+05:30", "open")))
        d = {x.kind: x for x in drafts_for(open_scope(ws, fx.ORG, "L", "T", at("17:05")))}
        self.assertEqual(sorted(d), ["cancel_reminder", "escalation"])
        self.assertIn("not secured", d["escalation"].body)


class LedgerTests(unittest.TestCase):
    def test_chain_verifies_and_tampering_breaks_it(self):
        ledger = Ledger()
        for n in range(3):
            ledger.append("proposal", "p{}".format(n), "2026-12-14T16:12+05:30")
        self.assertEqual(ledger.verify()["ok"], True)
        entries = list(ledger.entries())
        entries[1] = entries[1]._replace(ref_id="evil")
        from renew.ledger import verify_chain
        self.assertEqual(verify_chain(entries)["broken_at"], 1)


class OutboxTests(unittest.TestCase):
    def test_replaying_the_same_request_adds_nothing(self):
        box = Outbox(Ledger())
        first = [box.propose(d, at("16:12")) for d in drafts_for(scope_at("16:12"))]
        again = [box.propose(d, at("16:12")) for d in drafts_for(scope_at("16:12"))]
        self.assertTrue(any(r.created for r in first))
        self.assertFalse(any(r.created for r in again))
        self.assertTrue(all("already" in r.message for r in again))
        self.assertEqual(len(box.visible(ORG, TASK, "reminder")), 1)

    def test_owner_change_replaces_the_one_reminder(self):
        box = Outbox(Ledger())
        box.seed_reminder(ORG, TASK, "x414554e45b39", "x3a55a8c76652", "2026-12-14T15:15+05:30")
        for clock in ("16:12", "16:24", "16:36", "16:24"):
            for d in drafts_for(scope_at(clock)):
                box.propose(d, at(clock))
        live = box.visible(ORG, TASK, "reminder")
        self.assertEqual([(p.owner, p.ring) for p in live], [("xac8a486478f2", "2026-12-14T15:15+05:30")])
        self.assertEqual(len(box.visible(ORG, TASK, "supplier_hold")), 1)

    def test_cancel_once(self):
        box = Outbox(Ledger())
        box.seed_reminder(ORG, TASK, "x414554e45b39", "x3a55a8c76652", "2026-12-14T15:15+05:30")
        results = [box.propose(d, at("16:48")) for d in drafts_for(scope_at("16:48"))] + \
                  [box.propose(d, at("17:01")) for d in drafts_for(scope_at("17:01"))]
        cancels = [r for r in results if r.proposal.kind == "cancel_reminder"]
        self.assertEqual([r.created for r in cancels], [True, False])
        self.assertEqual(box.visible(ORG, TASK, "reminder"), [])

    def test_every_proposal_is_stamped_and_logged(self):
        ledger = Ledger()
        box = Outbox(ledger)
        result = box.propose(drafts_for(scope_at("16:12"))[1], at("16:12"))
        self.assertIn("SIMULATION", result.proposal.stamp)
        self.assertGreaterEqual(len(ledger), 1)
        self.assertTrue(ledger.verify()["ok"])


if __name__ == "__main__":
    unittest.main()
