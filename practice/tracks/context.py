"""Track 03 - can I print the sign? Evidence, decision and a budgeted context packet."""
from collections import defaultdict
from pathlib import Path
from typing import Dict, Iterable, List, Optional, Tuple

from tracks.common import Row, read_jsonl

QUERY_FILE = "context_queries.jsonl"
Scope = Tuple[str, str, str]


class Index:
    """Blocks grouped by (org, route, day)."""

    def __init__(self, blocks: Iterable[Row]) -> None:
        self.by_scope: Dict[Scope, List[Row]] = defaultdict(list)
        for b in blocks:
            self.by_scope[(b["org"], b["route"], b["day"])].append(b)


def eligible(b: Row, q: Row) -> bool:
    """Exact org, route and day, and readable by the query's viewer."""
    return (b["readable"] and b["org"] == q["org"]
            and b["route"] == q["route"] and b["day"] == q["day"])


def best(blocks: Iterable[Row], kind: str, state: str) -> Optional[Row]:
    """Highest revision among blocks of this kind in this state."""
    pool = [b for b in blocks if b["kind"] == kind and b["state"] == state]
    return max(pool, key=lambda b: b["rev"]) if pool else None


def authorising_gate(docs: Optional[Row], board: Optional[Row]) -> Optional[int]:
    """The gate both records agree on, else None (a hold)."""
    if docs and board and docs["gate"] == board["gate"]:
        return docs["gate"]
    return None


def pick_guides(blocks: Iterable[Row], gate: int, room: int) -> List[Row]:
    """Cheapest approved guide per topic, then as many topics as fit in `room`."""
    cheapest: Dict[str, Row] = {}
    for b in sorted(blocks, key=lambda b: (b["cost"], b["id"])):
        if b["kind"] == "guide" and b["state"] == "approved" and b["gate"] == gate:
            cheapest.setdefault(b["topic"], b)
    chosen: List[Row] = []
    for b in sorted(cheapest.values(), key=lambda b: (b["cost"], b["id"])):
        if b["cost"] <= room:
            chosen.append(b)
            room -= b["cost"]
    return chosen


def evidence(blocks: List[Row]) -> Tuple[Optional[Row], Optional[Row]]:
    """Selected approved docs and confirmed board among eligible blocks."""
    return best(blocks, "docs", "approved"), best(blocks, "board", "confirmed")


def decide(q: Row, blocks: List[Row]) -> Row:
    """Print or hold, with citations and the packed context."""
    docs, board = evidence(blocks)
    cited = [b for b in (docs, board) if b]
    gate = authorising_gate(docs, board)
    packed = [b["id"] for b in cited]
    if gate is not None:
        room = q["budget"] - sum(b["cost"] for b in cited)
        packed += [b["id"] for b in pick_guides(blocks, gate, room)]
    return {"q": q["q"], "action": "print" if gate is not None else "hold", "gate": gate,
            "citations": [b["id"] for b in cited], "packed": packed}


def load_tables(data_dir: Path) -> List[Row]:
    """Read the evidence blocks."""
    return read_jsonl(Path(data_dir) / "blocks.jsonl")


def read_queries(data_dir: Path) -> List[Row]:
    """Read the context queries."""
    return read_jsonl(Path(data_dir) / QUERY_FILE)


def build_index(blocks: Iterable[Row]) -> Index:
    """Index blocks by org, route and day."""
    return Index(blocks)


def prepare(data_dir: Path) -> Index:
    """Load the blocks and build their index."""
    return build_index(load_tables(data_dir))


def scope_blocks(index: Index, q: Row) -> List[Row]:
    """Eligible blocks for a query, gathered from its scope bucket."""
    return [b for b in index.by_scope.get((q["org"], q["route"], q["day"]), []) if eligible(b, q)]


def answer(index: Index, q: Row) -> Row:
    """Answer one query from the index."""
    return decide(q, scope_blocks(index, q))


def baseline_answer(blocks: List[Row], q: Row) -> Row:
    """Same answer by scanning every block."""
    return decide(q, [b for b in blocks if eligible(b, q)])


def explain(index: Index, q: Row) -> List[str]:
    """Why print or hold, and what was packed. Unreadable blocks never appear."""
    blocks = scope_blocks(index, q)
    docs, board = evidence(blocks)
    result = decide(q, blocks)
    by_id = {b["id"]: b for b in blocks}
    lines = [f"docs: {docs['id'] + ' gate ' + str(docs['gate']) if docs else 'no approved docs record'}",
             f"board: {board['id'] + ' gate ' + str(board['gate']) if board else 'no confirmed board record'}"]
    if result["action"] == "print":
        spent = sum(by_id[i]["cost"] for i in result["packed"])
        lines.append(f"print gate {result['gate']}: docs and board agree")
        lines.append(f"packed {result['packed']} costing {spent} of {q['budget']} units")
    elif docs and board:
        lines.append("hold: docs and board disagree on the gate")
    else:
        lines.append("hold: both an approved docs record and a confirmed board record are needed")
    return lines
