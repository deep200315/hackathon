"""Track 01 - which Priya Rao? Resolve a name to one eligible active member."""
from collections import defaultdict
from pathlib import Path
from typing import Dict, Iterable, List, Tuple, Union

from tracks.common import Row, read_jsonl

QUERY_FILE = "people_queries.jsonl"
Key = Tuple[str, str, str]


class Index:
    """Directory rows grouped by (org, route, name) and by (org, route, id)."""

    def __init__(self, rows: Iterable[Row]) -> None:
        self.by_name: Dict[Key, List[Row]] = defaultdict(list)
        self.by_id: Dict[Key, List[Row]] = defaultdict(list)
        for original in rows:
            r = dict(original)  # the index owns its rows so deactivate() leaves the source alone
            self.by_name[(r["org"], r["route"], normalise(r["name"]))].append(r)
            self.by_id[(r["org"], r["route"], r["id"])].append(r)


def normalise(name: str) -> str:
    """Trim, collapse inner spaces and casefold; a missing name becomes empty."""
    return " ".join((name or "").split()).casefold()


def qualifies(r: Row, q: Row) -> bool:
    """The one eligibility rule: org, route, active member, role and name (or `me`)."""
    if not (r["org"] == q["org"] and r["route"] == q["route"]
            and r["state"] == "member" and r["active"]):
        return False
    if q["role"] is not None and r["role"] != q["role"]:
        return False
    wanted = normalise(q["name"])
    return r["id"] == q["caller"] if wanted == "me" else normalise(r["name"]) == wanted


def decide(q: Row, matches: List[Row]) -> Row:
    """Exactly one match -> match, several -> ask, none -> none."""
    if len(matches) == 1:
        return {"q": q["q"], "action": "match", "user": matches[0]["id"]}
    return {"q": q["q"], "action": "ask" if matches else "none", "user": None}


def load_tables(data_dir: Path) -> List[Row]:
    """Read the directory rows."""
    return read_jsonl(Path(data_dir) / "directory.jsonl")


def read_queries(data_dir: Path) -> List[Row]:
    """Read the people queries."""
    return read_jsonl(Path(data_dir) / QUERY_FILE)


def build_index(rows: Iterable[Row]) -> Index:
    """Index directory rows for lookups."""
    return Index(rows)


def prepare(data_dir: Path) -> Index:
    """Load the directory and build its index."""
    return build_index(load_tables(data_dir))


def candidates(index: Index, q: Row) -> List[Row]:
    """Rows worth inspecting for this query (same org and route, name or caller)."""
    if normalise(q["name"]) == "me":
        return index.by_id.get((q["org"], q["route"], q["caller"]), [])
    return index.by_name.get((q["org"], q["route"], normalise(q["name"])), [])


def answer(index: Index, q: Row) -> Row:
    """Answer one query from the index."""
    return decide(q, [r for r in candidates(index, q) if qualifies(r, q)])


def baseline_answer(rows: List[Row], q: Row) -> Row:
    """Same answer by scanning every directory row."""
    return decide(q, [r for r in rows if qualifies(r, q)])


def mean_inspected(state: Union[Index, List[Row]], queries: List[Row]) -> float:
    """Average directory rows inspected per lookup: index candidates, or every row for the baseline."""
    if isinstance(state, Index):
        return sum(len(candidates(state, q)) for q in queries) / len(queries)
    return float(len(state))


def deactivate(index: Index, user: str) -> None:
    """Demo helper: mark a user inactive; later answers must reflect it."""
    for bucket in index.by_id.values():
        for r in bucket:
            if r["id"] == user:
                r["active"] = False


def directory_counts(rows: Iterable[Row], org: str) -> Dict[str, int]:
    """Counts shown in the demo for one org."""
    mine = [r for r in rows if r["org"] == org]
    members = [r for r in mine if r["state"] == "member"]
    return {
        "members": len(members),
        "active": sum(r["active"] for r in members),
        "deactivated": sum(not r["active"] for r in members),
        "invites": sum(r["state"] == "invite" for r in mine),
        "orphans": sum(r["state"] == "orphan" for r in mine),
    }


def explain(index: Index, q: Row) -> List[str]:
    """Plain-language preview; never mentions people excluded by the rules."""
    matches = [r for r in candidates(index, q) if qualifies(r, q)]
    if not matches:
        return ["No eligible active member matches that name on this route."]
    if len(matches) == 1:
        return [f"One match: {matches[0]['id']} ({matches[0]['role']})."]
    roles = sorted({r["role"] for r in matches})
    if len(roles) == 1:
        return [f"{len(matches)} people share that name and the same role ({roles[0]}); ask for another detail."]
    return [f"{len(matches)} people match; ask which role: {' or '.join(roles)}."]
