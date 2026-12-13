"""Answer every question in a data folder.

  python3 solve.py <folder> [-o out.jsonl] [--baseline] [--stats]
  python3 solve.py <folder> --explain <question-id>
  python3 solve.py <folder> --update <extra.jsonl> --table <name> --replay <question-id>
"""
import argparse
import json
import resource
import sys
import time
import tracemalloc
from pathlib import Path
from typing import Iterator, List, Optional, TextIO

from mira import baseline, engine
from mira.explain import render
from mira.store import TABLES, Store, load_store, read_jsonl

GROUPS = ("identity", "passage", "decision", "note")


def questions_of(folder: Path) -> List[engine.Question]:
    return [engine.parse_question(raw) for raw in read_jsonl(folder / "questions.jsonl")]


def find_question(folder: Path, question_id: str) -> engine.Question:
    for question in questions_of(folder):
        if question.id == question_id:
            return question
    raise SystemExit("no such question: " + question_id)


def answer_rows(source, questions: List[engine.Question]) -> Iterator[str]:
    """One JSON line per question: q plus the four result groups."""
    for q in questions:
        yield json.dumps(dict(q=q.id, **engine.answer(source, q).to_row()), allow_nan=False)


def peak_rss_mib() -> float:
    """Peak resident set size of this process (macOS reports bytes, Linux kibibytes)."""
    peak = resource.getrusage(resource.RUSAGE_SELF).ru_maxrss
    return peak / (1024 * 1024 if sys.platform == "darwin" else 1024)


def explain_question(store: Store, question_id: str, folder: Path) -> str:
    evidence = engine.answer(store, find_question(folder, question_id))
    return render(evidence.to_row(), evidence)


def replay_update(store: Store, folder: Path, extra: Path, table: str, question_id: str) -> str:
    """Apply extra records, then re-answer one question and say which groups changed."""
    question = find_question(folder, question_id)
    before = engine.answer(store, question).to_row()
    updates_before = store.updates
    started = time.perf_counter()
    records = list(read_jsonl(extra))
    applied = sum(store.add(table, raw) for raw in records)
    after = engine.answer(store, question).to_row()
    elapsed = time.perf_counter() - started
    changed = [group for group in GROUPS if before[group] != after[group]]
    return "\n".join([
        "{} records read: {} applied, {} duplicate ignored, {} replaced".format(
            len(records), applied, len(records) - applied, store.updates - updates_before),
        "Before: " + json.dumps(before),
        "After:  " + json.dumps(after),
        "Changed groups: " + (", ".join(changed) if changed else "none"),
        "Re-answered {} in {:.6f} s (apply + answer; no rebuild)".format(question_id, elapsed),
    ])


def build_parser() -> argparse.ArgumentParser:
    cli = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    cli.add_argument("folder", type=Path, help="data folder holding questions.jsonl and the tables")
    cli.add_argument("-o", "--output", type=Path, help="write answers here instead of stdout")
    cli.add_argument("--baseline", action="store_true", help="use the naive full-scan engine")
    cli.add_argument("--stats", action="store_true", help="print load/answer/total seconds and peak MiB to stderr")
    cli.add_argument("--tracemalloc", action="store_true",
                     help="with --stats, also report the Python heap peak (slows the run)")
    cli.add_argument("--explain", metavar="QID", help="explain one answer in plain English")
    cli.add_argument("--update", type=Path, metavar="EXTRA", help="apply extra records (jsonl) to --table")
    cli.add_argument("--table", choices=TABLES, help="table the --update records belong to")
    cli.add_argument("--replay", metavar="QID", help="question to re-answer after --update")
    return cli


def write_answers(store: Store, args: argparse.Namespace, sink: TextIO) -> None:
    source = baseline.ScanSource(store) if args.baseline else store
    for line in answer_rows(source, questions_of(args.folder)):
        sink.write(line + "\n")


def run_answers(args: argparse.Namespace) -> None:
    """Load, answer every question, and (with --stats) report time and memory on stderr."""
    if args.tracemalloc:
        tracemalloc.start()
    started = time.perf_counter()
    store = load_store(args.folder)
    loaded = time.perf_counter()
    if args.output:
        with args.output.open("w", encoding="utf-8") as sink:
            write_answers(store, args, sink)
    else:
        write_answers(store, args, sys.stdout)
    finished = time.perf_counter()
    if args.stats:
        print(stats_report(args, loaded - started, finished - loaded), file=sys.stderr)


def stats_report(args: argparse.Namespace, load_s: float, answer_s: float) -> str:
    report = "load {:.3f} s | answer {:.3f} s | total {:.3f} s | peak RSS {:.1f} MiB".format(
        load_s, answer_s, load_s + answer_s, peak_rss_mib())
    if args.tracemalloc:
        report += " | Python heap peak {:.1f} MiB".format(tracemalloc.get_traced_memory()[1] / (1024 * 1024))
    return report


def main(argv: Optional[List[str]] = None) -> int:
    args = build_parser().parse_args(argv)
    if args.update and not (args.table and args.replay):
        build_parser().error("--update needs --table and --replay")
    if args.explain:
        print(explain_question(load_store(args.folder), args.explain, args.folder))
    elif args.update:
        print(replay_update(load_store(args.folder), args.folder, args.update, args.table, args.replay))
    else:
        run_answers(args)
    return 0


if __name__ == "__main__":
    sys.exit(main())
