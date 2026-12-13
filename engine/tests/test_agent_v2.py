"""Agent v2: self-correcting replies, modes, the trajectory, memory tools and the privacy of the whole Reply."""
import json
import re
import unittest

from mira.agent import ask
from mira.llm import ModelTurn, ScriptedClient, ToolCall, Usage
from mira.session import Session
from mira.timeutil import parse_time
from tests.test_engine import BOARD_A, base, build, marshal, note, sheet, ticket_mail

NOTE_TEXT = "Wait by the blue kiosk"
GATE_Q = "Which gate for my shift bus?"
DESK = "Please ask the transport desk."
STILL = "We're still checking your gate. " + DESK
HEADS_UP = "Heads up: at 08:43 I told you Gate 4. That changed at 08:52 (new transport sheet)."
UPDATE = "Update: Gate 7 is now confirmed."
GATE_4 = "Go to Gate 4 on route R009. The transport sheet and the boarding marshal agree. Your bus leaves at 09:10."
GATE_7 = "Go to Gate 7 on route R009. The transport sheet and the boarding marshal agree. Your bus leaves at 09:10."
SENTENCE = "Sheet rev 5 (Gate 7) replaced rev 4 (Gate 4) at 08:52."
STORY_0853 = ("Sheet rev 4 (Gate 4) was posted at 08:20. Marshal rev 4 confirmed Gate 4 at 08:21. " + SENTENCE +
              " Marshal rev 4 expired at 08:52. Marshal rev 5 confirmed Gate 7 at 08:53.")
FUTURE_AND_FOREIGN = ("d6", "dzz")


def at(hhmm):
    return parse_time("2026-12-14T" + hhmm + "+05:30")


def story_session() -> Session:
    rows = [sheet("d1", 4, at="2026-12-14T08:20+05:30", gate=4),
            marshal("d2", 4, at="2026-12-14T08:21+05:30", gate=4, access_ends="2026-12-14T08:52+05:30"),
            sheet("d3", 5, at="2026-12-14T08:52+05:30", gate=7),
            marshal("d4", 5, at="2026-12-14T08:53+05:30", gate=7),
            sheet("d6", 8, at="2026-12-14T09:10+05:30", gate=4),
            sheet("dzz", 9, at="2026-12-14T08:30+05:30", gate=1, org="ZZ")]
    return Session(build(**base(mail=[ticket_mail("m1", BOARD_A)], dispatch=rows,
                                notes=[note("n1", "S1", NOTE_TEXT, "2026-12-14T08:41+05:30")])))


def say(s, hhmm, text=GATE_Q, client=None, mode="auto"):
    return ask(s.store, "TW", "mira@x", at(hhmm), text, client, s, mode)


def final(**fields):
    body = {"gate": None, "route": None, "sources": [], "message": "ok"}
    body.update(fields)
    return ModelTurn(json.dumps(body), [], Usage(100, 20))


def call(name, **args):
    return ModelTurn(None, [ToolCall(name, args)], Usage(80, 5))


def kinds(reply):
    return [step["kind"] for step in reply.trajectory]


class SelfCorrectionTest(unittest.TestCase):
    def test_mira_08_43_then_08_52_then_08_53_in_one_session(self):
        s = story_session()
        first = say(s, "08:43")
        self.assertEqual((first.text, first.corrections), (GATE_4, []))
        second = say(s, "08:52")
        self.assertEqual(second.text, HEADS_UP + " " + STILL)
        self.assertEqual([(c["kind"], c["was"], c["now"], c["because"], c["fact_id"]) for c in second.corrections],
                         [("correction", "Gate 4 at 08:43", "not confirmed", "sheet rev 5 posted 08:52", "d3")])
        self.assertEqual(second.corrections[0]["text"], HEADS_UP)
        again = say(s, "08:52")
        self.assertEqual((again.text, again.corrections), (STILL, []))
        third = say(s, "08:53")
        self.assertEqual(third.text, UPDATE + " " + GATE_7)
        self.assertEqual([(c["kind"], c["was"], c["now"], c["fact_id"]) for c in third.corrections],
                         [("update", "not confirmed at 08:52", "Gate 7", "d4")])
        self.assertEqual(say(s, "08:53").corrections, [])

    def test_episode_statuses_follow_the_story(self):
        s = story_session()
        for hhmm in ("08:43", "08:52", "08:52", "08:53"):
            say(s, hhmm)
        self.assertEqual([(e.claim.kind, e.status) for e in s.memory.episodes("TW", "S1")], [
            ("gate", "corrected"), ("no_gate", "corrected"), ("no_gate", "corrected"), ("gate", "current")])

    def test_the_correction_comes_first_and_the_rest_is_still_verified(self):
        s = story_session()
        say(s, "08:43")
        reply = say(s, "08:52")
        self.assertTrue(reply.verified)
        self.assertEqual(reply.decision, {"gate": None, "route": "R009", "state": "unconfirmed"})

    def test_a_note_question_does_not_consume_a_pending_gate_correction(self):
        s = story_session()
        say(s, "08:43")
        note_reply = say(s, "08:52", "what is my note?")
        self.assertEqual((note_reply.text, note_reply.corrections), ('Your note: "' + NOTE_TEXT + '".', []))
        self.assertEqual(say(s, "08:52").text, HEADS_UP + " " + STILL)

    def test_a_past_time_answer_is_history_and_is_never_corrected_later(self):
        s = story_session()
        past = say(s, "08:53", "what did the gate say at 8:43?")
        self.assertEqual(past.text, "As of 08:43: Gate 4 on route R009 (the transport sheet and the boarding marshal agreed).")
        self.assertEqual(say(s, "09:00").corrections, [])

    def test_forgetting_a_note_stops_any_later_notice_about_it(self):
        s = story_session()
        say(s, "08:50", "what is my note?")
        say(s, "08:54", "forget my note")
        reply = say(s, "08:55", "what is my note?")
        self.assertEqual((reply.text, reply.corrections), ("You have no note right now.", []))
        self.assertEqual(s.audit_leaks(), [])


class WhyAndReceiptTest(unittest.TestCase):
    def test_why_did_my_gate_change_is_answered_from_the_records_alone(self):
        reply = say(story_session(), "08:53", "Why did my gate change?")
        self.assertEqual(reply.text, "Here is what changed for your trip. " + STORY_0853)
        self.assertEqual((reply.path, reply.verified, reply.sources), ("rule", True, ["d1", "d2", "d3", "d4"]))
        self.assertEqual(reply.usage["calls"], 0)

    def test_the_story_at_08_44_does_not_know_about_08_52(self):
        reply = say(story_session(), "08:44", "why did my gate change?")
        self.assertEqual(reply.text, "Here is what changed for your trip. Sheet rev 4 (Gate 4) was posted at 08:20. "
                                     "Marshal rev 4 confirmed Gate 4 at 08:21.")

    def test_receipt_after_forget_names_the_ledger_entry_but_no_text(self):
        s = story_session()
        forgot = say(s, "08:54", "please forget my note")
        entry = [e for e in s.memory.ledger.entries() if e.kind == "forget"][0]
        reply = say(s, "08:55", "show me my deletion receipt")
        receipt = forgot.text.split("Receipt: ")[1].rstrip(".")
        self.assertEqual(reply.text, "Your note was forgotten at 08:54. Receipt {}: entry {} in the memory log (head {})."
                         .format(receipt, entry.seq, entry.hash[:12]))
        self.assertNotIn("kiosk", json.dumps(reply.to_json()))

    def test_receipt_without_a_forget(self):
        self.assertEqual(say(story_session(), "08:55", "my receipt please").text, "I have no deletion receipt for you.")


class TrajectoryTest(unittest.TestCase):
    def test_a_rules_reply_has_the_steps_in_order_with_exact_details(self):
        reply = say(story_session(), "08:43")
        self.assertEqual(kinds(reply), ["identity", "route", "correction_check", "memory_pack", "tool_call", "tool_result",
                                        "tool_call", "tool_result", "verify", "ledger", "final"])
        steps = reply.trajectory
        self.assertEqual([s["n"] for s in steps], list(range(1, 12)))
        self.assertEqual(steps[0]["detail"], {"staff": "S1", "alias": "a1"})
        self.assertEqual(steps[1]["detail"], {"path": "rule", "intent": "gate", "reason": "gate keywords, no time reference",
                                              "mode": "auto", "as_of": None})
        self.assertEqual(steps[4]["detail"], {"tool": "my_ticket", "args": {}})
        self.assertEqual(steps[7]["detail"]["result"]["agreed_gate"], 4)
        self.assertEqual(steps[8]["detail"], {"ok": True, "reasons": []})
        self.assertEqual(steps[10]["detail"], {"gate": 4, "state": "confirmed", "path": "rule", "verified": True,
                                               "abstained": False})
        self.assertEqual(steps[9]["detail"]["appended"], [{"seq": 9, "kind": "episode", "ref_id": s_id(reply)}])

    def test_every_duration_is_nonnegative_and_starts_never_go_backwards(self):
        steps = say(story_session(), "08:43").trajectory
        self.assertTrue(all(s["duration_ms"] >= 0 for s in steps))
        self.assertEqual([s["started_ms"] for s in steps], sorted(s["started_ms"] for s in steps))

    def test_a_model_reply_adds_model_call_and_model_draft_steps_with_tokens(self):
        client = ScriptedClient([call("gate_status"), final(gate=7, route="R009", sources=["d3", "d4"], message="Gate 7.")])
        reply = say(story_session(), "08:53", "Which door should I head to for the coach?", client)
        self.assertEqual(kinds(reply), ["identity", "route", "correction_check", "memory_pack", "model_call", "tool_call",
                                        "tool_result", "model_call", "model_draft", "verify", "ledger", "final"])
        self.assertEqual([s.get("tokens") for s in reply.trajectory if s["kind"] == "model_call"],
                         [{"in": 80, "out": 5}, {"in": 100, "out": 20}])
        draft = [s for s in reply.trajectory if s["kind"] == "model_draft"][0]
        self.assertEqual(draft["detail"], {"gate": 7, "route": "R009", "sources": ["d3", "d4"], "message": "Gate 7."})

    def test_a_failed_verification_adds_a_fallback_step(self):
        client = ScriptedClient([final(gate=9, route="R009", sources=["d3"], message="Gate 9!")])
        reply = say(story_session(), "08:53", "Which door should I head to for the coach?", client)
        self.assertEqual(kinds(reply)[-4:], ["verify", "fallback", "ledger", "final"])
        self.assertEqual([s for s in reply.trajectory if s["kind"] == "fallback"][0]["detail"],
                         {"gate": 7, "abstained": False})
        self.assertEqual(reply.text, GATE_7)

    def test_an_unknown_rider_gets_identity_ledger_and_final_only(self):
        s = story_session()
        reply = ask(s.store, "TW", "nobody@x", at("08:43"), GATE_Q, None, s)
        self.assertEqual(kinds(reply), ["identity", "ledger", "final"])
        self.assertEqual((reply.corrections, reply.context["packed"], s.memory.episodes("TW", "S1")), ([], [], []))

    def test_the_note_text_never_enters_the_trajectory_even_when_visible(self):
        reply = say(story_session(), "08:50", "what is my note?")
        result = [s for s in reply.trajectory if s["kind"] == "tool_result"][-1]["detail"]["result"]
        self.assertEqual(result, {"id": "n1", "sources": ["n1"], "text_words": 5})
        self.assertNotIn("kiosk", json.dumps(reply.trajectory))


def s_id(reply):
    return [e for e in reply.trajectory if e["kind"] == "ledger"][0]["detail"]["appended"][0]["ref_id"]


class ContextAndFieldsTest(unittest.TestCase):
    def test_the_context_summary_lists_ids_kinds_tokens_and_the_budget(self):
        reply = say(story_session(), "08:53")
        ids = [i["id"] for i in reply.context["packed"]]
        self.assertEqual(ids, ["S1", "m1", "gate_state", "d4", "d3", "d2", "d1", "n1"])
        self.assertEqual((reply.context["budget"], reply.context["dropped"]), (600, []))
        self.assertEqual(reply.context["used"], sum(i["tokens"] for i in reply.context["packed"]))
        self.assertEqual(reply.context["packed"][0], {"id": "S1", "kind": "identity", "tokens": 14})

    def test_the_new_fields_for_a_rules_reply(self):
        s = story_session()
        reply = say(s, "08:43")
        self.assertEqual((reply.mode, reply.model, reply.model_unavailable, reply.ledger_head),
                         ("auto", None, False, s.memory.ledger.head))
        self.assertTrue(s.memory.ledger.verify()["ok"])

    def test_the_ledger_head_moves_when_an_episode_is_recorded(self):
        s = story_session()
        before = s.memory.ledger.head
        self.assertNotEqual(say(s, "08:43").ledger_head, before)

    def test_to_json_is_json_safe_and_has_every_field(self):
        raw = say(story_session(), "08:52").to_json()
        self.assertEqual(sorted(raw), sorted([
            "text", "decision", "sources", "path", "trace", "usage", "verified", "abstained", "trajectory",
            "corrections", "context", "mode", "model", "ledger_head", "model_unavailable"]))
        json.dumps(raw)

    def test_the_string_trace_is_kept_and_notes_a_correction_only_when_there_is_one(self):
        s = story_session()
        self.assertEqual(say(s, "08:43").trace, [
            "tool whoami() -> staff S1 via alias a1", "route: rule/gate (gate keywords, no time reference)",
            "tool my_ticket() -> ids [m1]", "tool gate_status() -> state confirmed, ids [d1, d2]", "verify: ok"])
        self.assertIn("correction (correction): was Gate 4 at 08:43, now not confirmed because sheet rev 5 posted "
                      "08:52 [d3]", say(s, "08:52").trace)


class ModeTest(unittest.TestCase):
    def test_ai_mode_sends_a_gate_question_to_the_model_and_names_the_model(self):
        client = ScriptedClient([call("gate_status"), final(gate=4, route="R009", sources=["d1", "d2"], message="Gate 4.")])
        reply = say(story_session(), "08:43", GATE_Q, client, "ai")
        self.assertEqual((reply.path, reply.mode, reply.model, reply.text, reply.verified),
                         ("model", "ai", "scripted", "Gate 4.", True))
        self.assertEqual(len(client.requests), 2)

    def test_the_packed_context_travels_with_the_first_user_message(self):
        client = ScriptedClient([final(message=STILL)])
        say(story_session(), "08:43", GATE_Q, client, "ai")
        first = client.requests[0][1][0]["text"]
        self.assertIn('"id": "gate_state"', first)
        self.assertIn(GATE_Q, first)

    def test_ai_mode_still_keeps_forget_and_receipt_on_the_rule_path(self):
        client = ScriptedClient([final()])
        reply = say(story_session(), "08:54", "please forget my note", client, "ai")
        self.assertEqual((reply.path, reply.model, len(client.requests)), ("rule", None, 0))

    def test_ai_mode_without_a_model_answers_by_the_rules_and_says_so(self):
        reply = say(story_session(), "08:43", GATE_Q, None, "ai")
        self.assertEqual((reply.text, reply.path, reply.model_unavailable, reply.model), (GATE_4, "rule", True, None))

    def test_rules_mode_never_calls_the_model(self):
        client = ScriptedClient([final()])
        reply = say(story_session(), "08:43", "Which door should I head to for the coach?", client, "rules")
        self.assertEqual((len(client.requests), reply.model, reply.text, reply.mode),
                         (0, None, "I can't answer that offline; please ask the transport desk.", "rules"))

    def test_auto_mode_is_the_old_behaviour(self):
        client = ScriptedClient([final()])
        self.assertEqual(say(story_session(), "08:43", GATE_Q, client).path, "rule")
        self.assertEqual(len(client.requests), 0)

    def test_an_unknown_mode_is_refused(self):
        with self.assertRaises(ValueError):
            say(story_session(), "08:43", GATE_Q, None, "turbo")

    def test_the_verifier_still_overrides_a_wrong_gate_in_ai_mode(self):
        client = ScriptedClient([final(gate=4, route="R009", sources=["d1"], message="Gate 4 for you.")])
        reply = say(story_session(), "08:53", GATE_Q, client, "ai")
        self.assertEqual((reply.text, reply.verified), (GATE_7, False))


class AiCorrectionsTest(unittest.TestCase):
    def after_first_answer(self):
        s = story_session()
        say(s, "08:43")
        return s

    def test_a_model_that_omits_the_correction_gets_it_added_once_at_the_front(self):
        client = ScriptedClient([call("gate_status"), final(message=STILL)])
        reply = say(self.after_first_answer(), "08:52", GATE_Q, client, "ai")
        self.assertEqual((reply.text, reply.verified), (HEADS_UP + " " + STILL, True))
        self.assertIn("correction sentence added to the reply", reply.trace)

    def test_a_model_that_includes_the_sentence_verbatim_does_not_duplicate_it(self):
        client = ScriptedClient([call("gate_status"), final(message=HEADS_UP + " " + STILL)])
        reply = say(self.after_first_answer(), "08:52", GATE_Q, client, "ai")
        self.assertEqual(reply.text, HEADS_UP + " " + STILL)
        self.assertEqual(reply.text.count("Heads up"), 1)

    def test_the_open_correction_is_given_to_the_model_as_packed_data(self):
        client = ScriptedClient([final(message=STILL)])
        say(self.after_first_answer(), "08:52", GATE_Q, client, "ai")
        self.assertIn(HEADS_UP, client.requests[0][1][0]["text"])

    def test_a_model_that_rewrites_the_old_gate_outside_the_sentence_is_stopped(self):
        client = ScriptedClient([final(message="Earlier Gate 4, but now check with the desk.")])
        reply = say(self.after_first_answer(), "08:52", GATE_Q, client, "ai")
        self.assertEqual((reply.verified, reply.text), (False, HEADS_UP + " I can't confirm that. " + DESK))


class AiHistoryTest(unittest.TestCase):
    def test_the_model_calls_why_did_it_change_then_answers_with_the_story(self):
        message = "Gate 7 on route R009 now. " + SENTENCE
        client = ScriptedClient([call("why_did_it_change"),
                                 final(gate=7, route="R009", sources=["d3", "d4", "d1"], message=message)])
        reply = say(story_session(), "08:53", "Why did my gate change?", client, "ai")
        self.assertEqual((reply.path, reply.text, reply.verified), ("model", message, True))
        tool_result = client.requests[1][1][-1]
        self.assertEqual((tool_result["name"], tool_result["result"]["story"][2]), ("why_did_it_change", SENTENCE))
        self.assertEqual([k for k in kinds(reply) if k.startswith("tool")], ["tool_call", "tool_result"])

    def test_naming_the_old_gate_as_an_instruction_is_still_stopped(self):
        client = ScriptedClient([call("why_did_it_change"),
                                 final(gate=7, route="R009", sources=["d3"], message="Go to Gate 4. " + SENTENCE)])
        reply = say(story_session(), "08:53", "Why did my gate change?", client, "ai")
        self.assertEqual((reply.verified, reply.text), (False, GATE_7))

    def test_the_model_may_recall_what_chief_said_before(self):
        s = story_session()
        say(s, "08:43")
        client = ScriptedClient([call("recall_my_history"), final(message=STILL)])
        reply = say(s, "08:52", GATE_Q, client, "ai")
        result = client.requests[1][1][-1]["result"]
        self.assertEqual([(e["claim"]["kind"], e["status"]) for e in result["episodes"]], [("gate", "stale")])
        self.assertTrue(reply.verified)

    def test_the_model_cannot_use_the_receipt_or_forget_tools(self):
        client = ScriptedClient([call("memory_receipt"), call("forget_my_note"), final()])
        say(story_session(), "08:53", "Which door should I head to for the coach?", client, "ai")
        self.assertEqual(client.requests[1][1][-1]["result"], {"error": "tool not available to the model: memory_receipt"})
        self.assertEqual(client.requests[2][1][-1]["result"], {"error": "tool not available to the model: forget_my_note"})


class PrivacyTest(unittest.TestCase):
    def test_nothing_future_foreign_or_forgotten_is_in_any_part_of_any_reply(self):
        s = story_session()
        replies_ = [say(s, "08:43"), say(s, "08:52"), say(s, "08:53"), say(s, "08:53", "Why did my gate change?"),
                    say(s, "08:54", "what is my note?"), say(s, "08:54", "forget my note"),
                    say(s, "08:55", "what is my note?"), say(s, "08:55", "what did my note say at 8:43?"),
                    say(s, "08:55", "my deletion receipt"), say(s, "08:56", GATE_Q)]
        for reply in replies_[5:]:
            self.assertNotIn("kiosk", json.dumps(reply.to_json()).lower())
        for reply in replies_:
            raw = json.dumps(reply.to_json())
            for banned in FUTURE_AND_FOREIGN:
                self.assertIsNone(re.search(r"\b" + banned + r"\b", raw), banned)
        self.assertEqual(s.audit_leaks(), [])

    def test_a_model_draft_that_quotes_a_forgotten_note_never_reaches_the_trajectory(self):
        s = story_session()
        say(s, "08:54", "forget my note")
        client = ScriptedClient([final(message="Your note said: wait by the blue kiosk.")])
        reply = say(s, "08:55", "Which door should I head to for the coach?", client)
        self.assertFalse(reply.verified)
        raw = json.dumps(reply.to_json()).lower()
        self.assertNotIn("kiosk", raw)
        self.assertEqual(s.audit_leaks(), [])

    def test_the_whole_future_story_stays_out_of_the_model_prompt_and_packed_context(self):
        client = ScriptedClient([call("why_did_it_change"), final(message="ok")])
        s = story_session()
        say(s, "08:44", "Why did my gate change?", client, "ai")
        everything = "\n".join(e.text for e in s.log)
        for banned in ("d3", "d4", "d6", "dzz"):
            self.assertIsNone(re.search(r"\b" + banned + r"\b", everything), banned)


if __name__ == "__main__":
    unittest.main()
