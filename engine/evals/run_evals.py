"""Run the hand-written eval cases and print a table.

  python3 evals/run_evals.py --offline   # rule path + scripted model turns: deterministic, no network
  python3 evals/run_evals.py             # model-path cases marked "live" use Gemini when GEMINI_API_KEY is set

Expected values in cases.jsonl are written by hand from the records named in each case's "why". A case may
also set "mode" (auto|ai|rules) and, in "expect": "corrections" (the notices the reply must carry, each a
subset of the notice's fields), "episodes" ({"staff", "statuses"}) and "ledger_ok" (the memory ledger verifies).
"""
import argparse
import json
import math
import sys
import time
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Dict, List, Optional, Tuple

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from mira import engine  # noqa: E402
from mira.paths import shuttle_data  # noqa: E402
from mira.agent import Reply, ask  # noqa: E402
from mira.costs import Costs  # noqa: E402
from mira.llm import (DEFAULT_MODEL, CachedClient, GeminiClient, ModelClient,  # noqa: E402
                      ScriptedClient, parse_script_turn)
from mira.memory import Memory  # noqa: E402
from mira.session import Session  # noqa: E402
from mira.store import Store, load_store  # noqa: E402
from mira.timeutil import at_ist, parse_time  # noqa: E402
from mira.verify import gate_state_of  # noqa: E402
from solve import questions_of  # noqa: E402

DAY = "2026-12-14"
CASES = Path(__file__).resolve().parent / "cases.jsonl"
CACHE = ROOT / ".cache" / "llm.jsonl"


@dataclass
class Outcome:
    """One judged case."""
    case_id: str
    passed: bool
    failures: List[str]
    reply: Reply
    mode: str   # "rule", "scripted" or "live"
    seconds: float
    expected_abstain: bool
    leaks: int


@dataclass
class Report:
    """Everything one run produced."""
    outcomes: List[Outcome] = field(default_factory=list)
    costs: Dict[str, Costs] = field(default_factory=dict)
    memory: Dict[str, Any] = field(default_factory=dict)


def load_cases(path: Path = CASES) -> List[dict]:
    """The eval cases, one JSON object per line."""
    return [json.loads(line) for line in path.read_text(encoding="utf-8").splitlines() if line.strip()]


def judge(expect: dict, reply: Reply, emitted: str) -> List[str]:
    """Compare a reply with the hand-written expectation; returns one message per mismatch."""
    failures = []
    actual = {"gate": reply.decision["gate"], "abstained": reply.abstained, "path": reply.path,
              "verified": reply.verified}
    for key, label in (("gate", "gate"), ("abstain", "abstained"), ("path", "path"), ("verified", "verified")):
        if key in expect and actual[label] != expect[key]:
            failures.append("{} {} != expected {}".format(label, actual[label], expect[key]))
    text = reply.text.casefold()
    failures += ["reply lacks {!r}".format(s) for s in expect.get("must_contain", []) if s.casefold() not in text]
    failures += ["reply contains {!r}".format(s) for s in expect.get("must_not_contain", []) if s.casefold() in text]
    everything = "\n".join([reply.text] + reply.trace + [emitted, json.dumps(reply.to_json())]).casefold()
    failures += ["emitted {!r}".format(s) for s in expect.get("never_emitted", []) if s.casefold() in everything]
    return failures


def judge_memory(expect: dict, reply: Reply, session: Session) -> List[str]:
    """Check the memory-v2 expectations: the notices on the reply, the rider's episode statuses, the ledger."""
    failures = []
    if "corrections" in expect:
        wanted = expect["corrections"]
        got = [{key: notice[key] for key in want} for notice, want in zip(reply.corrections, wanted)]
        if len(reply.corrections) != len(wanted) or got != wanted:
            failures.append("corrections {} != expected {}".format(
                [(c["kind"], c["fact_id"]) for c in reply.corrections], wanted))
    if "episodes" in expect:
        statuses = [e.status for e in session.memory.episodes("TW", expect["episodes"]["staff"])]
        if statuses != expect["episodes"]["statuses"]:
            failures.append("episode statuses {} != expected {}".format(statuses, expect["episodes"]["statuses"]))
    if "ledger_ok" in expect and session.memory.ledger.verify()["ok"] != expect["ledger_ok"]:
        failures.append("ledger verifies: {}".format(not expect["ledger_ok"]))
    return failures


class World:
    """A data size loaded once. Every case gets its own session (own audit and log) and its own fork of the
    memory, so what one case asks, forgets or is corrected about cannot reach another."""

    def __init__(self, size: str) -> None:
        self.store: Store = load_store(shuttle_data(size))
        self.memory = Memory.from_store(self.store)

    def session(self) -> Session:
        return Session(self.store, self.memory.fork())


def _client(case: dict, live: bool) -> Tuple[Optional[ModelClient], str]:
    if case["expect"]["path"] != "model":
        return None, "rule"
    if live and case.get("live"):
        key_client = GeminiClient.from_env()
        if key_client is not None:
            return CachedClient(key_client, CACHE, key_client.model), "live"
    return ScriptedClient([parse_script_turn(raw) for raw in case["script"]]), "scripted"


def run_case(case: dict, world: World, live: bool, costs: Dict[str, Costs]) -> Outcome:
    """Run the prior turns, then the case's question, in one session and judge the reply."""
    session = world.session()
    for turn in case.get("prior", []):
        ask(world.store, "TW", case["login"], at_ist(DAY, turn["at"]), turn["text"], None, session)
    client, mode = _client(case, live)
    start_log, before = len(session.log), _snapshot(session.costs)
    started = time.perf_counter()
    reply = ask(world.store, "TW", case["login"], at_ist(DAY, case["at"]), case["text"], client, session,
                case.get("mode", "auto"))
    seconds = time.perf_counter() - started
    _accumulate(costs.setdefault(mode, Costs()), session.costs, before)
    emitted = "\n".join(e.text for e in session.log[start_log:])
    failures = judge(case["expect"], reply, emitted) + judge_memory(case["expect"], reply, session)
    leaked = [i for i, _ in session.audit_leaks() if i >= start_log]
    failures += ["leak audit flagged emission {}".format(i) for i in leaked]
    if session.audit.leaks(json.dumps(reply.to_json(), ensure_ascii=False)):
        leaked.append(-1)
        failures.append("leak audit flagged the whole reply JSON")
    return Outcome(case["id"], not failures, failures, reply, mode, seconds, case["expect"]["abstain"], len(leaked))


def _snapshot(costs: Costs) -> Tuple[int, int, int, int]:
    return costs.calls, costs.cache_hits, costs.prompt_tokens, costs.output_tokens


def _accumulate(total: Costs, session_costs: Costs, before: Tuple[int, int, int, int]) -> None:
    calls, hits, prompt, output = (now - was for now, was in zip(_snapshot(session_costs), before))
    total.calls += calls
    total.cache_hits += hits
    total.prompt_tokens += prompt
    total.output_tokens += output
    total.questions += 1
    total.zero_call_questions += calls == 0


def memory_agreement(store: Store, questions: list) -> Dict[str, Any]:
    """Memory against the engine on every question: same passage, gate state, gate and note."""
    memory = Memory.from_store(store)
    agree = total = 0
    for question in questions:
        expected = engine.answer(store, question)
        if expected.identity is None:
            continue
        total += 1
        view = memory.view(question.org, expected.identity.staff, question.at)
        got_passage, got_note = view.ticket(question.at), view.note(question.at)
        same = (_id(got_passage and got_passage.mail) == _id(expected.passage and expected.passage.mail)
                and _id(got_note) == _id(expected.note))
        if same and expected.passage is not None and expected.passage.ticket.trip is not None:
            state = view.gate(question.at)
            same = (state.state, state.gate) == (gate_state_of(expected),
                                                 None if expected.decision is None else expected.decision.gate)
        agree += same
    stats = memory.stats()
    return {"agree": agree, "total": total, "p50_us": stats["recall_p50_us"], "p95_us": stats["recall_p95_us"],
            "lookups": stats["lookups"]}


def _id(record: Any) -> Optional[str]:
    return None if record is None else record.id


def planted_leak_is_caught() -> bool:
    """Forget Mira's note, plant its text in an emission, and check the audit flags exactly that emission."""
    store = load_store(shuttle_data("1000"))
    session = Session(store)
    session.forget_note("TW", "U00803", parse_time(DAY + "T08:53+05:30"))
    session.emit("reply", "Gate 7. Also: wait by the blue kiosk!")
    return session.audit_leaks() == [(0, "reply")]


def run_all(cases: List[dict], live: bool) -> Report:
    """Run every case and gather costs, leak counts and the memory-vs-engine check on the pilot."""
    report = Report()
    worlds: Dict[str, World] = {}
    for case in cases:
        size = case.get("data", "1000")
        if size not in worlds:
            worlds[size] = World(size)
        world = worlds[size]
        report.outcomes.append(run_case(case, world, live, report.costs))
    pilot = worlds.get("1000") or World("1000")
    report.memory = memory_agreement(pilot.store, questions_of(shuttle_data("1000")))
    return report


def _percentile(values: List[float], fraction: float) -> float:
    ordered = sorted(values)
    return ordered[max(0, math.ceil(fraction * len(ordered)) - 1)] if ordered else 0.0


def format_table(report: Report) -> str:
    """The pass/fail table and the summary lines."""
    layout = "{:<38} {:<6} {:<5} {:<8} {:<9} {:<9} {}"
    rows = [layout.format("case", "path", "gate", "abstain", "verified", "model", "result")]
    for o in report.outcomes:
        gate = "-" if o.reply.decision["gate"] is None else str(o.reply.decision["gate"])
        rows.append(layout.format(
            o.case_id, o.reply.path, gate, "yes" if o.reply.abstained else "no",
            "yes" if o.reply.verified else "NO", o.mode, "PASS" if o.passed else "FAIL"))
        rows += ["    - " + failure for failure in o.failures]
    return "\n".join(rows + summary(report))


def summary(report: Report) -> List[str]:
    """Accuracy, abstain-correctness, latency, cost, memory and leak-audit lines."""
    total = len(report.outcomes)
    passed = sum(o.passed for o in report.outcomes)
    abstain_ok = sum(o.reply.abstained == o.expected_abstain for o in report.outcomes)
    times = [o.seconds * 1000 for o in report.outcomes]
    lines = ["", "accuracy: {}/{} cases pass".format(passed, total),
             "abstain-correctness: {}/{} replies abstained exactly when they should".format(abstain_ok, total),
             "ask latency: p50 {:.2f} ms, p95 {:.2f} ms".format(_percentile(times, 0.5), _percentile(times, 0.95))]
    free = sum(o.reply.usage["calls"] == 0 for o in report.outcomes)
    share = 100.0 * free / total if total else 0.0
    lines.append("zero model calls: {}/{} questions ({:.1f}%)".format(free, total, share))
    for mode in ("scripted", "live"):
        if mode in report.costs:
            note = " (token counts simulated by the script)" if mode == "scripted" else ""
            lines.append("{} model: {}{}".format(mode, report.costs[mode].line(DEFAULT_MODEL), note))
    memory, leaks = report.memory, sum(o.leaks for o in report.outcomes)
    lines += ["memory: recall latency p50 {} us, p95 {} us over {} lookups on {} pilot questions".format(
                  memory["p50_us"], memory["p95_us"], memory["lookups"], memory["total"]),
              "memory vs engine: {}/{} pilot questions agree on passage, gate state, gate and note".format(
                  memory["agree"], memory["total"]),
              "leak audit: {} leaks in the cases' emissions; planted leak caught: {}".format(
                  leaks, "yes" if planted_leak_is_caught() else "NO")]
    return lines


def main(argv: Optional[List[str]] = None) -> int:
    """Run the cases and print the table; exit 1 when any case fails."""
    cli = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    cli.add_argument("--offline", action="store_true", help="never call a model (scripted turns only)")
    args = cli.parse_args(argv)
    live = not args.offline and GeminiClient.from_env() is not None
    if not args.offline and not live:
        print("GEMINI_API_KEY is not set: running offline (scripted model turns).\n")
    report = run_all(load_cases(), live)
    print(format_table(report))
    return 0 if all(o.passed for o in report.outcomes) else 1


if __name__ == "__main__":
    sys.exit(main())
