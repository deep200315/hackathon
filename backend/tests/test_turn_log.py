"""The opt-in turn log: off by default, one line per turn when on, and never holding a forgotten note."""
import json
import uuid
from pathlib import Path
from typing import Any, Dict, List

import pytest
from fastapi.testclient import TestClient

from app.chief_service import ChiefService, get_service
from app.config import Settings
from app.main import app
from app.turn_log import TurnLog
from mira.audit import LeakAudit, fingerprint

MIRA = "mira.sen@tamarind.example"
MIRA_STAFF = "U00803"
NOTE_TEXT = "Wait by the blue kiosk"


@pytest.fixture(autouse=True)
def _clean_overrides():
    yield
    app.dependency_overrides.clear()


def serve(tmp_path: Path, logging: bool) -> TestClient:
    service = ChiefService(Settings(_env_file=None, GEMINI_API_KEY=None, CHIEF_LOG_TURNS=logging,
                                    CHIEF_LOG_DIR=tmp_path / "logs"))
    app.dependency_overrides[get_service] = lambda: service
    return TestClient(app)


def ask(client: TestClient, session_id: str, at: str, text: str = "Which gate for my shift bus?") -> Dict[str, Any]:
    body = {"session_id": session_id, "size": "1000", "login": MIRA, "at": at, "text": text, "mode": "rules"}
    response = client.post("/api/ask", json=body)
    assert response.status_code == 200, response.text
    return response.json()


def forget(client: TestClient, session_id: str) -> None:
    body = {"session_id": session_id, "size": "1000", "login": MIRA, "at": "08:53"}
    assert client.post("/api/forget", json=body).json()["forgotten"] is True


def turns(client: TestClient, session_id: str) -> List[Dict[str, Any]]:
    return client.get("/api/turns", params={"session_id": session_id}).json()["turns"]


def test_logging_is_off_by_default_and_writes_nothing(tmp_path: Path) -> None:
    client = serve(tmp_path, logging=False)
    ask(client, "s", "08:53")
    assert not (tmp_path / "logs").exists()
    assert client.get("/api/turns", params={"session_id": "s"}).json() == {"enabled": False, "turns": []}
    assert client.get("/health").json()["turn_log"] is False


def test_each_turn_is_logged_in_order_for_its_own_session(tmp_path: Path) -> None:
    client = serve(tmp_path, logging=True)
    session_id = uuid.uuid4().hex
    ask(client, session_id, "08:43")
    ask(client, session_id, "08:53")
    body = client.get("/api/turns", params={"session_id": session_id}).json()
    assert body["enabled"] is True
    first, second = body["turns"]
    assert (first["at"], second["at"]) == ("2026-12-14T08:43+05:30", "2026-12-14T08:53+05:30")
    assert (first["decision"]["gate"], second["decision"]["gate"]) == (4, 7)
    assert first["mode"] == "rules" and first["rider"] == ["TW", MIRA_STAFF]
    assert first["session_id"] == session_id and first["size"] == "1000" and first["login"] == MIRA
    assert first["trajectory"] and first["question"] and first["reply"] and first["logged_at"]
    assert turns(client, "another") == []
    assert client.get("/health").json()["turn_log"] is True


def test_forgetting_purges_the_note_from_the_file_and_logs_the_forget(tmp_path: Path) -> None:
    client = serve(tmp_path, logging=True)
    session_id = uuid.uuid4().hex
    ask(client, session_id, "08:53", text="What is my note?")
    path = tmp_path / "logs" / "turns.jsonl"
    assert "blue kiosk" in path.read_text(encoding="utf-8").lower()
    forget(client, session_id)
    assert "blue kiosk" not in path.read_text(encoding="utf-8").lower()
    ask(client, session_id, "08:53", text="What is my note?")
    assert "blue kiosk" not in path.read_text(encoding="utf-8").lower()
    logged = turns(client, session_id)
    assert [t["question"] for t in logged][0] == "Please forget my note"
    assert len(logged) == 2


def test_purge_keeps_only_lines_that_do_not_leak(tmp_path: Path) -> None:
    log = TurnLog(tmp_path / "turns.jsonl")
    rider = ["TW", MIRA_STAFF]
    log.append({"session_id": "s", "rider": rider, "reply": NOTE_TEXT})
    log.append({"session_id": "s", "rider": rider, "reply": "Gate 7"})
    audit = LeakAudit()
    audit.register(fingerprint(NOTE_TEXT), ("TW", MIRA_STAFF))
    log.purge(audit)
    assert [t["reply"] for t in log.turns("s")] == ["Gate 7"]


def test_purge_with_nothing_to_drop_leaves_the_file_untouched(tmp_path: Path) -> None:
    log = TurnLog(tmp_path / "turns.jsonl")
    log.purge(LeakAudit())  # no file yet
    log.append({"session_id": "s", "rider": None, "reply": "Gate 7"})
    before = (tmp_path / "turns.jsonl").read_bytes()
    log.purge(LeakAudit())
    assert (tmp_path / "turns.jsonl").read_bytes() == before
