"""Ask Chief, the shift-bus agent, as one rider at one time, or replay a scripted session.

  python3 engine/chief.py kit/Mira/data/1000/shuttle --login mira.sen@tamarind.example --at 2026-12-14T09:00+05:30 \\
      "Someone shouted the bus moved to Gate 7. Should I walk?" [--trace] [--offline]
  python3 engine/chief.py --script engine/demo/story.txt [--trace] [--offline]

With GEMINI_API_KEY set, free-form questions go to the model (replies are cached in .cache/llm.jsonl);
without a key, or with --offline, Chief answers what its rules can and says so for the rest.
"""
import argparse
import sys
from pathlib import Path
from typing import List, NamedTuple, Optional

from mira.agent import Reply, ask
from mira.llm import DEFAULT_MODEL, CachedClient, GeminiClient, ModelClient
from mira.session import Session
from mira.store import load_store
from mira.timeutil import at_ist, parse_time

DAY = "2026-12-14"
CACHE_PATH = Path(__file__).resolve().parent / ".cache" / "llm.jsonl"


class Step(NamedTuple):
    """One script line: a directive (data, login, echo, trace) or a question (ask at a clock time)."""
    kind: str
    value: str
    clock: Optional[str] = None
    login: Optional[str] = None


def parse_script(text: str) -> List[Step]:
    """Read a script: '@directive value', or 'HH:MM | text' / 'HH:MM | login | text'; '#' starts a comment."""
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


def make_client(offline: bool, session: Session) -> Optional[ModelClient]:
    """A cached Gemini client when a key is set and --offline is not given; else None (rules only)."""
    live = None if offline else GeminiClient.from_env()
    if live is None:
        return None
    cached = CachedClient(live, CACHE_PATH, live.model)
    session.on_forget.append(cached.purge)
    return cached


def render_reply(reply: Reply, trace: bool, label: str = "") -> str:
    """Chief's text, then (with trace) route, tool calls, sources and the verifier verdict."""
    lines = [label + reply.text]
    if trace:
        lines += ["  " + line for line in reply.trace]
        lines.append("  path: {} | sources: {} | verified: {}".format(
            reply.path, ", ".join(reply.sources) or "none", "yes" if reply.verified else "NO"))
    return "\n".join(lines)


def cost_line(session: Session, client: Optional[ModelClient]) -> str:
    """The session's model calls, tokens and estimated cost on one line."""
    model = getattr(getattr(client, "_inner", client), "model", DEFAULT_MODEL)
    return "cost: " + session.costs.line(model)


def audit_line(session: Session) -> str:
    """How many emitted texts quote a forgotten note (should be zero)."""
    return "leak audit: {} leaks in {} emitted texts".format(len(session.audit_leaks()), len(session.log))


def ask_once(args: argparse.Namespace) -> None:
    """Answer one question from the command line."""
    session = Session(load_store(Path(args.folder)))
    client = make_client(args.offline, session)
    reply = ask(session.store, "TW", args.login, parse_time(args.at), args.text, client, session)
    print(render_reply(reply, args.trace))
    if args.trace:
        print(cost_line(session, client))


def close_session(session: Session, client: Optional[ModelClient]) -> None:
    """Print the leak audit and the cost line of a finished session."""
    print(audit_line(session))
    print(cost_line(session, client))


def _relative_to(script: Path, folder: str) -> Path:
    """A script's @data folder, read relative to the script file unless it is absolute."""
    path = Path(folder)
    return path if path.is_absolute() else script.resolve().parent / path


def replay(args: argparse.Namespace) -> None:
    """Replay a script; a new @data folder starts a new session (and a new memory)."""
    session: Optional[Session] = None
    client: Optional[ModelClient] = None
    login, trace = "", args.trace
    for step in parse_script(Path(args.script).read_text(encoding="utf-8")):
        if step.kind == "data":
            if session is not None:
                close_session(session, client)
            session = Session(load_store(_relative_to(Path(args.script), step.value)))
            client = make_client(args.offline, session)
            print("== data: " + step.value)
        elif step.kind == "login":
            login = step.value
        elif step.kind == "echo":
            print(step.value)
        elif step.kind == "trace":
            trace = step.value == "on"
        else:
            who = step.login or login
            print("[{}] {}> {}".format(step.clock, who, step.value))
            reply = ask(session.store, "TW", who, at_ist(DAY, step.clock), step.value, client, session)
            print(render_reply(reply, trace, "Chief: "))
    close_session(session, client)


def build_parser() -> argparse.ArgumentParser:
    """The command-line interface."""
    cli = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    cli.add_argument("folder", nargs="?", help="data folder (questions are not read; the tables are)")
    cli.add_argument("text", nargs="?", help="the rider's question")
    cli.add_argument("--login", help="trusted login of the rider asking")
    cli.add_argument("--at", help="question time, ISO with offset, e.g. 2026-12-14T09:00+05:30")
    cli.add_argument("--script", help="replay a scripted session (see demo/story.txt)")
    cli.add_argument("--trace", action="store_true", help="show route, tool calls, sources, verdict and cost")
    cli.add_argument("--offline", action="store_true", help="never call a model")
    return cli


def main(argv: Optional[List[str]] = None) -> int:
    """Entry point: one question, or a scripted replay."""
    cli = build_parser()
    args = cli.parse_intermixed_args(argv)
    if args.script:
        replay(args)
    elif args.folder and args.text and args.login and args.at:
        ask_once(args)
    else:
        cli.error("give FOLDER TEXT --login LOGIN --at TIME, or --script FILE")
    return 0


if __name__ == "__main__":
    sys.exit(main())
