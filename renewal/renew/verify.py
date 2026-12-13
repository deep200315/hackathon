"""'Done. And checked.': check a drafted reply and any supplier draft against the engine before anyone sees it
(adapted from engine/mira/verify.py).

The model may phrase; it can never change a number, the action, the booking state or cite what the viewer cannot
see. Rules:
- every INR amount must equal an engine number (or a number a tool returned this turn, all engine-derived);
- every percent / bps must equal the engine's real rate or a policy limit, unless the sentence attributes it to
  its speaker ('the supplier says 8.0%') and it is a number someone claimed or a tool derived this turn;
- never say booked / secured / reserved unless a receipt exists, and the stated booking state must match;
- the stated action must equal next.action, and no other action may be named;
- every cited record id must be visible to this viewer now;
- a supplier draft is only allowed for request_hold / review_price, must start 'HOLD <lot> / ' and must pass the
  outbound firewall.
"""
import re
from dataclasses import dataclass
from fractions import Fraction
from typing import Any, Dict, Iterable, List, NamedTuple, Optional, Set

from renew.claims import audit_claims
from renew.firewall import Secrets, check, scan_numbers, secrets_for
from renew.money import once_charge
from renew.scope import Scope

RECORD_ID = re.compile(r"\bx[0-9a-f]{12}\b")
ACTION_TOKENS = {"request_hold": re.compile(r"\brequest_hold\b"), "pause_contact": re.compile(r"\bpause_contact\b"),
                 "review_price": re.compile(r"\breview_price\b"), "escalate": re.compile(r"\bescalat\w*", re.I)}
BOOKING = re.compile(r"\b(?:booked|secured|reserved)\b", re.I)
NEGATION = re.compile(r"\b(?:not|no|never|nobody|none|nothing|cannot|unless|until|without|whether|if|neither|nor)\b"
                      r"|n't\b|\?", re.I)
ATTRIBUTION = re.compile(r"\b(?:supplier|says|said|claims?|claimed|wrote|quoted|quotes|according|letter|fleet alone|"
                         r"fleet-only|look-alike|draft|first proposal)\b", re.I)
QUOTED = re.compile(r"\"[^\"]*\"|“[^”]*”|'[^']{3,}'")
SENTENCE = re.compile(r"(?<=[.!?])\s+|\n+")          # numbers are judged per sentence
CLAUSE = re.compile(r"(?<=[.!?;,])\s+|\n+|\s+(?:but|and|so)\s+")   # booking claims per clause


class Verdict(NamedTuple):
    ok: bool
    reasons: List[str]


@dataclass
class Facts:
    """Everything the verifier compares against, computed once per question from the engine."""
    scope: Scope
    row: Dict[str, Any]
    amounts: Set[int]
    rates: Set[int]
    claimed: Set[Fraction]
    visible: Set[str]
    secrets: Secrets
    lot: str

    @classmethod
    def of(cls, scope: Scope) -> "Facts":
        answer = scope.answer()
        row, ev = answer.to_row(), answer.evidence
        amounts = {row["agreement"]["original"], row["agreement"]["current"]}
        rates: Set[int] = set()
        if row["price"] is not None:
            price = row["price"]
            amounts |= {price["annual"], price["increase"], price["year_one"], abs(price["increase"])}
            amounts.add(once_charge(ev.quote.lines, "Mobilisation"))
            rates.add(price["bps"])
        for policy in scope.policies():
            amounts.add(policy.year_one_limit)
            rates.add(policy.max_bps)
        claimed: Set[Fraction] = set()
        for claim in audit_claims(scope)["claims"]:
            for number in scan_numbers(claim["said"]):
                claimed.add(number.value)
        return cls(scope, row, {a for a in amounts if a is not None}, rates, claimed, scope.visible_ids(),
                   secrets_for(scope), ev.terms.lot)


def _close(value: Fraction, allowed: Iterable[int], tolerance: Fraction) -> bool:
    return any(abs(value - a) <= tolerance for a in allowed)


def _number_reasons(message: str, facts: Facts, tool_amounts: Set[Fraction], tool_rates: Set[Fraction]) -> List[str]:
    reasons = []
    for sentence in SENTENCE.split(message):
        attributed = bool(ATTRIBUTION.search(sentence))
        quoted = " ".join(QUOTED.findall(sentence))
        for number in scan_numbers(sentence, (facts.lot,)):
            in_quotes = number.shown in quoted
            if number.kind == "rate":
                if _close(number.value, facts.rates, Fraction(5)):
                    continue
                if (attributed or in_quotes) and _close(number.value, facts.claimed | tool_rates, Fraction(5)):
                    continue
                reasons.append("names the rate {} but the engine's real increase is {} bps (policy limits {})".format(
                    number.shown, facts.row["price"]["bps"] if facts.row["price"] else "unknown",
                    sorted(r for r in facts.rates)))
            elif number.marked:
                if _close(number.value, facts.amounts, max(Fraction(1), number.value / 1000)):
                    continue
                if number.value in tool_amounts:
                    continue
                if (attributed or in_quotes) and number.value in facts.claimed:
                    continue
                reasons.append("names the amount {}, which is not an engine number".format(number.shown))
    return reasons


def _booking_reasons(message: str, decision: Dict[str, Any], facts: Facts) -> List[str]:
    receipt = facts.row["followup"]["receipt"]
    reasons = []
    if bool(decision.get("buses_reserved")) != (receipt is not None):
        reasons.append("states buses_reserved={} but the engine {}".format(
            decision.get("buses_reserved"), "has receipt " + receipt if receipt else "has no receipt"))
    if receipt is None:
        unquoted = QUOTED.sub(" ", message)
        for sentence in CLAUSE.split(unquoted):
            if BOOKING.search(sentence) and not NEGATION.search(sentence):
                reasons.append("says the buses are booked/secured/reserved ({!r}) but no valid HOLD receipt exists".format(
                    sentence.strip()[:80]))
    return reasons


def _action_reasons(message: str, decision: Dict[str, Any], facts: Facts) -> List[str]:
    action = facts.row["next"]["action"]
    reasons = []
    if decision.get("action") != action:
        reasons.append("states action {} but the engine's next action is {}".format(decision.get("action"), action))
    for name, pattern in ACTION_TOKENS.items():
        if name != action and pattern.search(message):
            reasons.append("names the action {} but the engine's next action is {}".format(name, action))
    return reasons


def _id_reasons(message: str, sources: List[str], facts: Facts) -> List[str]:
    cited = set(RECORD_ID.findall(message)) | set(sources)
    return ["cites {}, which this viewer cannot see now".format(i) for i in sorted(cited - facts.visible)]


def draft_reasons(draft: str, facts: Facts) -> List[str]:
    """Why a supplier draft may not be proposed (empty when it may)."""
    action = facts.row["next"]["action"]
    reasons = []
    if action not in ("request_hold", "review_price"):
        reasons.append("no supplier draft is allowed when the next action is {}".format(action))
    if not draft.startswith("HOLD {} / ".format(facts.lot)):
        reasons.append("the supplier draft must start 'HOLD {} / '".format(facts.lot))
    verdict = check(draft, facts.secrets)
    reasons += ["firewall: " + r for r in verdict.reasons()]
    return reasons


def verify_reply(message: str, decision: Dict[str, Any], sources: List[str], facts: Facts,
                 supplier_draft: Optional[str] = None, tool_numbers: Iterable[str] = (),
                 allowed_sentences: Iterable[str] = ()) -> Verdict:
    """Every reason the reply (and its supplier draft) may not be shown; ok when there is none.

    allowed_sentences are engine-written history sentences (what_changed) returned this turn: they may name
    earlier values and are taken out before the number, booking and action checks (their ids are still checked).
    """
    ids_message = message
    for sentence in allowed_sentences:
        message = message.replace(sentence, " ")
    found = [n for text in tool_numbers for n in scan_numbers(text)]
    tool_amounts = {n.value for n in found if n.kind == "amount" and n.marked}
    tool_rates = {n.value for n in found if n.kind == "rate"}
    reasons = (_number_reasons(message, facts, tool_amounts, tool_rates) + _booking_reasons(message, decision, facts)
               + _action_reasons(message, decision, facts) + _id_reasons(ids_message, sources, facts))
    if supplier_draft is not None:
        reasons += draft_reasons(supplier_draft, facts)
    return Verdict(not reasons, reasons)
