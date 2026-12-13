"""Quirks seen with live gemini-2.5-flash-lite, reproduced with ScriptedClient (no network).

1. Empty final turns (no text, no tool call): nudge once, then the template.
2. Prose finals (no JSON): the message is verified like any other; the action and booking state come from the
   engine and a supplier draft is never taken from prose.
3. Field names in sources: dropped with a trace note; a real-looking id the viewer cannot see still fails.
4. Token waste: compact tool results for the model, a lean packed context, no repeated large results.
"""
import json
import tempfile
import unittest
from pathlib import Path

from renew.agent import NUDGE, SYSTEM_PROMPT, ask
from renew.llm import CachedClient, GeminiClient, ModelTurn, ScriptedClient, Usage, parse_script_turn
from renew.session import Session
from tests.agent_support import LEENA, ORG, TASK, at, pilot

EMPTY = {"text": None, "usage": [3710, 0], "finish_reason": "STOP"}
STATUS = {"tool_calls": [{"name": "renewal_status"}], "usage": [1400, 10]}
PROSE = ("The buses are not reserved. The follow-up owner, Arjun Mehta, has an overdue promise to send a HOLD "
         "request. The real increase is INR 5,28,000 (10.00%), not the 8.0% the supplier quotes.")


def final(message, sources=(), action="request_hold", reserved=False, draft=None):
    return {"text": json.dumps({"action": action, "buses_reserved": reserved, "sources": list(sources),
                                "message": message, "supplier_draft": draft}), "usage": [900, 80]}


def run(*turns, text="Tell me where we stand", clock="16:12"):
    client = ScriptedClient([parse_script_turn(t) for t in turns])
    reply = ask(Session(pilot()), ORG, LEENA, TASK, at(clock), text, client=client, mode="ai")
    return reply, client


def nudges(reply):
    return [s for s in reply.trajectory if s["detail"].get("retry") == "empty_reply"]


class EmptyReplyTests(unittest.TestCase):
    def test_empty_then_a_good_turn_is_verified_after_one_nudge(self):
        reply, client = run(EMPTY, final("No HOLD has reached the desk yet."))
        self.assertEqual((reply.path, reply.verified, reply.usage["calls"]), ("model", True, 2))
        self.assertEqual(reply.text, "No HOLD has reached the desk yet.")
        self.assertEqual(len(nudges(reply)), 1)
        self.assertEqual(nudges(reply)[0]["detail"]["finish_reason"], "STOP")
        self.assertEqual(client.requests[1][1][-1], {"role": "user", "text": NUDGE})

    def test_empty_after_a_tool_call_is_nudged_too(self):
        reply, _ = run(STATUS, EMPTY, final("No HOLD has reached the desk yet."))
        self.assertEqual((reply.verified, reply.usage["calls"], len(nudges(reply))), (True, 3, 1))

    def test_empty_twice_falls_back_to_the_template(self):
        reply, client = run(EMPTY, EMPTY)
        self.assertEqual((reply.verified, reply.usage["calls"], len(client.requests)), (False, 2, 2))
        self.assertTrue(any("empty" in r for r in reply.reasons))
        self.assertIn("NOT reserved", reply.text)


class ProseTests(unittest.TestCase):
    def test_true_prose_is_accepted_and_the_decision_comes_from_the_engine(self):
        reply, _ = run(STATUS, {"text": PROSE, "usage": [4275, 65]})
        self.assertEqual((reply.path, reply.verified, reply.text), ("model", True, PROSE), reply.reasons)
        self.assertEqual(reply.decision["next"]["action"], "request_hold")
        self.assertTrue(any("prose" in line for line in reply.trace))
        hold = next(d for d in reply.drafts if d["kind"] == "supplier_hold")
        self.assertEqual(hold["written_by"], "rules")

    def test_prose_that_claims_the_buses_are_booked_is_replaced(self):
        reply, _ = run(STATUS, {"text": "Good news: the buses are booked and the price is fine."})
        self.assertFalse(reply.verified)
        self.assertIn("NOT reserved", reply.text)

    def test_prose_with_an_unattributed_wrong_rate_or_another_action_is_replaced(self):
        for text in ("The increase is 8%.", "Next step: review_price."):
            reply, _ = run(STATUS, {"text": text})
            self.assertFalse(reply.verified, text)

    def test_prose_never_supplies_a_supplier_draft(self):
        reply, _ = run(STATUS, {"text": "HOLD PN-N12 / Monday night shift\nPlease keep the 12 buses. Capacity only."})
        hold = next(d for d in reply.drafts if d["kind"] == "supplier_hold")
        self.assertEqual(hold["written_by"], "rules")

    def test_prose_true_after_the_receipt(self):
        reply, _ = run(STATUS, {"text": "The buses are reserved: Nisha Paul's HOLD x1621e74b446a reached the desk."},
                       clock="16:48")
        self.assertTrue(reply.verified, reply.reasons)


class SourcesTests(unittest.TestCase):
    def test_field_names_in_sources_are_dropped_with_a_trace_note(self):
        reply, _ = run(STATUS, final("No HOLD has reached the desk yet.",
                                     sources=["renewal_status", "buses", "x644f190f879f"]))
        self.assertEqual((reply.verified, reply.sources), (True, ["x644f190f879f"]))
        self.assertTrue(any("'renewal_status'" in line and "dropped" in line for line in reply.trace))

    def test_real_looking_ids_the_viewer_cannot_see_still_fail(self):
        for cited in ("x1621e74b446a", "x987d3c8e69cb", "xdeadbeef0000"):
            reply, _ = run(STATUS, final("No HOLD has reached the desk yet.", sources=[cited]))
            self.assertFalse(reply.verified, cited)

    def test_the_prompt_says_sources_are_record_ids(self):
        self.assertIn("x644f190f879f", SYSTEM_PROMPT)
        self.assertIn("never field names", SYSTEM_PROMPT)


class ClientTests(unittest.TestCase):
    def test_finish_reason_and_contentless_candidates(self):
        turn = GeminiClient.parse_response({"candidates": [{"finishReason": "MALFORMED_FUNCTION_CALL"}]})
        self.assertEqual((turn.text, turn.tool_calls, turn.finish_reason, turn.empty),
                         (None, [], "MALFORMED_FUNCTION_CALL", True))

    def test_the_nudge_joins_the_tool_results(self):
        messages = [{"role": "user", "text": "q"},
                    {"role": "model", "text": None, "tool_calls": [{"name": "claims", "args": {}}]},
                    {"role": "tool", "name": "claims", "result": {"claims": []}},
                    {"role": "user", "text": NUDGE}]
        contents = GeminiClient("k").build_body("s", messages, [])["contents"]
        self.assertEqual([c["role"] for c in contents], ["user", "model", "user"])
        self.assertEqual(contents[-1]["parts"][-1], {"text": NUDGE})

    def test_the_cache_skips_empty_turns_and_reads_old_lines(self):
        path = Path(tempfile.mkdtemp()) / "llm.jsonl"
        messages = [{"role": "user", "text": "q"}]
        inner = ScriptedClient([ModelTurn("", [], Usage(5, 0)), ModelTurn("ok", [], Usage(5, 1), finish_reason="STOP")])
        client = CachedClient(inner, path, "m")
        self.assertTrue(client.generate("s", messages, []).empty)
        self.assertFalse(path.exists() and path.read_text().strip())
        client.generate("s", messages, [])
        replayed = CachedClient(ScriptedClient([]), path, "m").generate("s", messages, [])
        self.assertEqual((replayed.text, replayed.cached, replayed.finish_reason), ("ok", True, "STOP"))
        key = client._key("s", [{"role": "user", "text": "old"}], [])
        with path.open("a") as sink:
            sink.write(json.dumps({"key": key, "turn": {"text": "hi", "usage": [1, 1], "tool_calls": []}}) + "\n")
        old = CachedClient(ScriptedClient([]), path, "m").generate("s", [{"role": "user", "text": "old"}], [])
        self.assertEqual((old.text, old.finish_reason), ("hi", None))


def tokens(request) -> int:
    return len(json.dumps(GeminiClient("k").build_body(*request))) // 4


class TokenBudgetTests(unittest.TestCase):
    def test_the_packed_context_does_not_repeat_the_lanes(self):
        reply, client = run(final("No HOLD has reached the desk yet."))
        self.assertNotIn("Fleet + mandatory Dispatch", client.requests[0][1][0]["text"])
        self.assertTrue(set(i["id"] for i in reply.context["packed"]) <= {"notice", "next", "followup", "lanes"})

    def test_tool_results_sent_to_the_model_are_compact_but_keep_what_it_needs(self):
        _, client = run({"tool_calls": [{"name": "claims"}]}, final("Done meant the comparison."))
        sent = client.requests[1][1][-1]["result"]
        claim = next(c for c in sent["claims"] if c["record_id"] == "x325ac0a4d6ce")
        self.assertEqual(sorted(claim), ["at", "because", "kind", "record_id", "said", "verdict", "who"])
        self.assertNotIn("evidence_ids", json.dumps(sent))
        self.assertLess(tokens(client.requests[1]), 3400)

    def test_a_repeated_identical_tool_call_is_not_sent_twice(self):
        _, client = run({"tool_calls": [{"name": "renewal_status"}]}, {"tool_calls": [{"name": "renewal_status"}]},
                        final("No HOLD has reached the desk yet."))
        second = client.requests[2][1][-1]["result"]
        self.assertEqual(sorted(second), ["note", "same_as_call"])

    def test_the_verifier_still_sees_the_full_results(self):
        reply, _ = run({"tool_calls": [{"name": "price_breakdown"}]},
                       final("Dispatch adds INR 1,05,600 a year, so the real increase is INR 5,28,000 (10.00%)."))
        self.assertTrue(reply.verified, reply.reasons)


if __name__ == "__main__":
    unittest.main()


class FormFieldTests(unittest.TestCase):
    """Live Gemini filled a form field wrongly while its message was true: drop the field, keep the message."""

    TRUE = "No valid HOLD has reached the desk yet; Arjun Mehta should send one now."

    def test_an_action_that_is_not_one_of_the_five_is_ignored(self):
        reply, _ = run(STATUS, final(self.TRUE, action="draft_next_step"))
        self.assertEqual((reply.path, reply.verified, reply.text), ("model", True, self.TRUE), reply.reasons)
        self.assertTrue(any("dropped action 'draft_next_step'" in line for line in reply.trace))

    def test_a_real_but_wrong_action_still_fails(self):
        reply, _ = run(STATUS, final(self.TRUE, action="closed"))
        self.assertFalse(reply.verified)
        self.assertTrue(any("states action closed" in r for r in reply.reasons))

    def test_a_badly_formatted_model_draft_is_swapped_for_the_template_and_the_message_kept(self):
        bad = ("HOLD PN-N12 /\nMonday night shift\nPlease keep the 12 buses for the night shift available. "
               "This message only reserves capacity.\nNisha Paul")
        reply, _ = run(STATUS, final(self.TRUE, draft=bad))
        self.assertEqual((reply.verified, reply.text), (True, self.TRUE), reply.reasons)
        hold = next(d for d in reply.drafts if d["kind"] == "supplier_hold")
        self.assertEqual(hold["written_by"], "rules")
        self.assertTrue(hold["body"].startswith("HOLD PN-N12 / "))
        self.assertTrue(any("supplier draft not used" in line for line in reply.trace))

    def test_a_model_draft_that_leaks_the_limit_still_fails_the_reply(self):
        leak = "HOLD PN-N12 / Monday night shift\nWe can go up to 58 lakh in year one."
        reply, _ = run(STATUS, final(self.TRUE, draft=leak))
        self.assertFalse(reply.verified)
        self.assertTrue(any(r.startswith("firewall: ") for r in reply.reasons))
