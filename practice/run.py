"""One command to run a practice track against a data directory.

    python3 run.py <people|memory|context|rush> <data_dir> [-o out.jsonl]
        [--baseline] [--stats] [--workers 24|20] [--explain <id>]
"""
import argparse
import sys
import time
from pathlib import Path
from typing import Any, Callable, Dict, List

from tracks import context, memory, people, rush
from tracks.common import Row, p95, peak_memory_mib, read_jsonl, time_lookups, write_jsonl

LOOKUP_TRACKS = {"people": people, "memory": memory, "context": context}


def run_lookup(track: Any, data_dir: Path, baseline: bool) -> Dict[str, Any]:
    """Load, answer every query once in order, and time each phase."""
    start = time.perf_counter()
    if baseline:
        tables = track.load_tables(data_dir)
        state: Any = tables
        answer: Callable[[Row], Row] = lambda q: track.baseline_answer(tables, q)
    else:
        state = track.prepare(data_dir)
        answer = lambda q: track.answer(state, q)
    load_s = time.perf_counter() - start
    queries = track.read_queries(data_dir)
    rows = [answer(q) for q in queries]
    total_s = time.perf_counter() - start
    return {"rows": rows, "queries": queries, "state": state, "answer": answer,
            "load_s": load_s, "total_s": total_s}


def lookup_stats(track_name: str, run: Dict[str, Any], baseline: bool) -> str:
    """One line: load, total, peak memory, warm p95 (5 passes, every request timed)."""
    warm = p95(time_lookups(run["answer"], run["queries"])) / 1000
    line = (f"stats track={track_name} mode={'baseline' if baseline else 'index'} "
            f"queries={len(run['queries'])} load_s={run['load_s']:.3f} total_s={run['total_s']:.3f} "
            f"peak_mib={peak_memory_mib():.1f} warm_p95_us={warm:.1f}")
    if track_name == "people":
        line += f" inspected_per_lookup={people.mean_inspected(run['state'], run['queries']):.1f}"
    return line


def explain_lookup(track: Any, run: Dict[str, Any], query_id: str) -> List[str]:
    """Replay the stream up to the query (warming caches in order), then explain it."""
    index = run["state"]
    for q in run["queries"]:
        if q["q"] == query_id:
            return track.explain(index, q)
        track.answer(index, q)
    raise SystemExit(f"unknown query id {query_id}")


def main_lookup(args: argparse.Namespace) -> None:
    """Handle tracks 01-03."""
    track = LOOKUP_TRACKS[args.track]
    run = run_lookup(track, args.data_dir, args.baseline)
    if args.output:
        write_jsonl(args.output, run["rows"])
    if args.stats:
        print(lookup_stats(args.track, run, args.baseline))
    if args.explain:
        if args.baseline:
            raise SystemExit("--explain needs the index path")
        print("\n".join(explain_lookup(track, run, args.explain)))


def main_rush(args: argparse.Namespace) -> None:
    """Handle track 04."""
    jobs = read_jsonl(args.data_dir / "jobs.jsonl")
    events = read_jsonl(args.data_dir / "events.jsonl")
    start = time.perf_counter()
    attempts = rush.schedule(jobs, events, args.workers)
    run_s = time.perf_counter() - start
    if args.output:
        write_jsonl(args.output, attempts)
    if args.stats:
        print(rush.stats_line(jobs, events, attempts, args.workers, run_s, peak_memory_mib()))
    if args.explain:
        print("\n".join(rush.explain(jobs, attempts, args.explain)))


def parse_args(argv: List[str]) -> argparse.Namespace:
    """Command-line arguments."""
    p = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    p.add_argument("track", choices=[*LOOKUP_TRACKS, "rush"])
    p.add_argument("data_dir", type=Path)
    p.add_argument("-o", "--output", type=Path)
    p.add_argument("--baseline", action="store_true", help="scan everything instead of using the index")
    p.add_argument("--stats", action="store_true")
    p.add_argument("--workers", type=int, choices=(24, 20), default=24)
    p.add_argument("--explain", metavar="ID", help="query id (01-03) or user id (04)")
    return p.parse_args(argv)


def main(argv: List[str]) -> None:
    """Dispatch to the chosen track."""
    args = parse_args(argv)
    (main_rush if args.track == "rush" else main_lookup)(args)


if __name__ == "__main__":
    main(sys.argv[1:])
