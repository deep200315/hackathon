"""'Done. And checked.': re-derive the truth with the engine's rules and check a drafted reply against it.

The model can phrase a reply; it can never change the gate. Every failure reason is collected.
"""
import re
from dataclasses import dataclass
from datetime import datetime
from typing import FrozenSet, List, NamedTuple, Optional, Set, Tuple

from mira import engine
from mira.audit import LeakAudit
from mira.engine import Answer, Question, Source
from mira.timeutil import ist_day

NUMBER_WORDS = {word: n for n, word in enumerate(
    "zero one two three four five six seven eight nine ten eleven twelve thirteen fourteen fifteen "
    "sixteen seventeen eighteen nineteen twenty".split())}
GATE_MENTION = re.compile(r"\bgate\s*(\d+|{})\b".format("|".join(NUMBER_WORDS)), re.I)
RECORD_ID = re.compile(r"\bx[0-9a-f]{12}\b")
STAFF_KEY = re.compile(r"\bU\d{5}\b")


@dataclass(frozen=True)
class Draft:
    """What a reply claims: the gate and route it names, the records it cites, and its text."""
    gate: Optional[int]
    route: Optional[str]
    sources: List[str]
    message: str
    quoted: str = ""         # the rider's own visible note text quoted in the message (not a gate claim)
    abstain: bool = False    # the message tells the rider to ask the transport desk


@dataclass(frozen=True)
class Verdict:
    """Whether a draft passed, and every reason it did not."""
    ok: bool
    reasons: List[str]


class Allowed(NamedTuple):
    """Engine-written sentences and record ids a draft may repeat even though they speak of older gates."""
    sentences: Tuple[str, ...] = ()
    ids: FrozenSet[str] = frozenset()


NOTHING_EXTRA = Allowed()


def truth_at(source: Source, org: str, login: str, t: datetime, as_of: datetime) -> Answer:
    """The engine's answer for this rider as of a past moment, using what Chief knows at t.

    With as_of == t this is exactly engine.answer. For an earlier as_of only records that existed then
    count (a pass sent by then, dispatch posted by then); a pass received since is known at t.
    """
    if as_of == t:
        return engine.answer(source, Question("verify", org, login.lower(), t, ist_day(t)))
    result = Answer(Question("verify", org, login.lower(), t, ist_day(as_of)))
    result.identity = engine.pick_identity(source.aliases_with_email(org, login.lower()),
                                           lambda staff: source.is_active(org, staff), t)
    if result.identity is None:
        return result
    staff, day = result.identity.staff, ist_day(as_of)
    sent_by_then = [(m, a) for m, a in source.mails_resolved_to(org, staff) if m.sent <= as_of]
    result.passage = engine.pick_passage(sent_by_then, day, t)[0]
    trip = None if result.passage is None else result.passage.ticket.trip
    if trip is not None:
        result.decision = engine.pick_decision(source.dispatch_for(org, trip, day), as_of)[0]
        result.note = engine.pick_note(source.notes_of(org, staff), as_of)
    return result


def evidence_ids(answer: Answer) -> Set[str]:
    """Ids of every record the engine used for this rider: the only ids a reply may cite."""
    records = [answer.identity, answer.note]
    if answer.passage is not None:
        records += [answer.passage.mail, answer.passage.alias]
    if answer.decision is not None:
        records += [answer.decision.sheet, answer.decision.marshal]
    return {record.id for record in records if record is not None}


def gate_state_of(answer: Answer) -> str:
    """confirmed | conflicting | unconfirmed | unknown, read off the engine's decision."""
    decision = answer.decision
    if decision is None:
        return "unknown"
    if decision.marshal is None:
        return "unconfirmed"
    return "confirmed" if decision.gate is not None else "conflicting"


def gates_named(text: str) -> Set[int]:
    """Every gate number the text names, as digits ("Gate 7") or words ("gate seven")."""
    return {int(n) if n.isdigit() else NUMBER_WORDS[n.lower()] for n in GATE_MENTION.findall(text)}


def _agreed_gate(answer: Answer) -> Optional[int]:
    return None if answer.decision is None else answer.decision.gate


def _claimed_text(draft: Draft, allowed: Allowed) -> str:
    """The message minus the rider's own quoted note and the engine's own history sentences."""
    text = draft.message.replace(draft.quoted, "") if draft.quoted else draft.message
    for sentence in allowed.sentences:
        text = text.replace(sentence, "")
    return text


def _gate_reasons(draft: Draft, answer: Answer, allowed: Allowed) -> List[str]:
    agreed = _agreed_gate(answer)
    reasons: List[str] = []
    if draft.gate is not None and draft.gate != agreed:
        reasons.append("claims Gate {} but the engine {}".format(draft.gate, _describe(agreed)))
    for number in sorted(gates_named(_claimed_text(draft, allowed)) - {agreed}):
        reasons.append("message names Gate {} but the engine {}".format(number, _describe(agreed)))
    expected_route = None if answer.decision is None else answer.decision.sheet.route
    if draft.route is not None and draft.route != expected_route:
        reasons.append("names route {} but the engine route is {}".format(draft.route, expected_route))
    return reasons


def _describe(agreed: Optional[int]) -> str:
    return "has no agreed gate" if agreed is None else "agreed Gate {}".format(agreed)


def _source_reasons(draft: Draft, visible: Set[str], recalled: Set[str]) -> List[str]:
    reasons = []
    for cited in draft.sources:
        if cited not in visible:
            reasons.append("cites {}, which the engine did not use for this rider".format(cited))
        elif cited not in recalled:
            reasons.append("cites {}, which no tool returned this turn".format(cited))
    return reasons


def _leak_reasons(draft: Draft, answer: Answer, visible: Set[str], audit: LeakAudit) -> List[str]:
    reasons = []
    rider = None if answer.identity is None else (answer.question.org, answer.identity.staff)
    if audit.leaks(draft.message, rider):
        reasons.append("message quotes a forgotten note")
    own = None if answer.identity is None else answer.identity.staff
    reasons += ["message mentions another rider's staff key " + key
                for key in STAFF_KEY.findall(draft.message) if key != own]
    reasons += ["message mentions record {}, which this rider cannot see".format(found)
                for found in RECORD_ID.findall(draft.message) if found not in visible]
    return reasons


def verify(draft: Draft, answer: Answer, audit: LeakAudit, recalled: Set[str],
           allowed: Allowed = NOTHING_EXTRA) -> Verdict:
    """Check a draft against the engine's evidence; recalled is the set of ids tools returned this turn.

    allowed holds what the history tool returned this turn: its sentences may name old gates, and its
    ids (all visible to this rider at the time) may be cited.
    """
    visible = evidence_ids(answer) | allowed.ids
    reasons = (_gate_reasons(draft, answer, allowed) + _source_reasons(draft, visible, recalled)
               + _leak_reasons(draft, answer, visible, audit))
    return Verdict(not reasons, reasons)
