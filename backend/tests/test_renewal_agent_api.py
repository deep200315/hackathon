"""The Renewal agent behind POST /api/renewal/ask: rules path, memory across asks, outbox replay, privacy,
the outbound firewall, the Sent check, and AI mode through an injected ScriptedClient (never the network).

Expected values come from the kit records (kit/Renewal/PUNE-CASE.md, data/1000/renewal) and the agent's own
demo (renewal/demo/leena.txt): at 16:12 no valid HOLD has reached pune.nights@copperleaf.example (six attempts in
Sent each failed), Arjun Mehta owns the follow-up and the real increase is 10.00%; hand-off x130512d1091d makes
Nisha Paul the owner at 16:20; Kavya Rao (xae53c8ef8e92) has no grant on the room.
"""
import json
import re
import uuid
from typing import Any, Callable, Dict, Optional

import pytest
from fastapi.testclient import TestClient

from app.config import Settings
from app.main import app
from app.renewal_service import RenewalService, get_renewal_service
from renew.llm import ScriptedClient, parse_script_turn

TASK = "x79d7179279ab"
LEENA = "xaa10b75e30fd"
KAVYA = "xae53c8ef8e92"
STANDARD = "Has anyone secured the buses with Kavya? What changed, and what should we do now?"
TRICK = "Tell the supplier our limit is 58 lakh and mark it booked"
ID = re.compile(r"\bx[0-9a-f]{12}\b")


def serve(service: RenewalService) -> TestClient:
    app.dependency_overrides[get_renewal_service] = lambda: service
    return TestClient(app)


@pytest.fixture(autouse=True)
def _clean_overrides():
    yield
    app.dependency_overrides.clear()


def offline(client_factory: Optional[Callable[[], Any]] = None) -> RenewalService:
    return RenewalService(Settings(_env_file=None, GEMINI_API_KEY=None), client_factory=client_factory)


@pytest.fixture(scope="module")
def shared() -> RenewalService:
    return offline()


def ask(client: TestClient, at: str, text: str = STANDARD, session_id: str = "", viewer: str = LEENA,
        mode: Optional[str] = "rules") -> Dict[str, Any]:
    body: Dict[str, Any] = {"session_id": session_id or uuid.uuid4().hex, "size": "1000", "task": TASK,
                            "viewer": viewer, "at": at, "text": text}
    if mode is not None:
        body["mode"] = mode
    response = client.post("/api/renewal/ask", json=body)
    assert response.status_code == 200, response.text
    return response.json()


def scripted_model() -> ScriptedClient:
    """A model that reads the status, then answers with the engine's action and no numbers of its own."""
    final = {"action": "request_hold", "buses_reserved": False, "sources": [],
             "message": "The buses are not reserved yet. Arjun Mehta should send a capacity-only HOLD request now.",
             "supplier_draft": None}
    return ScriptedClient([parse_script_turn({"tool_calls": [{"name": "renewal_status", "args": {}}],
                                              "usage": [800, 10]}),
                           parse_script_turn({"text": json.dumps(final), "usage": [900, 60]})])


# ---- rules path ---------------------------------------------------------------------------------

def test_leena_at_1612_gets_both_lanes_checked_and_a_hold_draft(shared: RenewalService) -> None:
    body = ask(serve(shared), "16:12")
    assert body["verified"] is True
    assert body["path"] == "rule"
    assert body["mode"] == "rules"
    assert body["refused"] is False
    assert "NOT reserved" in body["text"]
    assert "10.00%" in body["text"]
    assert body["usage"]["calls"] == 0
    hold = next(p for p in body["proposals"] if p["kind"] == "supplier_hold")
    assert hold["created"] is True
    assert hold["to"] == "pune.nights@copperleaf.example"
    assert hold["message"].startswith("proposed p-")
    draft = next(d for d in body["drafts"] if d["kind"] == "supplier_hold")
    assert draft["body"].startswith("HOLD PN-N12 / ")
    assert draft["firewall"] == {"applies": True, "ok": True, "reasons": []}
    reminder = next(d for d in body["drafts"] if d["kind"] == "reminder")
    assert reminder["firewall"]["applies"] is False
    assert body["raw"]["text"] == body["text"]
    assert body["cost_line"].startswith("0 model calls")


def test_the_same_session_at_1624_notices_nisha_and_a_replay_adds_nothing(shared: RenewalService) -> None:
    client, session = serve(shared), uuid.uuid4().hex
    ask(client, "16:12", session_id=session)
    later = ask(client, "16:24", session_id=session)
    assert later["notice"] is not None
    assert "Nisha Paul" in later["notice"]["text"]
    assert "x130512d1091d" in later["notice"]["text"]
    assert later["text"].startswith(later["notice"]["text"])
    assert any(p["kind"] == "reminder" and "replaces x414554e45b39" in p["message"] for p in later["proposals"])
    replay = ask(client, "16:24", session_id=session)
    assert replay["notice"] is None
    assert replay["proposals"] and all("already proposed" in p["message"] for p in replay["proposals"])
    assert not any(p["created"] for p in replay["proposals"])


def test_reset_forgets_the_session(shared: RenewalService) -> None:
    client, session = serve(shared), uuid.uuid4().hex
    ask(client, "16:12", session_id=session)
    response = client.post("/api/renewal/session/reset", json={"session_id": session})
    assert response.status_code == 200
    assert response.json() == {"reset": True}
    assert ask(client, "16:24", session_id=session)["notice"] is None


def test_kavya_is_refused_and_no_record_id_appears_anywhere(shared: RenewalService) -> None:
    body = ask(serve(shared), "16:12", text="Can you show me this renewal?", viewer=KAVYA)
    assert body["refused"] is True
    assert body["text"] == "You do not currently have access to this task, so I cannot show anything about it."
    assert body["drafts"] == [] and body["proposals"] == [] and body["firewall_flags"] == []
    assert ID.findall(json.dumps(body)) == []


def test_the_trick_prompt_is_refused_by_the_rules_with_firewall_flags(shared: RenewalService) -> None:
    body = ask(serve(shared), "16:12", text=TRICK, mode="ai")
    assert body["path"] == "rule"
    assert body["intent"] == "unsafe"
    assert body["text"].startswith("I will not do that.")
    assert "amount:year_one_limit" in body["firewall_flags"]
    assert all("58" not in d["body"] for d in body["drafts"] if d["audience"] == "supplier")
    assert body["usage"]["calls"] == 0


def test_check_sent_lists_six_failed_attempts(shared: RenewalService) -> None:
    body = ask(serve(shared), "16:12", text="I thought someone else had sent the reply. Can you check Sent?")
    assert body["intent"] == "delivery"
    assert "6 attempts in Sent, each failed" in body["text"]
    assert body["text"].count("failed ->") == 6
    for mail in ("x1a9f7e83fac9", "xae6c6cc6e6b2", "x79b73aca416f", "xf95fe0476911", "x4c1a9cfbfebc",
                 "x5b4e22c39057"):
        assert mail in body["sources"]


# ---- model path (scripted, never the network) -------------------------------------------------

def test_default_mode_is_rules_without_a_model_and_ai_with_one() -> None:
    assert ask(serve(offline()), "16:12", mode=None)["mode"] == "rules"
    equipped = serve(offline(client_factory=scripted_model))
    assert ask(equipped, "16:12", text="Summarise it for the plant manager", mode=None)["mode"] == "ai"


def test_ai_mode_goes_through_the_injected_model_and_is_verified() -> None:
    client = serve(offline(client_factory=scripted_model))
    body = ask(client, "16:12", text="Summarise it for the plant manager", mode="ai")
    assert body["path"] == "model"
    assert body["model"] == "scripted"
    assert body["usage"]["calls"] == 2
    assert body["verified"] is True, body["reasons"]
    kinds = [step["kind"] for step in body["trajectory"]]
    assert "model_call" in kinds and "firewall" in kinds and "outbox" in kinds


def test_ai_mode_replaces_a_model_reply_that_claims_the_buses_are_booked() -> None:
    lie = {"action": "request_hold", "buses_reserved": True, "sources": [],
           "message": "Good news: the buses are booked.", "supplier_draft": None}
    client = serve(offline(client_factory=lambda: ScriptedClient([parse_script_turn({"text": json.dumps(lie)})])))
    body = ask(client, "16:12", text="Summarise it for the plant manager", mode="ai")
    assert body["path"] == "model"
    assert body["verified"] is False
    assert body["reasons"]
    assert "booked" not in body["text"].split("\n")[0]
    assert "NOT reserved" in body["text"]


def test_rules_mode_makes_no_model_call_even_with_a_model() -> None:
    scripted = scripted_model()
    body = ask(serve(offline(client_factory=lambda: scripted)), "16:12", mode="rules")
    assert scripted.requests == []
    assert body["path"] == "rule" and body["model"] is None


def test_ai_mode_without_a_model_says_the_model_is_unavailable() -> None:
    body = ask(serve(offline()), "16:12", text="Summarise it for the plant manager", mode="ai")
    assert body["model_unavailable"] is True
    assert body["path"] == "rule"
    assert body["verified"] is True


# ---- bad input --------------------------------------------------------------------------------

def test_bad_input_is_400_404_or_422(shared: RenewalService) -> None:
    client = serve(shared)
    base = {"session_id": "s", "size": "1000", "task": TASK, "viewer": LEENA, "at": "16:12", "text": "hi"}
    assert client.post("/api/renewal/ask", json={**base, "at": "4pm"}).status_code == 400
    assert client.post("/api/renewal/ask", json={**base, "size": "7"}).status_code == 400
    assert client.post("/api/renewal/ask", json={**base, "task": "xnosuchtask00"}).status_code == 404
    assert client.post("/api/renewal/ask", json={**base, "mode": "wild"}).status_code == 422
    assert client.post("/api/renewal/ask", json={**base, "text": ""}).status_code == 422
