"""HTTP contract of the Renewal ("Leena's desk") endpoints, checked against the kit's pilot and rollout data.

Expected values are read by hand from the records (kit/Renewal/PUNE-CASE.md and data/1000/renewal):
task x79d7179279ab "Confirm bus reservation with Kavya" is owned by Arjun Mehta (buyer, x3a55a8c76652) and
due 15:30; the agreement xe0bab9171b00 sets the 17:00 cut-off. Rider B xf193cf1f065f lifts today's charge to
INR 52,80,000; quote xd45d4a1e193d (Fleet + Dispatch INR 58,08,000) is a 10.00% increase. The VP's newest vote
on it is x89062471f7b3 "hold". Nisha Paul (backup, xac8a486478f2) accepts hand-off x130512d1091d at 16:20 and
sends the valid HOLD x1621e74b446a at 16:47. Kavya Rao (analyst, xae53c8ef8e92) loses access at 15:40.
"""
import re
import subprocess
import sys
from pathlib import Path
from typing import Any, Dict

import pytest
from fastapi.testclient import TestClient

from app.chief_service import ChiefService, get_service
from app.config import Settings
from app.main import app
from app.renewal_service import RenewalService, get_renewal_service

TASK = "x79d7179279ab"
LEENA = "xaa10b75e30fd"
KAVYA = "xae53c8ef8e92"
ARJUN = "x3a55a8c76652"
NISHA = "xac8a486478f2"
ID = re.compile(r"^x[0-9a-f]{12}$")
BACKEND = Path(__file__).resolve().parents[1]


@pytest.fixture(scope="module")
def client() -> TestClient:
    settings = Settings(_env_file=None, GEMINI_API_KEY=None)
    renewal = RenewalService(settings)
    chief = ChiefService(settings)
    app.dependency_overrides[get_renewal_service] = lambda: renewal
    app.dependency_overrides[get_service] = lambda: chief
    yield TestClient(app)
    app.dependency_overrides.clear()


def answer(client: TestClient, at: str, viewer: str = LEENA, task: str = TASK, size: str = "1000") -> Dict[str, Any]:
    response = client.get("/api/renewal/answer", params={"size": size, "task": task, "viewer": viewer, "at": at})
    assert response.status_code == 200, response.text
    return response.json()


def ids_in(value: Any) -> set:
    """Every record id inside an engine row."""
    if isinstance(value, str):
        return {value} if ID.match(value) else set()
    if isinstance(value, dict):
        return set().union(*(ids_in(item) for item in value.values())) if value else set()
    if isinstance(value, list):
        return set().union(*(ids_in(item) for item in value)) if value else set()
    return set()


# ---- cases ------------------------------------------------------------------------------------

def test_cases_put_the_pilot_task_first_with_leena_and_kavya(client: TestClient) -> None:
    cases = client.get("/api/renewal/cases", params={"size": "1000"}).json()
    first = cases[0]
    assert first["task"] == TASK
    assert first["title"] == "Confirm bus reservation with Kavya"
    assert first["agreement_title"] == "Pune / Copperleaf Coaches / Night shift renewal SIGNED"
    assert first["room"] == "room0d8cfacf8903"
    assert first["owner"] == {"id": ARJUN, "name": "Arjun Mehta", "role": "buyer"}
    assert first["due"] == "15:30"
    assert [(q["at"], q["viewer"]["name"]) for q in first["questions"]] == [
        ("16:12", "Leena Das"), ("16:12", "Kavya Rao"), ("16:24", "Leena Das"), ("16:36", "Leena Das"),
        ("16:43", "Leena Das"), ("16:48", "Leena Das"), ("17:01", "Leena Das")]
    assert first["questions"][0]["id"] == "x29e267e6f08b"
    assert first["questions"][1]["viewer"] == {"id": KAVYA, "name": "Kavya Rao", "role": "analyst"}
    assert first["questions"][0]["text"].startswith("Has anyone secured the buses with Kavya?")


def test_cases_cover_every_task_that_has_questions(client: TestClient) -> None:
    cases = client.get("/api/renewal/cases", params={"size": "1000"}).json()
    assert len(cases) == 20
    assert len({case["task"] for case in cases}) == 20
    assert all(case["questions"] for case in cases)


def test_rollout_cases_open_with_the_task_of_the_rollout_question(client: TestClient) -> None:
    cases = client.get("/api/renewal/cases", params={"size": "10000"}).json()
    assert cases[0]["task"] == "xffe6c469b0f2"
    assert cases[0]["questions"][0]["id"] == "x3f117b2f2c07"   # the opening question leads its minute
    assert cases[0]["questions"][0]["viewer"]["name"] == "Leena Das"


# ---- answer -----------------------------------------------------------------------------------

def test_leena_at_1612_sees_arjun_overdue_and_a_ten_percent_increase(client: TestClient) -> None:
    body = answer(client, "16:12")
    row = body["row"]
    assert body["authorised"] is True
    assert row["agreement"]["current"] == 5280000
    assert row["price"]["bps"] == 1000
    assert row["price"]["annual"] == 5808000
    assert row["approval"]["over_limit"] is True
    assert row["approval"]["cleared"] is False
    assert row["followup"]["state"] == "overdue"
    assert row["followup"]["owner"] == ARJUN
    assert row["next"]["action"] == "request_hold"
    assert row["next"]["reminder"] == "keep"
    assert body["explain"].startswith("Question x29e267e6f08b at 2026-12-14T16:12+05:30 (viewer xaa10b75e30fd)")


def test_answer_between_questions_explains_a_console_question(client: TestClient) -> None:
    assert answer(client, "16:13")["explain"].startswith("Question console at 2026-12-14T16:13+05:30")


def test_answer_names_every_id_in_the_row(client: TestClient) -> None:
    body = answer(client, "16:12")
    assert ids_in(body["row"]) <= set(body["names"])
    names = body["names"]
    assert names[ARJUN] == {"label": "Arjun Mehta", "kind": "staff", "role": "buyer", "status": None}
    assert names["x89062471f7b3"]["kind"] == "signoff"
    assert names["x89062471f7b3"]["status"] == "hold"
    assert names["x31a1fa36f089"]["status"] == "cleared"
    assert names["xd45d4a1e193d"]["label"] == "Copperleaf Coaches / Renewal FINAL r2"
    assert names["xd45d4a1e193d"]["status"] == "issued"
    assert names["x644f190f879f"]["kind"] == "mail"
    assert names["xec21a9c1ba3a"]["kind"] == "chat"
    assert names["x414554e45b39"]["kind"] == "reminder"


def test_leena_at_1624_sees_nisha_after_the_handoff(client: TestClient) -> None:
    body = answer(client, "16:24")
    assert body["row"]["followup"]["owner"] == NISHA
    assert body["row"]["followup"]["handoff"] == "x130512d1091d"
    assert body["row"]["next"]["reminder"] == "replace"
    assert body["names"]["x130512d1091d"]["kind"] == "handoff"
    assert body["names"]["x130512d1091d"]["status"] == "accepted"
    assert body["names"][NISHA]["label"] == "Nisha Paul"


def test_kavya_after_her_revocation_gets_nothing_about_the_task(client: TestClient) -> None:
    body = answer(client, "16:12", viewer=KAVYA)
    assert body["authorised"] is False
    assert body["row"] == {"agreement": None, "price": None, "approval": None, "followup": None, "next": None}
    assert body["names"] == {}
    assert body["viewer"] == {"id": KAVYA, "name": "Kavya Rao", "role": "analyst"}
    assert body["access"] == {"state": "revoke", "at": "15:40"}
    text = str(body)
    for leak in (ARJUN, "Arjun", "Copperleaf", "PN-N12", "room0d8cfacf8903", "xd45d4a1e193d"):
        assert leak not in text


def test_answer_row_is_exactly_the_engine_row_for_the_pilot_question(client: TestClient) -> None:
    explained = client.get("/api/renewal/explain/x29e267e6f08b", params={"size": "1000"}).json()
    assert answer(client, "16:12")["row"] == explained["row"]


def test_answer_accepts_an_iso_time_with_offset(client: TestClient) -> None:
    assert answer(client, "2026-12-14T11:12:00+00:00")["row"]["next"]["action"] == "review_price"


# ---- timeline ---------------------------------------------------------------------------------

def test_timeline_follows_the_promise_from_open_to_late(client: TestClient) -> None:
    response = client.get("/api/renewal/timeline",
                          params={"size": "1000", "task": TASK, "viewer": LEENA, "from": "15:00", "to": "17:30"})
    assert response.status_code == 200, response.text
    cells = {cell["at"]: cell for cell in response.json()["cells"]}
    assert len(cells) == 151
    assert cells["15:30"]["followup_state"] == "open"
    assert cells["15:31"]["followup_state"] == "overdue"
    assert cells["16:19"]["owner"] == ARJUN
    assert cells["16:20"]["owner"] == NISHA
    assert cells["16:30"]["over_limit"] is True
    assert cells["16:31"]["over_limit"] is False
    assert cells["16:42"]["cleared"] is True
    assert cells["16:42"]["action"] == "review_price"
    assert cells["16:46"]["receipt"] is False
    # Nisha's HOLD reaches the desk at 16:47, before the 17:00 cut-off: the promise ends "late", never "expired".
    assert cells["16:47"] == {"at": "16:47", "action": "closed", "followup_state": "late", "owner": NISHA,
                              "over_limit": False, "cleared": True, "paused": False, "receipt": True}
    assert cells["17:00"]["followup_state"] == "late"


def test_timeline_expires_at_the_cutoff_when_nobody_sent_the_hold(client: TestClient) -> None:
    cells = {cell["at"]: cell for cell in client.get("/api/renewal/timeline", params={
        "size": "1000", "task": "x110007e08de4", "viewer": "x504246e49e86", "from": "16:00", "to": "16:30"}
    ).json()["cells"]}
    assert cells["16:19"]["followup_state"] == "overdue"
    assert cells["16:20"]["followup_state"] == "expired"
    assert cells["16:20"]["action"] == "escalate"


def test_timeline_for_kavya_is_empty_because_she_never_held_a_grant_on_this_room(client: TestClient) -> None:
    cells = client.get("/api/renewal/timeline", params={
        "size": "1000", "task": TASK, "viewer": KAVYA, "from": "15:00", "to": "17:30"}).json()["cells"]
    assert len(cells) == 151
    assert cells[0] == {"at": "15:00", "action": None, "followup_state": None, "owner": None,
                        "over_limit": None, "cleared": None, "paused": None, "receipt": None}
    assert all(cell["action"] is None for cell in cells)


def test_kavya_before_the_revocation_has_no_access_row_at_all(client: TestClient) -> None:
    body = answer(client, "15:39", viewer=KAVYA)
    assert body["authorised"] is False
    assert body["access"] == {"state": "none", "at": None}


# ---- explain ----------------------------------------------------------------------------------

def test_explain_returns_the_engine_row_and_plain_text(client: TestClient) -> None:
    body = client.get("/api/renewal/explain/x29e267e6f08b", params={"size": "1000"}).json()
    assert body["row"]["price"]["bps"] == 1000
    assert body["text"].startswith("Question x29e267e6f08b at 2026-12-14T16:12+05:30 (viewer xaa10b75e30fd)")
    assert "Tempting claim: supplier email x644f190f879f says the increase is 8.0%" in body["text"]


def test_explain_unknown_question_is_404(client: TestClient) -> None:
    assert client.get("/api/renewal/explain/xdoesnotexist", params={"size": "1000"}).status_code == 404


# ---- bad input --------------------------------------------------------------------------------

@pytest.mark.parametrize("at", ["4pm", "25:00", "16:61", "2026-12-14T16:12", ""])
def test_bad_time_is_400(client: TestClient, at: str) -> None:
    response = client.get("/api/renewal/answer", params={"size": "1000", "task": TASK, "viewer": LEENA, "at": at})
    assert response.status_code == 400
    assert "time" in response.json()["detail"]


def test_bad_size_is_400_everywhere(client: TestClient) -> None:
    assert client.get("/api/renewal/cases", params={"size": "7"}).status_code == 400
    assert client.get("/api/renewal/answer", params={
        "size": "7", "task": TASK, "viewer": LEENA, "at": "16:12"}).status_code == 400
    assert client.get("/api/renewal/timeline", params={"size": "7", "task": TASK, "viewer": LEENA}).status_code == 400
    assert client.get("/api/renewal/explain/x29e267e6f08b", params={"size": "7"}).status_code == 400


def test_unknown_task_or_viewer_is_404(client: TestClient) -> None:
    assert client.get("/api/renewal/answer", params={
        "size": "1000", "task": "xnosuchtask00", "viewer": LEENA, "at": "16:12"}).status_code == 404
    assert client.get("/api/renewal/answer", params={
        "size": "1000", "task": TASK, "viewer": "xnosuchperson", "at": "16:12"}).status_code == 404
    assert client.get("/api/renewal/timeline", params={
        "size": "1000", "task": "xnosuchtask00", "viewer": LEENA}).status_code == 404


def test_timeline_range_must_run_forward_and_stay_short(client: TestClient) -> None:
    base = {"size": "1000", "task": TASK, "viewer": LEENA}
    assert client.get("/api/renewal/timeline", params={**base, "from": "17:00", "to": "16:00"}).status_code == 400
    assert client.get("/api/renewal/timeline", params={**base, "from": "08:00", "to": "17:00"}).status_code == 400


# ---- health and isolation from the Mira engine -------------------------------------------------

def test_health_lists_renewal_sizes_beside_the_mira_fields(client: TestClient) -> None:
    body = client.get("/health").json()
    assert body["renewal_sizes"] == ["1000", "10000"]
    assert body["sizes"] == ["1000", "10000"]
    assert body["status"] == "ok"
    assert body["model"]["configured"] is False


def test_renewal_sizes_are_empty_when_the_data_is_missing(tmp_path: Path) -> None:
    service = RenewalService(Settings(_env_file=None, RENEWAL_DATA=tmp_path))
    assert service.sizes() == []


ISOLATION = """
import sys
from pathlib import Path
from app.config import Settings, get_settings
Settings.model_config["env_file"] = None  # like conftest: never read backend/.env in tests
{first}
{second}
import chief, solve, renew
settings = get_settings()
engine, renewal = str(settings.ENGINE_DIR), str(settings.RENEWAL_DIR)
assert Path(chief.__file__).resolve().parent == settings.ENGINE_DIR.resolve(), chief.__file__
assert Path(solve.__file__).resolve().parent == settings.ENGINE_DIR.resolve(), solve.__file__
assert Path(renew.__file__).resolve().parent.parent == settings.RENEWAL_DIR.resolve(), renew.__file__
assert sys.path.index(engine) < sys.path.index(renewal), sys.path
print("ok")
"""


@pytest.mark.parametrize("order", [("chief_service", "renewal_service"), ("renewal_service", "chief_service")])
def test_mira_imports_still_resolve_to_engine_after_the_renewal_service(order: tuple) -> None:
    script = ISOLATION.format(first="import app.{}".format(order[0]), second="import app.{}".format(order[1]))
    done = subprocess.run([sys.executable, "-c", script], cwd=BACKEND, capture_output=True, text=True, timeout=120,
                          env={"PATH": "/usr/bin:/bin", "PYTHONPATH": str(BACKEND)})
    assert done.returncode == 0, done.stderr
    assert done.stdout.strip() == "ok"
