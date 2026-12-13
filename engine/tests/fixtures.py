"""Hand-written raw records shared by the unit tests (shape mirrors the shipped jsonl)."""
from typing import Optional


def alias(id: str, staff: str, email: str, start: str, end: Optional[str] = None, org: str = "TW") -> dict:
    return {"id": id, "org": org, "staff": staff, "email": email, "start": start, "end": end}


def staff(id: str, key: str, active: bool = True, org: str = "TW") -> dict:
    return {"id": id, "org": org, "staff": key, "name": "Someone", "active": active}


def mail(id: str, to: str, sent: str, received: str, first_line: str,
         sender: str = "tickets@tamarind.example", org: str = "TW") -> dict:
    return {"id": id, "org": org, "sender": sender, "to": to, "sent": sent, "received": received,
            "subject": "Your shift bus", "body": first_line + "\nHello, your shuttle is due at 9:10.",
            "thread": "t1"}


def dispatch(id: str, trip: str, kind: str, status: str, revision: int, at: str, gate: int,
             route: str = "R009", day: str = "2026-12-14", access_ends: Optional[str] = None,
             org: str = "TW") -> dict:
    return {"id": id, "org": org, "trip": trip, "route": route, "day": day, "at": at,
            "revision": revision, "kind": kind, "status": status, "gate": gate,
            "access_ends": access_ends, "departure": "09:10"}


def note(id: str, owner: str, text: str, start: str, forgot: Optional[str] = None, org: str = "TW") -> dict:
    return {"id": id, "org": org, "owner": owner, "text": text, "start": start, "forgot": forgot}


def question(id: str, login: str, at: str, org: str = "TW") -> dict:
    return {"id": id, "org": org, "login": login, "at": at, "text": "Which gate for my shift bus?"}
