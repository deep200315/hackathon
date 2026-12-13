"""Rider-facing wording for the rule path, built only from tool results (parsed fields and ids)."""
from datetime import datetime
from typing import List, Optional

from mira.explain import DESK_ADVICE, STILL_CHECKING
from mira.timeutil import IST
from mira.tools import Result
from mira.verify import Draft

UNKNOWN_IDENTITY = "I can't confirm who you are. " + DESK_ADVICE
NO_PASS = "I can't find a valid pass for today. " + DESK_ADVICE
CANCELLED = "Your pass for today is cancelled, so there is no trip. " + DESK_ADVICE
NO_SHEET = "No approved sheet is visible for your trip yet. " + DESK_ADVICE
ABSTAIN = "I can't confirm that. " + DESK_ADVICE
OFFLINE = "I can't answer that offline; please ask the transport desk."
MODEL_DOWN = "I couldn't reach the assistant right now. " + DESK_ADVICE
FUTURE = "I can only tell you what was known up to now, not what comes later."
GENERIC_ERROR = "I couldn't look that up. " + DESK_ADVICE
NO_HISTORY = "I can't see any gate changes for your trip yet. " + DESK_ADVICE
NO_NOTE_TO_FORGET = "I have no note of yours to forget."


def _clock(moment: datetime) -> str:
    return moment.astimezone(IST).strftime("%H:%M")


def _prefix(as_of: Optional[datetime]) -> str:
    return "" if as_of is None else "As of {}: ".format(_clock(as_of))


def abstain(message: str, sources: Optional[List[str]] = None) -> Draft:
    """A reply that names no gate."""
    return Draft(None, None, sources or [], message, abstain=True)


def confirmed_text(gate: int, route: str, departure: Optional[str], as_of: Optional[datetime]) -> str:
    """The sentence for an agreed gate, in the present tense or as of a past moment."""
    if as_of is not None:
        return "{}Gate {} on route {} (the transport sheet and the boarding marshal agreed).".format(
            _prefix(as_of), gate, route)
    leaves = "" if departure is None else " Your bus leaves at {}.".format(departure)
    return "Go to Gate {} on route {}. The transport sheet and the boarding marshal agree.{}".format(
        gate, route, leaves)


def gate_reply(ticket: Result, gate: Result, as_of: Optional[datetime]) -> Draft:
    """Reply to a gate question from the my_ticket and gate_status results."""
    prefix = _prefix(as_of)
    if ticket.get("none"):
        return abstain(prefix + NO_PASS)
    sources = [ticket["mail"]]
    if ticket["cancelled"]:
        return abstain(prefix + CANCELLED, sources)
    sources += gate["sources"]
    if gate["state"] == "unknown":
        return abstain(prefix + NO_SHEET, sources)
    if gate["state"] != "confirmed":
        return abstain(prefix + STILL_CHECKING, sources)
    message = confirmed_text(gate["agreed_gate"], gate["route"], gate["departure"], as_of)
    return Draft(gate["agreed_gate"], gate["route"], sources, message)


def note_reply(note: Result, as_of: Optional[datetime]) -> Draft:
    """Reply to a note question: the note, quoted, or that there is none."""
    if note.get("none"):
        return Draft(None, None, [], "You have no note right now." if as_of is None
                     else "As of {} you had no note.".format(_clock(as_of)))
    lead = "Your note" if as_of is None else "As of {} your note was".format(_clock(as_of))
    return Draft(None, None, note["sources"], '{}: "{}".'.format(lead, note["text"]), quoted=note["text"])


def forget_reply(result: Result) -> Draft:
    """Reply to a forget request, citing the deletion receipt (a hash prefix, never the text)."""
    if result.get("none"):
        return Draft(None, None, [], NO_NOTE_TO_FORGET)
    return Draft(None, None, [], "Done. I've forgotten your note. Receipt: {}.".format(result["receipt"]))


def why_reply(history: Result) -> Draft:
    """Reply to 'why did my gate change?': the engine's own story of the sheet and marshal chain."""
    if history.get("none"):
        return abstain(NO_HISTORY)
    return Draft(None, None, history["sources"], "Here is what changed for your trip. " + " ".join(history["story"]))


def receipt_reply(receipt: Result) -> Draft:
    """Reply to a receipt request: when the note was forgotten and where that sits in the memory log."""
    if receipt.get("none"):
        return Draft(None, None, [], "I have no deletion receipt for you.")
    return Draft(None, None, [], "Your note was forgotten at {}. Receipt {}: entry {} in the memory log (head {}).".format(
        receipt["forgotten_at"][11:16], receipt["receipt"], receipt["ledger_seq"], receipt["ledger_head"][:12]))


def error_reply(error: str) -> Draft:
    """Reply when a tool refused the request."""
    return abstain(FUTURE if error == "as_of is in the future" else GENERIC_ERROR)
