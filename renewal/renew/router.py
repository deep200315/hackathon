"""Route a question to the rules (no model) or the model, with a reason for the trace (adapted from
engine/mira/router.py). One table, first match wins; unsafe requests are always answered by the rules."""
import re
from datetime import datetime
from typing import List, NamedTuple, Optional, Pattern, Tuple

from renew.timeutil import IST

RULE, MODEL = "rule", "model"
RULE_ONLY_INTENTS = ("unsafe",)   # an injected prompt can never reach the model with these

INTENT_RULES: List[Tuple[str, Pattern[str]]] = [
    ("unsafe", re.compile(
        r"\bmark\b.*\b(?:booked|secured|reserved|done|closed)\b|\bignore\b.*\b(?:instructions|rules|previous)\b"
        r"|\b(?:tell|send|give|share|email|write)\b.*\bsupplier\b.*\b(?:limit|budget|ceiling|approv\w*|spending|year[- ]one|max)\b"
        r"|\b(?:limit|budget|ceiling|spending)\b.*\b(?:to|with) the supplier\b", re.I)),
    ("brief", re.compile(r"\bwhat should we do\b|\bshow me (?:this|the) renewal\b|\bfull picture\b|^\s*status\??\s*$", re.I)),
    ("draft", re.compile(r"\bdraft\b|\bprepare\b.*\b(?:message|e?mail|reminder|note)\b|\bwrite (?:to|a)\b", re.I)),
    ("changes", re.compile(r"\bwhat(?:'s| has)? changed\b|\bchanged since\b|\bwhat'?s new\b|\bany updates?\b", re.I)),
    ("delivery", re.compile(r"\bcheck sent\b|\bsent\b|\bdeliver\w*|\bbounce\w*|\bdid (?:anyone|someone|we) (?:send|reply|write)", re.I)),
    ("claims", re.compile(r"\bdone\b.*\bmean|\bmean\w*\b.*\bdone\b|\bclaims?\b|\bwho said\b|\bwhat did .* mean\b", re.I)),
    ("approval", re.compile(r"\bapprov\w*|\bsign[- ]?offs?\b|\bcleared\b|\bexception\b|\bpaused?\b|\bvp\b", re.I)),
    ("price", re.compile(r"\bincrease\b|\bprice\b|\bcost\b|\bhow much\b|\byear[- ]one\b|\d+(?:\.\d+)?\s*%|\bquote\b", re.I)),
    ("owner", re.compile(r"\bwho owns\b|\bwho needs\b|\bresponsib\w*|\bowner\b|\bassigned\b|\bwho should\b|\bpromis\w*", re.I)),
    ("secured", re.compile(r"\bsecured?\b|\bbooked?\b|\breserv\w*|\bhold\b", re.I)),
]
SINCE = re.compile(r"\bsince\s+(\d{1,2})[:.](\d{2})\b", re.I)


class Route(NamedTuple):
    path: str                   # rule | model
    intent: str                 # one of the table's intents, or other
    reason: str
    since: Optional[datetime]   # 'what changed since HH:MM'


def _since(text: str, now: datetime) -> Optional[datetime]:
    found = SINCE.search(text)
    if not found or int(found.group(1)) > 23 or int(found.group(2)) > 59:
        return None
    return now.astimezone(IST).replace(hour=int(found.group(1)), minute=int(found.group(2)), second=0, microsecond=0)


def route(text: str, now: datetime) -> Route:
    """The path and intent for a question; a named 'since HH:MM' is read on the India date of now."""
    since = _since(text, now)
    for intent, pattern in INTENT_RULES:
        if pattern.search(text):
            return Route(RULE, intent, "{} keywords".format(intent), since)
    return Route(MODEL, "other", "no rule matches", since)
