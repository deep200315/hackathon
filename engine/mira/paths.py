"""Where the organisers' kit data lives: kit/Mira/data at the repo root, or MIRA_DATA if set."""
import os
from pathlib import Path

REPO = Path(__file__).resolve().parents[2]


def shuttle_data(size: str) -> Path:
    """The shuttle folder for one company size ("1000" or "10000")."""
    root = Path(os.environ.get("MIRA_DATA", REPO / "kit" / "Mira" / "data"))
    return root / size / "shuttle"
