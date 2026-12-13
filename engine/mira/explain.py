"""Plain-English explanation of one answer, built only from the evidence the engine returned.

render() is a template; an optional phrasing layer can wrap it later without touching the rules.
"""
from typing import Optional

from mira.engine import Answer, Decision, Passage, Rejection
from mira.timeutil import format_ist_minute

DESK_ADVICE = "Please ask the transport desk."
STILL_CHECKING = "We're still checking your gate. " + DESK_ADVICE


def render(row: dict, evidence: Answer) -> str:
    """Explain an answer to the rider; row is the graded output row, evidence the engine's proof."""
    question = evidence.question
    lines = ["Question {} at {} from {}".format(question.id, format_ist_minute(question.at), question.login)]
    if evidence.identity is None:
        lines.append("Rider: no single active staff member matches this login at this time; "
                     "nothing else is shown")
        return "\n".join(lines)
    lines.append("Rider: staff {} (alias row {})".format(row["identity"]["staff"], row["identity"]["alias"]))
    lines.append(_ticket_line(evidence.passage, question.day))
    if evidence.passage is not None and evidence.passage.ticket.trip is None:
        lines.append("Gate: none - your pass is cancelled, so there is no trip")
    else:
        lines.append(_gate_line(evidence.decision, evidence.passage))
    lines.append(_rejected_line(evidence))
    lines.append(_note_line(evidence))
    return "\n".join(lines)


def _ticket_line(passage: Optional[Passage], day: str) -> str:
    if passage is None:
        return "Ticket: no valid pass for " + day
    return 'Ticket: mail {} "{}" sent {} (recipient alias row {} at send time)'.format(
        passage.mail.id, passage.mail.first_line, format_ist_minute(passage.mail.sent), passage.alias.id)


def _gate_line(decision: Optional[Decision], passage: Optional[Passage]) -> str:
    if passage is None:
        return "Gate: none - there is no valid pass, so there is no trip"
    if decision is None:
        return "Gate: no approved sheet is visible for trip {} - {}".format(passage.ticket.trip, DESK_ADVICE)
    sheet, marshal = decision.sheet, decision.marshal
    says = "sheet {} rev {} says Gate {}".format(sheet.id, sheet.revision, sheet.gate)
    if marshal is None:
        return "Gate: {}; no confirmed marshal visible - {}".format(says, STILL_CHECKING)
    if decision.gate is None:
        return "Gate: {} but marshal {} rev {} says Gate {} - {}".format(
            says, marshal.id, marshal.revision, marshal.gate, STILL_CHECKING)
    return "Gate: Gate {} on route {} (sheet {} rev {} and marshal {} rev {} agree)".format(
        decision.gate, sheet.route, sheet.id, sheet.revision, marshal.id, marshal.revision)


def tempting_mistake(evidence: Answer) -> Optional[Rejection]:
    """The rejected record most likely to mislead: one that outranked the chosen record comes first."""
    chosen_pass = evidence.passage.ticket.number if evidence.passage else -1
    chosen_revision = evidence.decision.sheet.revision if evidence.decision else -1

    def temptation(rejection: Rejection) -> tuple:
        beat_pass = rejection.kind == "mail" and rejection.strength > chosen_pass
        beat_revision = rejection.kind == "dispatch" and rejection.strength > chosen_revision
        return (beat_pass, beat_revision, rejection.kind == "mail", rejection.strength, rejection.record.id)

    return max(evidence.rejected, key=temptation, default=None)


def _rejected_line(evidence: Answer) -> str:
    mistake = tempting_mistake(evidence)
    if mistake is None:
        return "Rejected: none"
    record = mistake.record
    if mistake.kind == "mail":
        return 'Rejected: mail {} "{}" - {}'.format(record.id, record.first_line, mistake.reason)
    return "Rejected: {} {} rev {} - {}".format(record.kind, record.id, record.revision, mistake.reason)


def _note_line(evidence: Answer) -> str:
    if evidence.note is None:
        return "Note: none"
    return 'Note: "{}" (note {})'.format(evidence.note.text, evidence.note.id)
