"""Timestamp helpers: every instant is an aware datetime; output is India time."""
from datetime import datetime, timedelta, timezone

IST = timezone(timedelta(hours=5, minutes=30))


def parse_time(text: str) -> datetime:
    """Parse an ISO-8601 timestamp that carries a UTC offset into an aware datetime."""
    moment = datetime.fromisoformat(text)
    if moment.tzinfo is None:
        raise ValueError("timestamp has no UTC offset: " + text)
    return moment


def format_ist_minute(moment: datetime) -> str:
    """Render an instant in India time to the minute, e.g. 2026-12-14T13:45+05:30."""
    return moment.astimezone(IST).strftime("%Y-%m-%dT%H:%M+05:30")


def ist_day(moment: datetime) -> str:
    """The India calendar date of an instant, as YYYY-MM-DD."""
    return moment.astimezone(IST).strftime("%Y-%m-%d")


def at_ist(day: str, clock: str) -> datetime:
    """The instant of a HH:MM clock time on a YYYY-MM-DD India date."""
    return parse_time("{}T{}+05:30".format(day, clock))
