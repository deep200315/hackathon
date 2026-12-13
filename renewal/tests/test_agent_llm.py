"""Model clients without any network: Gemini request/response shapes, the scripted client, the cache, costs."""
import tempfile
import unittest
from pathlib import Path

from renew.costs import Costs
from renew.llm import CachedClient, GeminiClient, ModelError, ScriptedClient, parse_script_turn


class GeminiShapeTests(unittest.TestCase):
    def test_key_travels_only_in_the_header(self):
        client = GeminiClient("secret-key", model="gemini-2.5-flash-lite")
        request = client.build_request("sys", [{"role": "user", "text": "hi"}],
                                       [{"name": "renewal_status", "description": "d", "parameters": {}}])
        self.assertEqual(request.get_header("X-goog-api-key"), "secret-key")
        self.assertNotIn("secret-key", request.full_url)
        self.assertNotIn("secret-key", request.data.decode("utf-8"))
        self.assertNotIn("secret-key", repr(client))

    def test_response_parsing(self):
        turn = GeminiClient.parse_response({"candidates": [{"content": {"parts": [
            {"functionCall": {"name": "claims", "args": {}}}]}}], "usageMetadata": {"promptTokenCount": 10,
                                                                                    "candidatesTokenCount": 3}})
        self.assertEqual((turn.tool_calls[0].name, turn.usage), ("claims", (10, 3)))
        with self.assertRaises(ModelError):
            GeminiClient.parse_response({"candidates": []})


class ScriptedAndCacheTests(unittest.TestCase):
    def test_scripted_client_replays_and_records(self):
        client = ScriptedClient([parse_script_turn({"text": "x", "usage": [5, 1]})])
        self.assertEqual(client.generate("s", [], []).text, "x")
        self.assertEqual(len(client.requests), 1)
        with self.assertRaises(ModelError):
            client.generate("s", [], [])

    def test_cache_makes_a_repeat_free(self):
        with tempfile.TemporaryDirectory() as folder:
            path = Path(folder) / "llm.jsonl"
            inner = ScriptedClient([parse_script_turn({"text": "once", "usage": [7, 2]})])
            first = CachedClient(inner, path, "scripted").generate("s", [{"role": "user", "text": "q"}], [])
            again = CachedClient(inner, path, "scripted").generate("s", [{"role": "user", "text": "q"}], [])
            self.assertEqual((first.text, first.cached, again.text, again.cached), ("once", False, "once", True))
            self.assertEqual(len(path.read_text().splitlines()), 1)

    def test_costs_count_calls_and_zero_call_questions(self):
        costs = Costs()
        costs.record(100, 20, cached=False)
        costs.record(100, 20, cached=True)
        costs.question_done(1)
        costs.question_done(0)
        report = costs.report("gemini-2.5-flash-lite")
        self.assertEqual((report["calls"], report["cache_hits"], report["zero_call_pct"]), (1, 1, 50.0))


if __name__ == "__main__":
    unittest.main()
