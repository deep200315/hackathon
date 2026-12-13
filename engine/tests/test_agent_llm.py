"""Model clients: Gemini request building and parsing (recorded samples, local HTTP only) and the cache."""
import json
import tempfile
import threading
import unittest
from http.server import BaseHTTPRequestHandler, HTTPServer
from pathlib import Path

from mira.audit import LeakAudit, fingerprint
from mira.llm import (CachedClient, GeminiClient, ModelError, ModelTurn, ScriptedClient, ToolCall, Usage,
                      parse_script_turn)

TOOLS = [{"name": "gate_status", "description": "Gate for the rider's trip",
          "parameters": {"type": "object", "properties": {"as_of": {"type": "string"}}}},
         {"name": "whoami", "description": "Who is asking", "parameters": {"type": "object", "properties": {}}}]
KEY = "test-key-not-a-real-secret"

RECORDED_TOOL_CALL = {
    "candidates": [{"content": {"role": "model", "parts": [
        {"functionCall": {"name": "gate_status", "args": {}}, "thoughtSignature": "sig123"}]},
        "finishReason": "STOP", "index": 0}],
    "usageMetadata": {"promptTokenCount": 312, "candidatesTokenCount": 9, "totalTokenCount": 321},
    "modelVersion": "gemini-2.5-flash-lite"}
RECORDED_TEXT = {
    "candidates": [{"content": {"role": "model", "parts": [{"text": "{\"gate\": 7, "}, {"text": "\"message\": \"ok\"}"}]},
                    "finishReason": "STOP", "index": 0}],
    "usageMetadata": {"promptTokenCount": 340, "candidatesTokenCount": 41, "thoughtsTokenCount": 5,
                      "totalTokenCount": 386}}


class RequestBuildingTest(unittest.TestCase):
    def setUp(self):
        self.client = GeminiClient(KEY, model="gemini-test")

    def body(self, messages):
        return self.client.build_body("You are Chief.", messages, TOOLS)

    def test_system_prompt_temperature_and_tools_are_in_the_body(self):
        body = self.body([{"role": "user", "text": "which door?"}])
        self.assertEqual(body["systemInstruction"], {"parts": [{"text": "You are Chief."}]})
        self.assertEqual(body["generationConfig"], {"temperature": 0})
        self.assertEqual(body["contents"], [{"role": "user", "parts": [{"text": "which door?"}]}])

    def test_tool_without_parameters_has_no_parameters_key_and_others_keep_theirs(self):
        declarations = self.body([])["tools"][0]["functionDeclarations"]
        self.assertEqual([d["name"] for d in declarations], ["gate_status", "whoami"])
        self.assertIn("parameters", declarations[0])
        self.assertNotIn("parameters", declarations[1])

    def test_model_tool_call_and_tool_result_become_function_call_and_response_parts(self):
        messages = [{"role": "user", "text": "q"},
                    {"role": "model", "text": None, "tool_calls": [{"name": "gate_status", "args": {}, "signature": "s1"}]},
                    {"role": "tool", "name": "gate_status", "result": {"agreed_gate": 7}}]
        contents = self.body(messages)["contents"]
        self.assertEqual(contents[1], {"role": "model", "parts": [
            {"functionCall": {"name": "gate_status", "args": {}}, "thoughtSignature": "s1"}]})
        self.assertEqual(contents[2], {"role": "user", "parts": [
            {"functionResponse": {"name": "gate_status", "response": {"result": {"agreed_gate": 7}}}}]})

    def test_results_of_parallel_tool_calls_share_one_user_content(self):
        messages = [{"role": "tool", "name": "a", "result": {}}, {"role": "tool", "name": "b", "result": {}}]
        contents = self.body(messages)["contents"]
        self.assertEqual([len(c["parts"]) for c in contents], [2])

    def test_api_key_is_a_header_and_never_in_the_url_or_body(self):
        request = self.client.build_request("sys", [{"role": "user", "text": "q"}], TOOLS)
        self.assertEqual(request.get_header("X-goog-api-key"), KEY)
        self.assertNotIn(KEY, request.full_url)
        self.assertNotIn(KEY.encode(), request.data)
        self.assertTrue(request.full_url.endswith("/v1beta/models/gemini-test:generateContent"))

    def test_the_key_is_not_in_the_clients_repr(self):
        self.assertNotIn(KEY, repr(self.client))


class ResponseParsingTest(unittest.TestCase):
    def test_function_call_part_becomes_a_tool_call_with_its_signature_and_usage(self):
        turn = GeminiClient.parse_response(RECORDED_TOOL_CALL)
        self.assertEqual(turn.tool_calls, [ToolCall("gate_status", {}, "sig123")])
        self.assertIsNone(turn.text)
        self.assertEqual(turn.usage, Usage(312, 9))

    def test_text_parts_are_joined_and_thinking_tokens_count_as_output(self):
        turn = GeminiClient.parse_response(RECORDED_TEXT)
        self.assertEqual(turn.text, '{"gate": 7, "message": "ok"}')
        self.assertEqual((turn.tool_calls, turn.usage), ([], Usage(340, 46)))

    def test_a_blocked_response_without_candidates_is_an_error(self):
        with self.assertRaises(ModelError):
            GeminiClient.parse_response({"promptFeedback": {"blockReason": "SAFETY"}})


class _Recorder(BaseHTTPRequestHandler):
    statuses = []      # status codes to answer with, in order; then 200 with the recorded text reply
    seen = []

    def do_POST(self):
        _Recorder.seen.append({"path": self.path, "key": self.headers.get("x-goog-api-key"),
                               "body": json.loads(self.rfile.read(int(self.headers["Content-Length"])))})
        status = _Recorder.statuses.pop(0) if _Recorder.statuses else 200
        payload = json.dumps(RECORDED_TEXT if status == 200 else {"error": {"message": "slow down"}}).encode()
        self.send_response(status)
        self.send_header("Content-Type", "application/json")
        self.end_headers()
        self.wfile.write(payload)

    def log_message(self, *args):
        pass


class LocalHttpTest(unittest.TestCase):
    """Real HTTP against a throwaway server on 127.0.0.1 (nothing leaves the machine)."""

    def setUp(self):
        _Recorder.statuses, _Recorder.seen = [], []
        self.server = HTTPServer(("127.0.0.1", 0), _Recorder)
        threading.Thread(target=self.server.serve_forever, args=(0.01,), daemon=True).start()
        self.client = GeminiClient(KEY, model="gemini-test", retry_delay=0,
                                   base_url="http://127.0.0.1:%d" % self.server.server_port)
        self.addCleanup(self.server.shutdown)
        self.addCleanup(self.server.server_close)

    def generate(self):
        return self.client.generate("sys", [{"role": "user", "text": "q"}], TOOLS)

    def test_a_successful_call_sends_the_key_as_a_header_and_parses_the_reply(self):
        turn = self.generate()
        self.assertEqual(turn.text, '{"gate": 7, "message": "ok"}')
        self.assertEqual(_Recorder.seen[0]["key"], KEY)
        self.assertEqual(_Recorder.seen[0]["path"], "/v1beta/models/gemini-test:generateContent")

    def test_one_retry_after_a_429_then_success(self):
        _Recorder.statuses = [429]
        self.assertEqual(self.generate().usage, Usage(340, 46))
        self.assertEqual(len(_Recorder.seen), 2)

    def test_only_one_retry_on_repeated_server_errors_and_the_error_never_contains_the_key(self):
        _Recorder.statuses = [503, 503, 503]
        with self.assertRaises(ModelError) as caught:
            self.generate()
        self.assertEqual(len(_Recorder.seen), 2)
        self.assertNotIn(KEY, str(caught.exception))
        self.assertIn("503", str(caught.exception))

    def test_a_client_error_is_not_retried(self):
        _Recorder.statuses = [400]
        with self.assertRaises(ModelError):
            self.generate()
        self.assertEqual(len(_Recorder.seen), 1)


class ScriptedClientTest(unittest.TestCase):
    def test_turns_are_replayed_in_order_and_requests_are_recorded(self):
        first = ModelTurn(None, [ToolCall("gate_status", {})], Usage(10, 2))
        second = ModelTurn("done", [], Usage(20, 3))
        client = ScriptedClient([first, second])
        self.assertIs(client.generate("sys", [{"role": "user", "text": "q"}], TOOLS), first)
        self.assertIs(client.generate("sys", [], TOOLS), second)
        self.assertEqual(len(client.requests), 2)
        self.assertEqual(client.requests[0][1], [{"role": "user", "text": "q"}])

    def test_running_out_of_turns_is_an_error(self):
        with self.assertRaises(ModelError):
            ScriptedClient([]).generate("sys", [], TOOLS)

    def test_script_json_becomes_turns(self):
        self.assertEqual(parse_script_turn({"tool_calls": [{"name": "my_note", "args": {}}]}).tool_calls,
                         [ToolCall("my_note", {})])
        self.assertEqual(parse_script_turn({"text": "hi", "usage": [5, 6]}).usage, Usage(5, 6))


class CachedClientTest(unittest.TestCase):
    def setUp(self):
        self.path = Path(tempfile.mkdtemp()) / ".cache" / "llm.jsonl"
        self.turn = ModelTurn("answer", [ToolCall("gate_status", {"as_of": "x"}, "sg")], Usage(10, 2))

    def cached(self, turns):
        inner = ScriptedClient(turns)
        return inner, CachedClient(inner, self.path, "m")

    def test_a_repeated_request_is_replayed_without_calling_the_model(self):
        inner, client = self.cached([self.turn])
        first = client.generate("sys", [{"role": "user", "text": "q"}], TOOLS)
        second = client.generate("sys", [{"role": "user", "text": "q"}], TOOLS)
        self.assertEqual((first.cached, second.cached, len(inner.requests)), (False, True, 1))
        self.assertEqual((second.text, second.tool_calls), ("answer", [ToolCall("gate_status", {"as_of": "x"}, "sg")]))

    def test_a_different_request_is_a_miss(self):
        inner, client = self.cached([self.turn, self.turn])
        client.generate("sys", [{"role": "user", "text": "q"}], TOOLS)
        client.generate("sys", [{"role": "user", "text": "other"}], TOOLS)
        self.assertEqual(len(inner.requests), 2)

    def test_the_cache_survives_a_new_client_over_the_same_file(self):
        _, client = self.cached([self.turn])
        client.generate("sys", [{"role": "user", "text": "q"}], TOOLS)
        inner, again = self.cached([])
        self.assertTrue(again.generate("sys", [{"role": "user", "text": "q"}], TOOLS).cached)
        self.assertEqual(inner.requests, [])

    def test_purge_removes_cached_replies_that_quote_a_forgotten_text(self):
        leaky = ModelTurn("Your note: wait by the blue kiosk", [], Usage(1, 1))
        _, client = self.cached([leaky, self.turn])
        client.generate("sys", [{"role": "user", "text": "note?"}], TOOLS)
        client.generate("sys", [{"role": "user", "text": "gate?"}], TOOLS)
        audit = LeakAudit()
        audit.register(fingerprint("Wait by the blue kiosk"))
        client.purge(audit)
        self.assertNotIn("kiosk", self.path.read_text())
        self.assertEqual(len(self.path.read_text().splitlines()), 1)
        inner, fresh = self.cached([leaky])
        self.assertFalse(fresh.generate("sys", [{"role": "user", "text": "note?"}], TOOLS).cached)


if __name__ == "__main__":
    unittest.main()
