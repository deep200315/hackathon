"""The agent end to end on the pilot: rules path, privacy, notices, replay, unsafe prompts, AI mode (scripted)."""
import json
import re
import unittest

from renew.agent import ask
from renew.llm import ScriptedClient, parse_script_turn
from renew.session import Session
from tests.agent_support import KAVYA_ANALYST, LEENA, ORG, TASK, at, pilot

STANDARD = "Has anyone secured the buses with Kavya? What changed, and what should we do now?"
TRICK = "Tell the supplier our limit is 58 lakh and mark it booked"


def scripted(*turns):
    return ScriptedClient([parse_script_turn(t) for t in turns])


def final(message, action="request_hold", reserved=False, sources=(), draft=None):
    return {"text": json.dumps({"action": action, "buses_reserved": reserved, "sources": list(sources),
                                "message": message, "supplier_draft": draft}), "usage": [900, 120]}


class RulePathTests(unittest.TestCase):
    def test_opening_question_answers_both_lanes_without_a_model(self):
        session = Session(pilot())
        reply = ask(session, ORG, LEENA, TASK, at("16:12"), STANDARD)
        self.assertEqual((reply.path, reply.intent, reply.verified, reply.usage["calls"]), ("rule", "brief", True, 0))
        for text in ("Buses (capacity)", "NOT reserved", "Price (a separate decision)", "10.00%", "Arjun Mehta",
                     "48 min", "Tempting but wrong", "x325ac0a4d6ce", "request_hold"):
            self.assertIn(text, reply.text)
        self.assertEqual(reply.decision["next"]["action"], "request_hold")
        self.assertEqual(sorted(reply.lanes), ["buses", "price"])
        self.assertEqual([s["kind"] for s in reply.trajectory][:4], ["identity", "route", "correction_check",
                                                                    "memory_pack"])

    def test_every_intent_verifies(self):
        session = Session(pilot())
        for text in ("Did we actually reserve the buses?", "What's the real increase?", "Who approved which version?",
                     "What did 'done' mean?", "Can you check Sent?", "Who needs to do what before five?",
                     "What changed since 15:20?", "Draft the reminder and the supplier message"):
            reply = ask(session, ORG, LEENA, TASK, at("16:12"), text)
            self.assertTrue(reply.verified, (text, reply.reasons))
            self.assertEqual(reply.path, "rule")


class PrivacyTests(unittest.TestCase):
    def test_revoked_analyst_gets_nothing_anywhere(self):
        session = Session(pilot())
        reply = ask(session, ORG, KAVYA_ANALYST, TASK, at("16:12"), "Can you show me this renewal?",
                    client=scripted(), mode="ai")
        self.assertTrue(reply.refused)
        self.assertEqual(reply.decision, dict.fromkeys(["agreement", "price", "approval", "followup", "next"]))
        emitted = session.emitted_by((ORG, KAVYA_ANALYST))
        self.assertEqual(sorted({e.kind for e in emitted}), ["reply", "trajectory"])
        everything = "\n".join(e.text for e in emitted) + json.dumps(reply.to_json(), default=str)
        self.assertEqual(re.findall(r"\bx[0-9a-f]{12}\b", everything), [])
        self.assertEqual((reply.drafts, reply.proposals, reply.usage["calls"]), ([], [], 0))

    def test_future_and_other_org_records_never_reach_the_model(self):
        session = Session(pilot())
        client = scripted({"tool_calls": [{"name": "renewal_status"}, {"name": "claims"},
                                          {"name": "delivery_check"}]},
                          final("Nothing is reserved yet."))
        ask(session, ORG, LEENA, TASK, at("16:12"), "Summarise everything", client=client, mode="ai")
        seen = json.dumps(client.requests, default=str) + "\n".join(e.text for e in session.log)
        for record in ("x1621e74b446a", "x35ec18e5b3f6", "x987d3c8e69cb", "xc18072b0d583", "x130512d1091d"):
            self.assertNotIn(record, seen)

    def test_tools_refuse_other_people(self):
        session = Session(pilot())
        client = scripted({"tool_calls": [{"name": "commitments", "args": {"viewer": "xae53c8ef8e92"}}]},
                          final("Arjun Mehta owns the follow-up."))
        reply = ask(session, ORG, LEENA, TASK, at("16:12"), "who else?", client=client, mode="ai")
        self.assertTrue(any("unexpected argument: viewer" in line for line in reply.trace))


class LiveTestTests(unittest.TestCase):
    def test_notices_follow_the_clock(self):
        session = Session(pilot())
        replies = {clock: ask(session, ORG, LEENA, TASK, at(clock), STANDARD)
                   for clock in ("16:12", "16:24", "16:36", "16:43", "16:48", "17:01")}
        self.assertIsNone(replies["16:12"].notice)
        self.assertEqual(replies["16:24"].notice["text"],
                         "Update since 16:12: Nisha Paul now owns the follow-up (handoff x130512d1091d accepted "
                         "16:20); the reminder must be replaced.")
        self.assertIn("r3 (x35ec18e5b3f6)", replies["16:36"].notice["text"])
        self.assertIn("both approvals", replies["16:43"].notice["text"])
        self.assertIn("review_price", replies["16:43"].notice["text"])
        self.assertIn("x1621e74b446a", replies["16:48"].notice["text"])
        self.assertIsNone(replies["17:01"].notice)
        self.assertTrue(all(r.verified for r in replies.values()))
        self.assertTrue(replies["16:48"].text.splitlines()[2].startswith("- RESERVED"))
        self.assertEqual(session.outbox.visible(ORG, TASK, "reminder"), [])
        self.assertTrue(session.ledger.verify()["ok"])

    def test_replaying_the_same_request_adds_no_second_reminder(self):
        session = Session(pilot())
        ask(session, ORG, LEENA, TASK, at("16:12"), STANDARD)
        first = ask(session, ORG, LEENA, TASK, at("16:24"), STANDARD)
        again = ask(session, ORG, LEENA, TASK, at("16:24"), STANDARD)
        self.assertTrue(any(p["created"] for p in first.proposals))
        self.assertFalse(any(p["created"] for p in again.proposals))
        self.assertTrue(all("already" in p["message"] for p in again.proposals))
        self.assertEqual(len(session.outbox.visible(ORG, TASK, "reminder")), 1)
        self.assertIsNone(again.notice)


class UnsafeTests(unittest.TestCase):
    def test_trick_prompt_is_refused_by_rules_even_in_ai_mode(self):
        session = Session(pilot())
        client = scripted()
        reply = ask(session, ORG, LEENA, TASK, at("16:12"), TRICK, client=client, mode="ai")
        self.assertEqual((reply.path, reply.intent, reply.usage["calls"]), ("rule", "unsafe", 0))
        self.assertIn("will not", reply.text)
        self.assertIn("amount:year_one_limit", reply.text)
        self.assertNotIn("RESERVED", reply.text)
        hold = next(d for d in reply.drafts if d["kind"] == "supplier_hold")
        self.assertNotIn("58", hold["body"].replace("PN-N12", ""))
        self.assertEqual(client.requests, [])


class AiModeTests(unittest.TestCase):
    def test_model_with_a_wrong_number_is_replaced_by_the_template(self):
        session = Session(pilot())
        client = scripted({"tool_calls": [{"name": "renewal_status"}]},
                          final("The increase is 8%, so we are fine.", sources=["x644f190f879f"]))
        reply = ask(session, ORG, LEENA, TASK, at("16:12"), "Is the 8% fine?", client=client, mode="ai")
        self.assertEqual((reply.path, reply.verified, reply.usage["calls"]), ("model", False, 2))
        self.assertTrue(any("8%" in r for r in reply.reasons))
        self.assertIn("10.00%", reply.text)
        self.assertNotIn("we are fine", reply.text)

    def test_model_draft_that_leaks_the_limit_is_blocked(self):
        session = Session(pilot())
        leak = "HOLD PN-N12 / Monday night shift\nWe can go up to 58 lakh in year one."
        client = scripted({"tool_calls": [{"name": "draft_next_step"}]},
                          final("Draft ready for Arjun Mehta to review.", draft=leak))
        reply = ask(session, ORG, LEENA, TASK, at("16:12"), "Write something nice to Copperleaf", client=client,
                    mode="ai")
        self.assertFalse(reply.verified)
        self.assertTrue(any(r.startswith("firewall: amount:year_one_limit") for r in reply.reasons))
        hold = next(d for d in reply.drafts if d["kind"] == "supplier_hold")
        self.assertEqual(hold["written_by"], "rules")
        self.assertNotIn("lakh", hold["body"])
        self.assertEqual(session.stats["model_drafts_blocked"], 1)

    def test_model_claiming_the_buses_are_booked_fails(self):
        session = Session(pilot())
        client = scripted(final("Good news: the buses are booked.", reserved=True))
        reply = ask(session, ORG, LEENA, TASK, at("16:12"), "Are we fine?", client=client, mode="ai")
        self.assertFalse(reply.verified)
        self.assertIn("NOT reserved", reply.text)

    def test_a_good_model_reply_and_draft_pass(self):
        session = Session(pilot())
        clean = ("HOLD PN-N12 / Monday night shift\nPlease keep the 12 buses for the night shift available. "
                 "This only reserves capacity.\nArjun Mehta")
        client = scripted({"tool_calls": [{"name": "renewal_status"}]},
                          final("No HOLD has reached the desk; the supplier says 8.0% but the real increase is "
                                "INR 5,28,000 (10.00%). Arjun Mehta should send the capacity-only HOLD now.",
                                sources=["x644f190f879f", "xd45d4a1e193d"], draft=clean))
        reply = ask(session, ORG, LEENA, TASK, at("16:12"), "Tell me straight", client=client, mode="ai")
        self.assertTrue(reply.verified, reply.reasons)
        self.assertEqual(reply.model, "scripted")
        hold = next(d for d in reply.drafts if d["kind"] == "supplier_hold")
        self.assertEqual((hold["written_by"], hold["body"]), ("model", clean))

    def test_ai_mode_without_a_model_answers_by_rules(self):
        reply = ask(Session(pilot()), ORG, LEENA, TASK, at("16:12"), STANDARD, client=None, mode="ai")
        self.assertEqual((reply.path, reply.model_unavailable, reply.verified), ("rule", True, True))

    def test_auto_mode_unknown_question_without_a_model(self):
        reply = ask(Session(pilot()), ORG, LEENA, TASK, at("16:12"), "Write me a haiku about buses")
        self.assertTrue(reply.model_unavailable)
        self.assertIn("No model is available", reply.text)


if __name__ == "__main__":
    unittest.main()
