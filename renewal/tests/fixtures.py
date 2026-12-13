"""Hand-written raw records (shape mirrors the shipped jsonl) and one small, complete scenario."""
from typing import Dict, List, Optional

from renew.store import Store

ORG, ROOM = "TW", "roomA"
LOT, DESK, SUPPLIER = "PN-N12", "desk@copperleaf.example", "kavya@copperleaf.example"
AGREEMENT_TEXT = (
    "Pune / Copperleaf / Night shift renewal\nSchedule PN-N12. Service for the night shift. Signed by both parties.\n"
    "Fleet | INR 4,00,000 | month\nRefundable deposit | INR 1,25,000 | once\n"
    "Only offers from kavya@copperleaf.example count.\n"
    "Write to desk@copperleaf.example before 2026-12-14T17:00+05:30 to keep 12 buses available until "
    "2026-12-15T17:00+05:30. Only the assigned buyer or procurement lead can exercise this option.")


def staff(id: str, email: str, role: str = "staff", org: str = ORG) -> dict:
    return {"id": id, "org": org, "name": "Name " + id, "email": email, "role": role, "active": True}


def task(id: str = "T", owner: str = "B", source: str = "A", due: str = "2026-12-14T15:30+05:30",
         at: str = "2026-12-12T09:00+05:30", room: str = ROOM, org: str = ORG) -> dict:
    return {"id": id, "org": org, "room": room, "at": at, "source": source, "origin": "o", "owner": owner,
            "due": due, "title": "Confirm", "summary": "s"}


def agreement(id: str = "A", text: str = AGREEMENT_TEXT, org: str = ORG, room: str = ROOM,
              at: str = "2026-08-09T14:40+05:30") -> dict:
    return {"id": id, "org": org, "room": room, "at": at, "kind": "agreement", "title": "Agreement",
            "author": None, "docket": "f", "parent": None, "status": "signed", "effective": at, "text": text}


def rider(id: str, series: str, line: str, at: str, effective: Optional[str] = None, status: str = "signed",
          parent: str = "A", org: str = ORG, room: str = ROOM) -> dict:
    return {"id": id, "org": org, "room": room, "at": at, "kind": "amendment", "title": "Rider " + series,
            "author": None, "docket": "f", "parent": parent, "status": status, "effective": effective or at,
            "text": "Change. Replace earlier copies.\n" + line, "series": series}


def quote(id: str, revision: int, lines: str, at: str = "2026-12-14T12:50+05:30", lot: str = LOT,
          status: str = "issued", access_ends: Optional[str] = None, effective: Optional[str] = None,
          parent: str = "A", org: str = ORG, room: str = ROOM) -> dict:
    return {"id": id, "org": org, "room": room, "at": at, "kind": "quotation", "title": "Renewal r%d" % revision,
            "author": None, "docket": "f", "parent": parent, "status": status, "effective": effective or at,
            "text": "Tariff letter. Quoted separately.\n" + lines, "revision": revision, "lot": lot,
            "access_ends": access_ends}


def mail(id: str, at: str, sender: str = SUPPLIER, to: str = "leena@tamarind.example", body: str = "Hello",
         delivery: str = "received", files: Optional[List[str]] = None, org: str = ORG, room: str = ROOM) -> dict:
    return {"id": id, "org": org, "room": room, "at": at, "thread": "th", "sender": sender, "to": to,
            "subject": "s", "body": body, "delivery": delivery, "files": files or []}


def access(id: str, at: str, state: str, viewer: str = "L", org: str = ORG, room: str = ROOM) -> dict:
    return {"id": id, "org": org, "room": room, "at": at, "viewer": viewer, "state": state}


def policy(id: str, at: str = "2026-12-10T04:20+05:30", vp: str = "V", finance: str = "F", max_bps: int = 600,
           year_one_limit: int = 5800000, org: str = ORG, room: str = ROOM) -> dict:
    return {"id": id, "org": org, "room": room, "at": at, "vp": vp, "finance": finance, "max_bps": max_bps,
            "year_one_limit": year_one_limit, "note": "n"}


def signoff(id: str, at: str, quote: str, by: str, decision: str, org: str = ORG, room: str = ROOM) -> dict:
    return {"id": id, "org": org, "room": room, "at": at, "quote": quote, "by": by, "decision": decision}


def chat(id: str, at: str, writer: str, text: str, link: str = "T", org: str = ORG, room: str = ROOM) -> dict:
    return {"id": id, "org": org, "room": room, "at": at, "writer": writer, "text": text, "link": link}


def handoff(id: str, at: str, to: str, status: str, task: str = "T", org: str = ORG, room: str = ROOM) -> dict:
    return {"id": id, "org": org, "room": room, "at": at, "task": task, "to": to, "status": status}


def reminder(id: str, at: str, owner: str, due: str, status: str, task: str = "T", org: str = ORG,
             room: str = ROOM) -> dict:
    return {"id": id, "org": org, "room": room, "at": at, "task": task, "owner": owner, "due": due,
            "status": status}


def question(id: str = "Q", at: str = "2026-12-14T16:12+05:30", viewer: str = "L", task: str = "T",
             org: str = ORG) -> dict:
    return {"id": id, "org": org, "viewer": viewer, "task": task, "at": at, "text": "?"}


# the day's quotes: r1 old, r2 current (annual 1,00,000 x ... see tests)
Q1_LINES = "Fleet | INR 57,60,000 | year\nDispatch | INR 18,000 | month\nMobilisation | INR 1,80,000 | once"
Q2_LINES = ("Fleet | INR 4,75,200 | month\nDispatch | INR 8,800 | month\nOptional GPS | INR 9,500 | month\n"
            "Mobilisation | INR 1,20,000 | once\nRefundable deposit | INR 1,80,000 | once")


def scenario() -> Dict[str, List[dict]]:
    """A complete grantable room: agreement 48,00,000 + rider 40,000/month -> current 52,80,000.

    r2 annual = (4,75,200 + 8,800) x 12 = 58,08,000, increase 5,28,000 = 1000 bps, year one 59,28,000.
    Question time 16:12 IST, owner B, lead L, VP V, finance F.
    """
    return {
        "staff": [staff("L", "leena@tamarind.example", "lead"), staff("B", "arjun@tamarind.example", "buyer"),
                  staff("N", "nisha@tamarind.example", "backup"), staff("V", "vikram@tamarind.example", "vp"),
                  staff("F", "neha@tamarind.example", "finance")],
        "tasks": [task()],
        "documents": [
            agreement(),
            rider("RB", "B", "Standby vehicles | INR 40,000 | month\nOne-time fit-out | INR 45,000 | once",
                  "2026-12-11T22:00+05:30", "2026-12-13T07:20+05:30"),
            quote("Q1", 1, Q1_LINES, "2026-12-13T00:35+05:30"),
            quote("Q2", 2, Q2_LINES),
        ],
        "mail": [
            mail("M1", "2026-12-13T00:40+05:30", body="old", files=["Q1"]),
            mail("M2", "2026-12-14T12:55+05:30", body="The fleet increase is 8.0%.", files=["Q2"]),
        ],
        "access": [access("AC1", "2026-12-01T00:00+05:30", "grant")],
        "policy": [policy("P1")],
        "signoffs": [], "chat": [], "handoffs": [], "reminders": [],
    }


def build(tables: Optional[Dict[str, List[dict]]] = None) -> Store:
    """A Store loaded from raw tables (the scenario by default)."""
    store = Store()
    for name, rows in (tables or scenario()).items():
        for raw in rows:
            store.add(name, raw)
    return store
