"""Ask Chief about a renewal as one viewer at one time, or replay a scripted session (simulation only).

  python3 chief.py ../kit/Renewal/data/1000/renewal "Did we reserve the buses?" \\
      --viewer xaa10b75e30fd --task x79d7179279ab --at 2026-12-14T16:12+05:30 [--trace] [--offline] [--mode rules]
  python3 chief.py --script demo/leena.txt [--trace] [--offline] [--mode auto|ai|rules]

With GEMINI_API_KEY set (and no --offline), questions the rules do not cover go to the model (cached in
.cache/llm.jsonl); every reply is verified against the engine first. Nothing is ever sent: drafts are proposals.
"""
import argparse
import sys
from datetime import datetime
from pathlib import Path
from typing import List, NamedTuple, Optional

from renew.agent import Reply, ask
from renew.llm import DEFAULT_MODEL, CachedClient, GeminiClient, ModelClient
from renew.session import Session
from renew.timeutil import IST, parse_time
from renew.workspace import load_workspace

DAY = (2026, 12, 14)
CACHE_PATH = Path(__file__).resolve().parent / ".cache" / "llm.jsonl"


class Step(NamedTuple):
    kind: str
    value: str
    clock: Optional[str] = None
    viewer: Optional[str] = None


def parse_script(text: str) -> List[Step]:
    """'@directive value' (data, org, task, viewer, echo, trace, mode) or 'HH:MM | text' / 'HH:MM | viewer | text'."""
    steps = []
    for number, line in enumerate(text.splitlines(), 1):
        line = line.strip()
        if not line or line.startswith("#"):
            continue
        if line.startswith("@"):
            kind, _, value = line[1:].partition(" ")
            steps.append(Step(kind, value.strip()))
            continue
        parts = [part.strip() for part in line.split("|")]
        if len(parts) not in (2, 3) or len(parts[0]) != 5 or parts[0][2] != ":":
            raise ValueError("line {}: expected 'HH:MM | text' or '@directive'".format(number))
        steps.append(Step("ask", parts[-1], parts[0], parts[1] if len(parts) == 3 else None))
    return steps


def at_clock(clock: str) -> datetime:
    hour, minute = (int(p) for p in clock.split(":"))
    return datetime(*DAY, hour, minute, tzinfo=IST)


def make_client(offline: bool) -> Optional[ModelClient]:
    live = None if offline else GeminiClient.from_env()
    return None if live is None else CachedClient(live, CACHE_PATH, live.model)


def render(reply: Reply, trace: bool) -> str:
    lines = ["Chief: " + reply.text.replace("\n", "\n       ")]
    for p in reply.proposals:
        lines.append("  [simulation] {} {} -> {}: {}".format(p["kind"], p["op"], p["to"], p["message"]))
        if p["created"] and p["kind"] not in ("reminder", "cancel_reminder"):
            body = next(d["body"] for d in reply.drafts if d["kind"] == p["kind"])
            lines += ["      | " + row for row in body.splitlines()]
    if trace:
        lines += ["  " + line for line in reply.trace]
    status = "refused (no access)" if reply.refused else "verified" if reply.verified else \
        "NOT verified -> deterministic template ({})".format("; ".join(reply.reasons))
    lines.append("  path: {} | intent: {} | {} | model calls: {}{}".format(
        reply.path, reply.intent, status, reply.usage["calls"], " | model unavailable" if reply.model_unavailable
        else ""))
    return "\n".join(lines)


def close(session: Session, client: Optional[ModelClient]) -> None:
    check = session.ledger.verify()
    stats = session.stats
    model = getattr(getattr(client, "_inner", client), "model", DEFAULT_MODEL)
    print("ledger: {} entries, chain {} (head {}...)".format(check["length"], "ok" if check["ok"] else "BROKEN",
                                                              check["head"][:12]))
    print("outbox: {} proposals made, all simulated".format(len(session.outbox.history)))
    print("privacy: {} refused, {} supplier drafts checked, {} blocked by the firewall, {} replies failed "
          "verification".format(stats["refused"], stats["firewall_checked"], stats["firewall_blocked"],
                                stats["verify_failed"]))
    print("cost: " + session.costs.line(model))


def replay(args: argparse.Namespace) -> None:
    script = Path(args.script)
    session: Optional[Session] = None
    client: Optional[ModelClient] = None
    org, task, viewer, trace, mode = "TW", "", "", args.trace, args.mode
    for step in parse_script(script.read_text(encoding="utf-8")):
        if step.kind == "data":
            if session is not None:
                close(session, client)
            folder = Path(step.value) if Path(step.value).is_absolute() else script.resolve().parent / step.value
            session = Session(load_workspace(folder))
            client = make_client(args.offline)
            print("== data: " + step.value)
        elif step.kind in ("org", "task", "viewer", "mode"):
            org, task, viewer, mode = (step.value if step.kind == k else v for k, v in
                                       (("org", org), ("task", task), ("viewer", viewer), ("mode", mode)))
        elif step.kind == "echo":
            print(step.value)
        elif step.kind == "trace":
            trace = step.value == "on"
        else:
            who = step.viewer or viewer
            person = session.ws.person(org, who)
            print("\n[{}] {}> {}".format(step.clock, "{} ({})".format(person.name, person.role) if person else who,
                                         step.value))
            reply = ask(session, org, who, task, at_clock(step.clock), step.value, client, mode)
            print(render(reply, trace))
    close(session, client)


def ask_once(args: argparse.Namespace) -> None:
    session = Session(load_workspace(Path(args.folder)))
    client = make_client(args.offline)
    reply = ask(session, args.org, args.viewer, args.task, parse_time(args.at), args.text, client, args.mode)
    print(render(reply, args.trace))
    if args.trace:
        close(session, client)


def build_parser() -> argparse.ArgumentParser:
    cli = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    cli.add_argument("folder", nargs="?", help="data folder")
    cli.add_argument("text", nargs="?", help="the question")
    cli.add_argument("--viewer", help="trusted staff id of the person asking")
    cli.add_argument("--task", help="task id")
    cli.add_argument("--org", default="TW")
    cli.add_argument("--at", help="question time, ISO with offset")
    cli.add_argument("--script", help="replay a scripted session (see demo/leena.txt)")
    cli.add_argument("--mode", default="auto", choices=("auto", "ai", "rules"))
    cli.add_argument("--trace", action="store_true", help="show tool calls and the verifier verdict")
    cli.add_argument("--offline", action="store_true", help="never call a model")
    return cli


def main(argv: Optional[List[str]] = None) -> int:
    cli = build_parser()
    args = cli.parse_intermixed_args(argv)
    if args.script:
        replay(args)
    elif args.folder and args.text and args.viewer and args.task and args.at:
        ask_once(args)
    else:
        cli.error("give FOLDER TEXT --viewer ID --task ID --at TIME, or --script FILE")
    return 0


if __name__ == "__main__":
    sys.exit(main())
