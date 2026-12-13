"""Track 04 - the 9:00 rush. Integer-millisecond schedule on N workers, with a validator."""
import heapq
from typing import Dict, Iterable, List, Optional, Set, Tuple

from tracks.common import Row, p95

FULL_MS, BASIC_MS, FAIL_MS = 1200, 250, 400
BACKOFF_MS = 2000
OPEN_DEADLINE_MS = 120000
HORIZON_MS = 300000
DEPARTURE = "09:10"
HOLD_TEXT = "We're still checking your gate. Please ask the transport desk."
DURATION = {"full": FULL_MS, "basic": BASIC_MS}

Attempt = Row


def open_users(events: Iterable[Row]) -> Set[str]:
    """Users with any `open` trigger."""
    return {e["user"] for e in events if e["trigger"] == "open"}


def f_max(workers: int, n_users: int, fails: int) -> int:
    """Capacity bound on full deliveries: every user costs a basic, each full adds 950 ms."""
    spare = workers * HORIZON_MS - BASIC_MS * n_users - FAIL_MS * fails
    return min(n_users, max(0, spare // (FULL_MS - BASIC_MS)))


def choose_modes(jobs: List[Row], opens: Set[str], fulls: int) -> Dict[str, str]:
    """Open users first, then other users by id, get `full` until `fulls` are used."""
    order = sorted(jobs, key=lambda j: (j["user"] not in opens, j["user"]))
    return {j["user"]: "full" if i < fulls else "basic" for i, j in enumerate(order)}


def tier(job: Row, mode: str, is_open: bool, failing: bool) -> int:
    """Scheduling priority: open work first, other failures early, then fulls, then basics."""
    if is_open:
        return 0 if failing else 1
    return 2 if failing else (3 if mode == "full" else 4)


def simulate(jobs: List[Row], opens: Set[str], modes: Dict[str, str], workers: int) -> Optional[List[Attempt]]:
    """List-schedule on the earliest-free worker; None if any deadline is missed."""
    free = [(0, w) for w in range(workers)]
    ready: List[Tuple[int, str, bool]] = []   # (tier, user, is_retry) with release time 0
    pending: List[Tuple[int, int, str]] = []  # (release ms, tier, user): retries waiting out the back-off
    by_user = {j["user"]: j for j in jobs}
    for j in jobs:
        u = j["user"]
        heapq.heappush(ready, (tier(j, modes[u], u in opens, j["fail_first"]), u, False))
    attempts: List[Attempt] = []
    while ready or pending:
        at, worker = heapq.heappop(free)
        if not ready:
            at = max(at, pending[0][0])
        while pending and pending[0][0] <= at:
            _, t, u = heapq.heappop(pending)
            heapq.heappush(ready, (t, u, True))
        t, u, is_retry = heapq.heappop(ready)
        job, mode = by_user[u], modes[u]
        failed = job["fail_first"] and not is_retry
        end = at + (FAIL_MS if failed else DURATION[mode])
        attempts.append({"user": u, "worker": worker, "start_ms": at, "mode": mode,
                         "gate": None if failed else job["gate"]})
        if end > HORIZON_MS or (not failed and u in opens and (mode != "full" or end > OPEN_DEADLINE_MS)):
            return None
        if failed:
            retry_tier = tier(job, mode, u in opens, False)
            heapq.heappush(pending, (end + BACKOFF_MS, retry_tier, u))
        heapq.heappush(free, (end, worker))
    return attempts


def schedule(jobs: List[Row], events: List[Row], workers: int) -> List[Attempt]:
    """Most full deliveries that fit: try the capacity bound, then fewer until the schedule fits."""
    unique = list({j["user"]: j for j in jobs}.values())
    opens = open_users(events) & {j["user"] for j in unique}
    bound = f_max(workers, len(unique), sum(j["fail_first"] for j in unique))
    for fulls in range(bound, len(opens) - 1, -1):
        attempts = simulate(unique, opens, choose_modes(unique, opens, fulls), workers)
        if attempts is not None:
            return attempts
    raise ValueError("open users cannot all be served in full by 120000 ms")


def check_user(rows: List[Attempt], job: Row, is_open: bool) -> List[str]:
    """Violations for one user's attempts (sorted by start): count, gates, back-off, deadlines."""
    user = job["user"]
    if len(rows) != 1 + int(job["fail_first"]):
        return [f"{user}: wrong number of attempts ({len(rows)})"]
    problems: List[str] = []
    retry_at = 0
    for i, a in enumerate(rows):
        failed = job["fail_first"] and i == 0
        end = a["start_ms"] + (FAIL_MS if failed else DURATION[a["mode"]])
        if a["start_ms"] < retry_at:
            problems.append(f"{user}: retried before backoff ended")
        if a["gate"] != (None if failed else job["gate"]):
            problems.append(f"{user}: incorrect gate or sent during a failure")
        if failed:
            retry_at = end + BACKOFF_MS
            continue
        if end > HORIZON_MS:
            problems.append(f"{user}: finishes after {HORIZON_MS} ms")
        if is_open and (a["mode"] != "full" or end > OPEN_DEADLINE_MS):
            problems.append(f"{user}: open request not served in full by {OPEN_DEADLINE_MS} ms")
    return problems


def timeline(attempts: List[Attempt], fail_first: Dict[str, bool]) -> List[Tuple[Attempt, bool, int]]:
    """Attempts by start time as (attempt, failed?, end_ms); a user's first attempt fails if fail_first."""
    seen: Dict[str, int] = {}
    out = []
    for a in sorted(attempts, key=lambda a: a["start_ms"]):
        seen[a["user"]] = seen.get(a["user"], 0) + 1
        failed = fail_first[a["user"]] and seen[a["user"]] == 1
        out.append((a, failed, a["start_ms"] + (FAIL_MS if failed else DURATION[a["mode"]])))
    return out


def check_workers(attempts: List[Attempt], fail_first: Dict[str, bool], workers: int) -> List[str]:
    """Violations for worker numbers and overlapping attempts."""
    lanes: Dict[int, List[Tuple[int, int, str]]] = {}
    problems: List[str] = []
    for a, _, end in timeline(attempts, fail_first):
        if not 0 <= a["worker"] < workers:
            problems.append(f"{a['user']}: worker {a['worker']} outside 0..{workers - 1}")
        lanes.setdefault(a["worker"], []).append((a["start_ms"], end, a["user"]))
    for worker, items in lanes.items():
        for (_, prev_end, _), (start, _, user) in zip(items, items[1:]):
            if start < prev_end:
                problems.append(f"{user}: overlaps another attempt on worker {worker}")
    return problems


def validate(attempts: List[Attempt], jobs: List[Row], events: List[Row], workers: int) -> List[str]:
    """Independent rule check of an attempt log; empty list means every rule holds."""
    job_by_user = {j["user"]: j for j in jobs}
    opens = open_users(events)
    grouped: Dict[str, List[Attempt]] = {}
    for a in attempts:
        grouped.setdefault(a["user"], []).append(a)
    problems = [f"{u}: missing" for u in job_by_user if u not in grouped]
    known = {u: sorted(rows, key=lambda a: a["start_ms"]) for u, rows in grouped.items() if u in job_by_user}
    for user, rows in known.items():
        problems += check_user(rows, job_by_user[user], user in opens)
    fail_first = {u: j["fail_first"] for u, j in job_by_user.items()}
    return problems + check_workers([a for rows in known.values() for a in rows], fail_first, workers)


def successes(attempts: List[Attempt], jobs: List[Row]) -> List[Tuple[Attempt, int]]:
    """Each user's successful attempt with its end time."""
    fail_first = {j["user"]: j["fail_first"] for j in jobs}
    return [(a, end) for a, failed, end in timeline(attempts, fail_first) if not failed]


def stats_line(jobs: List[Row], events: List[Row], attempts: List[Attempt], workers: int,
               run_s: float, peak_mib: float) -> str:
    """Simulator run time and memory, the simulated p95/last finish/full share, and full vs F_max."""
    unique = list({j["user"]: j for j in jobs}.values())
    done = successes(attempts, unique)
    full = sum(a["mode"] == "full" for a, _ in done)
    bound = f_max(workers, len(unique), sum(j["fail_first"] for j in unique))
    return (f"stats track=rush workers={workers} users={len(unique)} run_s={run_s:.3f} peak_mib={peak_mib:.1f} "
            f"p95_ms={p95([end for _, end in done])} last_ms={max(end for _, end in done)} "
            f"full={full} full_share={100 * full / len(unique):.1f}% f_max={bound} "
            f"violations={len(validate(attempts, unique, events, workers))}")


def brief(job: Row, mode: str) -> str:
    """The user's message, built only from job data."""
    gate = job["gate"]
    where = f"Gate {gate}." if gate is not None else HOLD_TEXT
    if mode == "basic":
        return f"Route {job['route']}. {where}"
    if gate is None:
        return (f"Route {job['route']}. {HOLD_TEXT} Your bus leaves at {DEPARTURE}. "
                "Dispatch has not cleared this route yet.")
    return (f"Route {job['route']}. Your bus leaves from Gate {gate} at {DEPARTURE}. "
            "Dispatch has confirmed this gate for your route.")


def explain(jobs: List[Row], attempts: List[Attempt], user: str) -> List[str]:
    """One user's attempts and the brief they receive."""
    unique = list({j["user"]: j for j in jobs}.values())
    fail_first = {j["user"]: j["fail_first"] for j in unique}
    job = next(j for j in unique if j["user"] == user)
    lines = [f"user {user}: route {job['route']}, gate {job['gate']}, fail_first={job['fail_first']}"]
    for a, failed, end in timeline([a for a in attempts if a["user"] == user], fail_first):
        status = "failed" if failed else f"{a['mode']} delivered"
        lines.append(f"worker {a['worker']} start {a['start_ms']} ms end {end} ms {status}")
        if not failed:
            lines.append("brief: " + brief(job, a["mode"]))
    return lines
