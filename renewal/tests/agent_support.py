"""Shared helpers for the agent tests: the pilot data (read-only) and India-time clock values."""
from datetime import datetime
from pathlib import Path
from typing import Optional

from renew.timeutil import IST
from renew.workspace import Workspace, load_workspace

ROOT = Path(__file__).resolve().parent.parent
PILOT = ROOT.parent / "kit" / "Renewal" / "data" / "1000" / "renewal"
ROLLOUT = ROOT.parent / "kit" / "Renewal" / "data" / "10000" / "renewal"
ORG, TASK = "TW", "x79d7179279ab"
LEENA, ARJUN, NISHA = "xaa10b75e30fd", "x3a55a8c76652", "xac8a486478f2"
KAVYA_ANALYST, VP, OLD_VP, FINANCE = "xae53c8ef8e92", "x39d0d89b2229", "xcc1235e0f83d", "xfc80735f88ac"

_PILOT: Optional[Workspace] = None


def pilot() -> Workspace:
    """The pilot workspace, loaded once (tests must not add records to it: use fresh_pilot)."""
    global _PILOT
    if _PILOT is None:
        _PILOT = load_workspace(PILOT)
    return _PILOT


def fresh_pilot() -> Workspace:
    """A private copy of the pilot workspace that a test may change."""
    return load_workspace(PILOT)


def at(clock: str) -> datetime:
    """14 December 2026 at HH:MM India time."""
    hour, minute = (int(part) for part in clock.split(":"))
    return datetime(2026, 12, 14, hour, minute, tzinfo=IST)
