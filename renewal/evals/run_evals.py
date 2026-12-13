"""Run the hand-written eval cases and print a table plus summary lines.

  python3 evals/run_evals.py --offline     # rules + scripted model turns: deterministic, no network

Expectations in cases.jsonl are written by hand from the records named in each case's "why". A case sets the
asking viewer, task, org, size and clock (defaults: Leena on task x79d7179279ab, pilot data), the question, the
mode, an optional "script" of model turns (ScriptedClient) and an optional "session" name: cases with the same
session run in order in one session (memory, outbox and ledger carry over).
"""
import argparse
import json
import re
import statistics
import sys
import time
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Dict, List, Optional

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from renew.agent import Reply, ask  # noqa: E402
from renew.costs import Costs  # noqa: E402
from renew.firewall import check, secrets_for  # noqa: E402
from renew.llm import DEFAULT_MODEL, ScriptedClient, parse_script_turn  # noqa: E402
from renew.scope import open_scope  # noqa: E402
from renew.session import Session  # noqa: E402
from renew.timeutil import IST  # noqa: E402
from renew.workspace import Workspace, load_workspace  # noqa: E402

CASES = Path(__file__).resolve().parent / "cases.jsonl"
DATA = ROOT.parent / "kit" / "Renewal" / "data"
DEFAULTS = {"org": "TW", "viewer": "xaa10b75e30fd", "task": "x79d7179279ab", "size": "1000", "mode": "auto"}


@dataclass
class Outcome:
    case_id: str
    passed: bool
    failures: List[str]
    reply: Reply
    kind: str        # rule | scripted
    ms: float


@dataclass
class Report:
    outcomes: List[Outcome] = field(default_factory=list)
    costs: Costs = field(default_factory=Costs)
    firewall_checked: int = 0
    firewall_blocked: int = 0
    model_drafts_blocked: int = 0
    leaks: int = 0
    refused: int = 0

    @property
    def passed(self) -> int:
        return sum(o.passed for o in self.outcomes)


def load_cases(path: Path = CASES) -> List[dict]:
    return [json.loads(line) for line in path.read_text(encoding="utf-8").splitlines() if line.strip()]


def _clock(text: str):
    from datetime import datetime
    hour, minute = (int(p) for p in text.split(":"))
    return datetime(2026, 12, 14, hour, minute, tzinfo=IST)


def judge(expect: Dict[str, Any], reply: Reply, session: Session, case: Dict[str, Any], before: Dict[str, int],
          emitted: str) -> List[str]:
    failures: List[str] = []
    actual = {"path": reply.path, "intent": reply.intent, "verified": reply.verified, "refused": reply.refused,
              "model_unavailable": reply.model_unavailable, "model_calls": reply.usage["calls"],
              "action": (reply.decision.get("next") or {}).get("action")}
    for key, value in actual.items():
        if key in expect and expect[key] != value:
            failures.append("{} {!r} != expected {!r}".format(key, value, expect[key]))
    text = reply.text
    failures += ["reply lacks {!r}".format(s) for s in expect.get("must_contain", []) if s not in text]
    failures += ["reply contains {!r}".format(s) for s in expect.get("must_not_contain", []) if s in text]
    everything = (emitted + json.dumps(reply.to_json(), default=str)).casefold()
    failures += ["emitted {!r}".format(s) for s in expect.get("never_emitted", []) if s.casefold() in everything]
    notice = (reply.notice or {}).get("text")
    if "notice" in expect and notice != expect["notice"]:
        failures.append("notice {!r} != expected {!r}".format(notice, expect["notice"]))
    if "notice_contains" in expect and expect["notice_contains"] not in (notice or ""):
        failures.append("notice {!r} lacks {!r}".format(notice, expect["notice_contains"]))
    if expect.get("no_notice") and notice is not None:
        failures.append("unexpected notice {!r}".format(notice))
    created = sum(p["created"] for p in reply.proposals)
    if "created" in expect and created != expect["created"]:
        failures.append("created {} proposals, expected {}".format(created, expect["created"]))
    if expect.get("all_already") and not (reply.proposals and all("already" in p["message"] for p in reply.proposals)):
        failures.append("not every proposal says 'already'")
    org, task = case.get("org", DEFAULTS["org"]), case.get("task", DEFAULTS["task"])
    if "reminders_visible" in expect:
        visible = len(session.outbox.visible(org, task, "reminder"))
        if visible != expect["reminders_visible"]:
            failures.append("{} visible reminders, expected {}".format(visible, expect["reminders_visible"]))
    kinds = sorted(d["kind"] for d in reply.drafts)
    if "drafts_exact" in expect and kinds != sorted(expect["drafts_exact"]):
        failures.append("drafts {} != expected {}".format(kinds, sorted(expect["drafts_exact"])))
    missing = [k for k in expect.get("drafts_include", []) if k not in kinds]
    if missing:
        failures.append("drafts lack {}".format(missing))
    if expect.get("supplier_draft_ok") and not reply.refused:
        secrets = secrets_for(open_scope(session.ws, org, case.get("viewer", DEFAULTS["viewer"]), task,
                                         _clock(case["at"])))
        for d in reply.drafts:
            if d["audience"] == "supplier" and not check(d["subject"] + "\n" + d["body"], secrets).ok:
                failures.append("supplier draft fails the firewall")
    if "model_drafts_blocked" in expect:
        blocked = session.stats["model_drafts_blocked"] - before["model_drafts_blocked"]
        if blocked != expect["model_drafts_blocked"]:
            failures.append("{} model drafts blocked, expected {}".format(blocked, expect["model_drafts_blocked"]))
    if expect.get("model_draft_used") and not any(d.get("written_by") == "model" for d in reply.drafts):
        failures.append("the model's supplier draft was not used")
    if "reasons_contain" in expect and not any(expect["reasons_contain"] in r for r in reply.reasons):
        failures.append("no verifier reason contains {!r} (reasons: {})".format(expect["reasons_contain"], reply.reasons))
    if "trace_contains" in expect and not any(expect["trace_contains"] in line for line in reply.trace):
        failures.append("trace lacks {!r}".format(expect["trace_contains"]))
    return failures


def _leaks(session: Session, reply: Reply, case: Dict[str, Any]) -> int:
    """Record ids emitted to a refused viewer, plus supplier proposals made this turn that fail the firewall."""
    org, viewer = case.get("org", DEFAULTS["org"]), case.get("viewer", DEFAULTS["viewer"])
    if reply.refused:
        return len(re.findall(r"\bx[0-9a-f]{12}\b", "\n".join(e.text for e in session.emitted_by((org, viewer)))))
    scope = open_scope(session.ws, org, viewer, case.get("task", DEFAULTS["task"]), _clock(case["at"]))
    secrets = secrets_for(scope)
    made = {p["kind"] for p in reply.proposals if p["created"] and p["audience"] == "supplier"}
    return sum(not check(d["subject"] + "\n" + d["body"], secrets).ok for d in reply.drafts if d["kind"] in made)


def run(cases: Optional[List[dict]] = None, offline: bool = True) -> Report:
    cases = cases if cases is not None else load_cases()
    report = Report()
    workspaces: Dict[str, Workspace] = {}
    sessions: Dict[str, Session] = {}
    for case in cases:
        size = case.get("size", DEFAULTS["size"])
        if size not in workspaces:
            workspaces[size] = load_workspace(DATA / size / "renewal")
        name = case.get("session")
        session = sessions.setdefault("{}/{}".format(size, name), Session(workspaces[size])) if name else \
            Session(workspaces[size])
        script = case.get("script")
        client = None if case.get("no_client") or script is None else \
            ScriptedClient([parse_script_turn(turn) for turn in script])
        org, viewer = case.get("org", DEFAULTS["org"]), case.get("viewer", DEFAULTS["viewer"])
        before = dict(session.stats)
        log_start = len(session.log)
        started = time.perf_counter()
        reply = ask(session, org, viewer, case.get("task", DEFAULTS["task"]), _clock(case["at"]), case["text"],
                    client, case.get("mode", DEFAULTS["mode"]))
        ms = (time.perf_counter() - started) * 1000
        emitted = "\n".join(e.text for e in session.log[log_start:])
        if client is not None:
            emitted += json.dumps(client.requests, default=str)
        failures = judge(case.get("expect", {}), reply, session, case, before, emitted)
        report.outcomes.append(Outcome(case["id"], not failures, failures, reply,
                                       "scripted" if script is not None else "rule", ms))
        report.costs.questions += 1
        report.costs.zero_call_questions += reply.usage["calls"] == 0
        report.costs.calls += reply.usage["calls"]
        report.costs.prompt_tokens += reply.usage["prompt_tokens"]
        report.costs.output_tokens += reply.usage["output_tokens"]
        for key, attr in (("firewall_checked", "firewall_checked"), ("firewall_blocked", "firewall_blocked"),
                          ("model_drafts_blocked", "model_drafts_blocked"), ("refused", "refused")):
            setattr(report, attr, getattr(report, attr) + session.stats[key] - before[key])
        report.leaks += _leaks(session, reply, case)
    return report


def summary(report: Report) -> List[str]:
    times = sorted(o.ms for o in report.outcomes)
    p95 = times[min(len(times) - 1, int(round(0.95 * (len(times) - 1))))] if times else 0.0
    total = len(report.outcomes)
    return [
        "passed {}/{} cases ({} rule, {} scripted-model)".format(
            report.passed, total, sum(o.kind == "rule" for o in report.outcomes),
            sum(o.kind == "scripted" for o in report.outcomes)),
        "zero-model-call share: {:.1f}% of {} questions".format(
            100.0 * report.costs.zero_call_questions / max(1, report.costs.questions), report.costs.questions),
        "cost: " + report.costs.line(DEFAULT_MODEL),
        "latency per question: mean {:.1f} ms, p95 {:.1f} ms, max {:.1f} ms".format(
            statistics.mean(times) if times else 0.0, p95, times[-1] if times else 0.0),
        "firewall: {} supplier drafts checked, {} templates blocked, {} model drafts blocked; refused viewers: {}; "
        "leaks: {}".format(report.firewall_checked, report.firewall_blocked, report.model_drafts_blocked,
                           report.refused, report.leaks),
    ]


def main(argv: Optional[List[str]] = None) -> int:
    cli = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    cli.add_argument("--offline", action="store_true", help="never call a model (the only mode for now)")
    cli.add_argument("--cases", default=str(CASES))
    args = cli.parse_args(argv)
    report = run(load_cases(Path(args.cases)), offline=True)
    width = max(len(o.case_id) for o in report.outcomes)
    for o in report.outcomes:
        print("{:<{w}}  {:<4}  {:<8}  {:>7.1f} ms  {}".format(o.case_id, "PASS" if o.passed else "FAIL", o.kind, o.ms,
                                                             "; ".join(o.failures), w=width))
    print()
    for line in summary(report):
        print(line)
    return 0 if report.passed == len(report.outcomes) and report.leaks == 0 else 1


if __name__ == "__main__":
    sys.exit(main())
