"""Workspace (records plus display fields) and Scope (the access check runs first)."""
import unittest

from renew.scope import AccessDenied, open_scope
from tests.agent_support import ARJUN, KAVYA_ANALYST, LEENA, ORG, TASK, at, pilot


class WorkspaceTests(unittest.TestCase):
    def test_people_have_names_roles_and_emails(self):
        ws = pilot()
        arjun = ws.person(ORG, ARJUN)
        self.assertEqual((arjun.name, arjun.role, arjun.email),
                         ("Arjun Mehta", "buyer", "arjun.mehta.cceb75b3@tamarind.example"))
        self.assertEqual(ws.label(ORG, ARJUN), "Arjun Mehta (buyer, x3a55a8c76652)")
        self.assertEqual(ws.person_by_email(ORG, "LEENA.DAS.E46014DC@tamarind.example").id, LEENA)
        self.assertIsNone(ws.person_by_email(ORG, "kavya.rao@copperleaf.example"))

    def test_display_fields_the_engine_does_not_keep(self):
        ws = pilot()
        self.assertEqual(ws.field("tasks", ORG, TASK, "title"), "Confirm bus reservation with Kavya")
        self.assertEqual(ws.field("mail", ORG, "x5170b7ac74cd", "subject"), "RE: Night buses")
        self.assertIsNone(ws.field("mail", "ZZ", "x5170b7ac74cd", "subject"))

    def test_questions_are_kept(self):
        self.assertEqual(len(pilot().questions), 121)

    def test_identical_duplicate_adds_nothing(self):
        from tests.agent_support import fresh_pilot
        ws = fresh_pilot()
        raw = dict(ws.raw("chat", ORG, "x20a4d1b797a0"))
        self.assertFalse(ws.add("chat", raw))


class ScopeTests(unittest.TestCase):
    def test_lead_with_a_grant_sees_the_room_up_to_question_time_only(self):
        scope = open_scope(pilot(), ORG, LEENA, TASK, at("16:12"))
        ids = {m.id for m in scope.mails()}
        self.assertIn("x5170b7ac74cd", ids)          # 16:01, visible
        self.assertNotIn("x1621e74b446a", ids)       # 16:47, the future
        self.assertNotIn("x987d3c8e69cb", ids)       # org ZZ, same room name
        self.assertEqual(scope.room, "room0d8cfacf8903")

    def test_revoked_analyst_gets_no_scope(self):
        with self.assertRaises(AccessDenied):
            open_scope(pilot(), ORG, KAVYA_ANALYST, TASK, at("16:12"))

    def test_other_org_and_unknown_task_are_denied(self):
        for org, task in (("ZZ", TASK), (ORG, "nope")):
            with self.assertRaises(AccessDenied):
                open_scope(pilot(), org, LEENA, task, at("16:12"))

    def test_answer_at_an_earlier_time_and_never_the_future(self):
        scope = open_scope(pilot(), ORG, LEENA, TASK, at("16:24"))
        self.assertEqual(scope.row(at("16:12"))["followup"]["owner"], ARJUN)
        self.assertNotEqual(scope.row()["followup"]["owner"], ARJUN)
        with self.assertRaises(ValueError):
            scope.row(at("16:25"))

    def test_visible_ids_cover_room_records_and_org_staff(self):
        scope = open_scope(pilot(), ORG, LEENA, TASK, at("16:12"))
        visible = scope.visible_ids()
        self.assertIn("x644f190f879f", visible)
        self.assertIn("xd45d4a1e193d", visible)
        self.assertIn(ARJUN, visible)
        self.assertNotIn("x35ec18e5b3f6", visible)   # quote r3 recorded 16:26
        self.assertNotIn("x987d3c8e69cb", visible)


if __name__ == "__main__":
    unittest.main()
