"""Quirks seen with live gemini-2.5-flash-lite, reproduced with ScriptedClient (no network).

1. An empty final turn (no text, no tool call, 0 output tokens): nudge once, then the template.
2. A field name such as 'gate_state' put in sources: dropped with a trace note (it names no record);
   a real-looking id the rider cannot see still fails.
3. The cache never stores an empty turn; finishReason is kept for the trace.
"""
import json
import tempfile
import unittest
from pathlib import Path

from mira.agent import NUDGE, SYSTEM_PROMPT
from mira.llm import CachedClient, GeminiClient, ModelTurn, ScriptedClient, Usage, parse_script_turn
from tests.test_agent_agent import AGREED, agreed_session, call, final, say

EMPTY = ModelTurn(None, [], Usage(1339, 0), finish_reason="STOP")
QUESTION = "Which door should I head to for the coach?"   # no rule matches: the model path


class EmptyReplyTest(unittest.TestCase):
    def test_one_empty_reply_is_nudged_and_the_next_answer_is_used(self):
        client = ScriptedClient([call("gate_status"), EMPTY,
                                 final(gate=7, route="R009", sources=["d1", "d2"], message="Go to Gate 7.")])
        reply = say(agreed_session(), QUESTION, client)
        self.assertEqual((reply.path, reply.verified, reply.text, reply.usage["calls"]),
                         ("model", True, "Go to Gate 7.", 3))
        nudges = [s for s in reply.trajectory if s["detail"].get("retry") == "empty_reply"]
        self.assertEqual(len(nudges), 1)
        self.assertEqual(nudges[0]["kind"], "model_draft")
        self.assertEqual(nudges[0]["detail"]["finish_reason"], "STOP")
        self.assertEqual(client.requests[2][1][-1], {"role": "user", "text": NUDGE})

    def test_empty_first_turn_then_a_good_turn_takes_two_calls(self):
        client = ScriptedClient([EMPTY, final(gate=7, route="R009", sources=[], message="Gate 7.")])
        reply = say(agreed_session(), QUESTION, client)
        self.assertEqual((reply.verified, reply.text, reply.usage["calls"]), (True, "Gate 7.", 2))
        self.assertEqual(sum(s["detail"].get("retry") == "empty_reply" for s in reply.trajectory), 1)

    def test_two_empty_replies_fall_back_to_the_engine(self):
        client = ScriptedClient([EMPTY, EMPTY])
        reply = say(agreed_session(), QUESTION, client)
        self.assertEqual((reply.verified, reply.text, reply.usage["calls"]), (False, AGREED, 2))
        self.assertTrue(any("empty" in line for line in reply.trace))
        self.assertEqual(len(client.requests), 2)


class SourcesTest(unittest.TestCase):
    def test_a_field_name_in_sources_is_dropped_with_a_trace_note(self):
        client = ScriptedClient([call("gate_status"),
                                 final(gate=7, route="R009", sources=["gate_state", "d1"], message="Gate 7.")])
        reply = say(agreed_session(), QUESTION, client)
        self.assertEqual((reply.verified, reply.sources), (True, ["d1"]))
        self.assertTrue(any("gate_state" in line and "dropped" in line for line in reply.trace))

    def test_only_a_field_name_leaves_no_sources_but_the_gate_is_still_checked(self):
        good = say(agreed_session(), QUESTION, ScriptedClient([final(gate=7, route="R009", sources=["gate_state"],
                                                                     message="The agreed gate is 7.")]))
        self.assertEqual((good.verified, good.sources), (True, []))
        bad = say(agreed_session(), QUESTION, ScriptedClient([final(gate=9, route="R009", sources=["gate_state"],
                                                                    message="Gate 9.")]))
        self.assertFalse(bad.verified)

    def test_a_real_looking_id_the_rider_cannot_see_still_fails(self):
        for cited in ("xdeadbeef0000", "x05a9ea6c97a7"):
            client = ScriptedClient([call("gate_status"),
                                     final(gate=7, route="R009", sources=[cited], message="Gate 7.")])
            reply = say(agreed_session(), QUESTION, client)
            self.assertFalse(reply.verified, cited)

    def test_a_known_record_id_of_any_shape_is_never_dropped(self):
        # 'n1' is a note in the store: not shaped like x05a9ea6c97a7, but a record, so it is verified, not dropped.
        client = ScriptedClient([call("gate_status"), final(gate=7, route="R009", sources=["d1", "n1"],
                                                            message="Gate 7.")])
        reply = say(agreed_session(), QUESTION, client)
        self.assertFalse(any("dropped" in line for line in reply.trace))

    def test_the_prompt_says_sources_are_record_ids_not_field_names(self):
        self.assertIn("x05a9ea6c97a7", SYSTEM_PROMPT)
        self.assertIn("never field names", SYSTEM_PROMPT)


class ClientQuirksTest(unittest.TestCase):
    def test_finish_reason_is_parsed_and_a_contentless_candidate_is_an_empty_turn(self):
        turn = GeminiClient.parse_response({"candidates": [{"finishReason": "MALFORMED_FUNCTION_CALL"}],
                                            "usageMetadata": {"promptTokenCount": 9}})
        self.assertEqual((turn.text, turn.tool_calls, turn.finish_reason), (None, [], "MALFORMED_FUNCTION_CALL"))
        self.assertEqual(parse_script_turn({"text": "", "finish_reason": "STOP"}).finish_reason, "STOP")

    def test_the_nudge_joins_the_tool_results_so_roles_still_alternate(self):
        messages = [{"role": "user", "text": "q"},
                    {"role": "model", "text": None, "tool_calls": [{"name": "gate_status", "args": {}}]},
                    {"role": "tool", "name": "gate_status", "result": {"agreed_gate": 7}},
                    {"role": "user", "text": NUDGE}]
        contents = GeminiClient("k").build_body("sys", messages, [])["contents"]
        self.assertEqual([c["role"] for c in contents], ["user", "model", "user"])
        self.assertEqual(contents[2]["parts"][-1], {"text": NUDGE})
        self.assertIn("functionResponse", contents[2]["parts"][0])

    def test_the_cache_never_stores_an_empty_turn(self):
        path = Path(tempfile.mkdtemp()) / "llm.jsonl"
        inner = ScriptedClient([EMPTY, ModelTurn("ok", [], Usage(5, 1), finish_reason="STOP")])
        client = CachedClient(inner, path, "m")
        messages = [{"role": "user", "text": "q"}]
        self.assertFalse(client.generate("s", messages, []).cached)
        self.assertFalse(path.exists() and path.read_text().strip())
        self.assertEqual(client.generate("s", messages, []).text, "ok")
        again = CachedClient(ScriptedClient([]), path, "m").generate("s", messages, [])
        self.assertEqual((again.text, again.cached, again.finish_reason), ("ok", True, "STOP"))

    def test_an_old_cache_line_without_a_finish_reason_still_loads(self):
        path = Path(tempfile.mkdtemp()) / "llm.jsonl"
        client = CachedClient(ScriptedClient([]), path, "m")
        key = client._key("s", [{"role": "user", "text": "q"}], [])
        path.write_text(json.dumps({"key": key, "turn": {"text": "hi", "usage": [1, 1], "tool_calls": []}}) + "\n")
        turn = CachedClient(ScriptedClient([]), path, "m").generate("s", [{"role": "user", "text": "q"}], [])
        self.assertEqual((turn.text, turn.cached, turn.finish_reason), ("hi", True, None))


if __name__ == "__main__":
    unittest.main()
