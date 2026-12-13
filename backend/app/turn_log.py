"""An opt-in, append-only log of chat turns (one JSON line each), purged when a note is forgotten."""
import json
import threading
from pathlib import Path
from typing import List, Optional, Tuple

from mira.audit import LeakAudit


class TurnLog:
    """JSON lines in one file. Safe to share between request threads."""

    def __init__(self, path: Path) -> None:
        self._path = path
        self._lock = threading.Lock()

    def append(self, entry: dict) -> None:
        """Write one entry as a line, creating the folder on first use."""
        line = json.dumps(entry, ensure_ascii=False, sort_keys=True)
        with self._lock:
            self._path.parent.mkdir(parents=True, exist_ok=True)
            with self._path.open("a", encoding="utf-8") as sink:
                sink.write(line + "\n")

    def turns(self, session_id: str) -> List[dict]:
        """The entries of one session, in the order they were written."""
        with self._lock:
            entries = [json.loads(line) for line in self._lines()]
        return [entry for entry in entries if entry.get("session_id") == session_id]

    def purge(self, audit: LeakAudit) -> None:
        """Rewrite the file without any line that quotes a forgotten text (a no-op when none does)."""
        with self._lock:
            lines = self._lines()
            keep = [line for line in lines if not audit.leaks(line, _rider_of(line))]
            if len(keep) == len(lines):
                return
            self._path.write_text("".join(line + "\n" for line in keep), encoding="utf-8")

    def _lines(self) -> List[str]:
        if not self._path.exists():
            return []
        return [line for line in self._path.read_text(encoding="utf-8").splitlines() if line]


def _rider_of(line: str) -> Optional[Tuple[str, str]]:
    rider = json.loads(line).get("rider")
    return None if rider is None else (rider[0], rider[1])
