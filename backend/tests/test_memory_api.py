"""AI mode, trajectory, self-correcting memory and the memory/ledger endpoints.

Model calls never touch the network: the engine's ScriptedClient is injected through the service.
Expected values come from the kit records (see test_api.py): Mira is told Gate 4 at 08:43, sheet
xbc3fdffec541 (rev 5) lands at 08:52 and the marshal that confirms gate 7 arrives at 08:53.
"""
import json
import uuid
from typing import Any, Dict, List, Optional

import pytest
from fastapi.testclient import TestClient

from app.chief_service import ChiefService, get_service
from app.config import Settings
from app.main import app
from mira.llm import ModelTurn, ScriptedClient, ToolCall, Usage

MIRA = "mira.sen@tamarind.example"
GATE_QUESTION = "Which gate for my shift bus?"
NOTE_TEXT = "Wait by the blue kiosk"
FAKE_KEY = "fake-key-do-not-leak-123"
KINDS = {"identity", "route", "correction_check", "memory_pack", "tool_call", "tool_result", "model_call",
         "model_draft", "verify", "fallback", "ledger", "final"}


def serve(service: ChiefService) -> TestClient:
    app.dependency_overrides[get_service] = lambda: service
    return TestClient(app)


@pytest.fixture(autouse=True)
def _clean_overrides():
    yield
    app.dependency_overrides.clear()


def scripted_gate_seven() -> ScriptedClient:
    """A model that checks the gate, then answers Gate 7 with the sources the engine agrees with."""
    final = {"gate": 7, "route": "R017", "sources": ["xbc3fdffec541", "x05a9ea6c97a7"],
             "message": "Go to Gate 7 on route R017."}
    return ScriptedClient([ModelTurn(None, [ToolCall("gate_status", {})], Usage(80, 5)),
                           ModelTurn(json.dumps(final), [], Usage(100, 20))])


def offline_service() -> ChiefService:
    return ChiefService(Settings(_env_file=None, GEMINI_API_KEY=None))


def ask(client: TestClient, at: str, session_id: str, text: str = GATE_QUESTION, mode: Optional[str] = None,
        login: str = MIRA) -> Dict[str, Any]:
    body: Dict[str, Any] = {"session_id": session_id, "size": "1000", "login": login, "at": at, "text": text}
    if mode is not None:
        body["mode"] = mode
    response = client.post("/api/ask", json=body)
    assert response.status_code == 200, response.text
    return response.json()


def test_default_mode_is_rules_without_a_model_and_ai_with_one() -> None:
    plain = serve(offline_service())
    assert ask(plain, "08:53", "s")["mode"] == "rules"
    scripted = scripted_gate_seven()
    equipped = serve(ChiefService(Settings(_env_file=None, GEMINI_API_KEY=None), client_factory=lambda: scripted))
    assert equipped.get("/health").json()["model"]["configured"] is True
    assert ask(equipped, "08:53", "s")["mode"] == "ai"


def test_rules_mode_makes_zero_client_calls_even_with_a_model() -> None:
    scripted = scripted_gate_seven()
    client = serve(ChiefService(Settings(_env_file=None), client_factory=lambda: scripted))
    body = ask(client, "08:53", "s", mode="rules")
    assert scripted.requests == []
    assert body["mode"] == "rules" and body["path"] == "rule" and body["model"] is None
    assert body["usage"]["calls"] == 0
    assert body["decision"]["gate"] == 7


def test_ai_mode_goes_through_the_injected_model_and_is_verified() -> None:
    scripted = scripted_gate_seven()
    client = serve(ChiefService(Settings(_env_file=None), client_factory=lambda: scripted))
    body = ask(client, "08:53", "s", mode="ai")
    assert len(scripted.requests) == 2
    assert body["mode"] == "ai" and body["path"] == "model" and body["model"] == "scripted"
    assert body["usage"]["calls"] == 2
    assert body["verified"] is True and body["model_unavailable"] is False
    assert body["decision"]["gate"] == 7
    assert body["raw"]["text"] == body["text"]
    assert sum(1 for step in body["trajectory"] if step["kind"] == "model_call") == 2


def test_ai_mode_without_a_model_answers_by_the_rules_and_says_so() -> None:
    body = ask(serve(offline_service()), "08:53", "s", mode="ai")
    assert body["model_unavailable"] is True
    assert body["path"] == "rule" and body["decision"]["gate"] == 7


def test_unknown_mode_is_rejected() -> None:
    response = serve(offline_service()).post("/api/ask", json={
        "session_id": "s", "size": "1000", "login": MIRA, "at": "08:53", "text": GATE_QUESTION, "mode": "magic"})
    assert response.status_code == 422


def test_reply_carries_the_new_fields_and_a_well_formed_trajectory() -> None:
    body = ask(serve(offline_service()), "08:53", "s", mode="rules")
    steps = body["trajectory"]
    assert [s["n"] for s in steps] == list(range(1, len(steps) + 1))
    assert steps[0]["kind"] == "identity" and steps[0]["detail"]["staff"] == "U00803"
    assert steps[-1]["kind"] == "final"
    assert {s["kind"] for s in steps} <= KINDS
    assert all(s["duration_ms"] >= 0 and s["started_ms"] >= 0 for s in steps)
    assert set(body["context"]) == {"used", "budget", "dropped", "packed"}
    assert body["context"]["used"] <= body["context"]["budget"]
    assert len(body["ledger_head"]) == 64
    assert body["corrections"] == []
    assert body["raw"]["trajectory"] == steps and body["raw"]["ledger_head"] == body["ledger_head"]
    assert body["cost_line"].startswith("cost: 0 model calls")
    assert all(line.startswith("seen but not trusted ") for line in body["not_trusted"])


def test_a_correction_appears_once_on_the_second_ask_in_the_same_session() -> None:
    client = serve(offline_service())
    session_id = uuid.uuid4().hex
    first = ask(client, "08:43", session_id, mode="rules")
    assert first["decision"]["gate"] == 4 and first["corrections"] == []
    second = ask(client, "08:52", session_id, mode="rules")
    assert len(second["corrections"]) == 1
    notice = second["corrections"][0]
    assert notice["kind"] == "correction" and notice["fact_id"] == "xbc3fdffec541"
    assert notice["was"].startswith("Gate 4") and "08:43" in notice["was"]
    assert second["text"].startswith("Heads up:")
    assert second["decision"]["gate"] is None
    third = ask(client, "08:52", session_id, mode="rules")
    assert third["corrections"] == [] and not third["text"].startswith("Heads up:")
    update = ask(client, "08:53", session_id, mode="rules")
    assert [n["kind"] for n in update["corrections"]] == ["update"]
    assert update["text"].startswith("Update:")


def test_another_session_gets_no_correction() -> None:
    client = serve(offline_service())
    ask(client, "08:43", "one", mode="rules")
    assert ask(client, "08:52", "two", mode="rules")["corrections"] == []


def test_memory_snapshot_shape_and_two_clock_times() -> None:
    client = serve(offline_service())
    session_id = uuid.uuid4().hex
    ask(client, "08:43", session_id, mode="rules")
    ask(client, "08:53", session_id, mode="rules")
    response = client.get("/api/memory", params={"session_id": session_id, "size": "1000", "login": MIRA, "at": "08:53"})
    assert response.status_code == 200, response.text
    snap = response.json()
    assert set(snap) >= {"facts", "episodes", "history", "tombstones", "ledger", "procedures"}
    ids = {fact["id"] for fact in snap["facts"]}
    assert {"xbc3fdffec541", "x05a9ea6c97a7"} <= ids
    sheet = next(f for f in snap["facts"] if f["id"] == "xbc3fdffec541")
    assert sheet["kind"] == "sheet" and sheet["valid_from"].endswith("+05:30") and sheet["known_at"]
    assert len(snap["episodes"]) == 2 and snap["episodes"][0]["status"] in ("stale", "corrected")
    assert snap["ledger"]["ok"] is True and snap["ledger"]["length"] > 0


def test_memory_snapshot_never_shows_future_facts() -> None:
    client = serve(offline_service())
    snap = client.get("/api/memory", params={"session_id": "s", "size": "1000", "login": MIRA, "at": "08:43"}).json()
    assert "x05a9ea6c97a7" not in {f["id"] for f in snap["facts"]}
    assert "xbc3fdffec541" not in json.dumps(snap)


def test_memory_snapshot_holds_no_forgotten_note_text() -> None:
    client = serve(offline_service())
    session_id = uuid.uuid4().hex
    ask(client, "08:53", session_id, text="what is my note?", mode="rules")
    forgot = client.post("/api/forget", json={"session_id": session_id, "size": "1000", "login": MIRA, "at": "08:53"}).json()
    assert forgot["forgotten"] is True
    snap = client.get("/api/memory", params={"session_id": session_id, "size": "1000", "login": MIRA, "at": "08:53"}).json()
    dumped = json.dumps(snap).lower()
    assert "kiosk" not in dumped and "blue" not in dumped
    assert [t["id"] for t in snap["tombstones"]] == ["xca8acd885385"]
    assert snap["tombstones"][0]["ledger_seq"] >= 0 and len(snap["tombstones"][0]["receipt"]) > 0
    again = ask(client, "08:53", session_id, text="what is my note?", mode="rules")
    assert NOTE_TEXT not in json.dumps(again)


def test_memory_for_an_unknown_rider_is_empty_but_valid() -> None:
    snap = serve(offline_service()).get("/api/memory", params={
        "session_id": "s", "size": "1000", "login": "stranger@nowhere.example", "at": "09:00"}).json()
    assert snap["facts"] == [] and snap["episodes"] == [] and snap["tombstones"] == []
    assert snap["ledger"]["ok"] is True


@pytest.mark.parametrize("params", [{"size": "7"}, {"at": "tomorrow"}])
def test_memory_bad_input_is_400(params: Dict[str, str]) -> None:
    query = {"session_id": "s", "size": "1000", "login": MIRA, "at": "08:53", **params}
    assert serve(offline_service()).get("/api/memory", params=query).status_code == 400


def test_ledger_verify_is_ok_and_grows_with_each_ask() -> None:
    client = serve(offline_service())
    session_id = uuid.uuid4().hex
    before = client.get("/api/ledger/verify", params={"session_id": session_id, "size": "1000"}).json()
    assert before["ok"] is True and len(before["head"]) == 64
    ask(client, "08:53", session_id, mode="rules")
    after = client.get("/api/ledger/verify", params={"session_id": session_id, "size": "1000"}).json()
    assert after["ok"] is True and after["length"] > before["length"] and after["head"] != before["head"]
    assert set(after) == {"ok", "length", "head"}


def test_health_never_contains_the_key() -> None:
    client = serve(ChiefService(Settings(_env_file=None, GEMINI_API_KEY=FAKE_KEY, GEMINI_MODEL="gemini-test")))
    text = client.get("/health").text
    assert FAKE_KEY not in text
    assert json.loads(text)["model"] == {"configured": True, "name": "gemini-test"}
    rules = ask(client, "08:53", "s", mode="rules")
    assert FAKE_KEY not in json.dumps(rules)


def test_the_settings_object_does_not_print_the_key() -> None:
    assert FAKE_KEY not in repr(Settings(_env_file=None, GEMINI_API_KEY=FAKE_KEY))


def test_preload_builds_the_base_memory_once_and_chats_fork_it() -> None:
    service = offline_service()
    service.preload(("1000",))
    base = service.base_memory("1000")
    assert service.base_memory("1000") is base
    client = serve(service)
    ask(client, "08:53", "a", mode="rules")
    assert len(base.ledger) == len(service.base_memory("1000").ledger)
    assert base.episodes("TW", "U00803") == []


def test_ask_still_has_the_old_fields() -> None:
    body = ask(serve(offline_service()), "08:53", "s")
    for name in ("text", "decision", "sources", "path", "verified", "abstained", "trace", "not_trusted", "usage", "cost_line"):
        assert name in body
