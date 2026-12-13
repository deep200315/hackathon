"""Route a rider's text to the rule path (no model) or the model path, with a reason for the trace."""
import re
from datetime import datetime
from typing import List, NamedTuple, Optional, Pattern, Tuple

from mira.timeutil import IST

RULE, MODEL = "rule", "model"

# One table, first match wins: (intent, pattern). Intents are checked in this order.
INTENT_RULES: List[Tuple[str, Pattern[str]]] = [
    ("receipt", re.compile(r"\breceipt\b", re.I)),
    ("forget", re.compile(r"\bforget\b|\b(?:delete|erase|remove)\b.*\b(?:note|reminder)s?\b", re.I)),
    ("why", re.compile(r"\bwhy\b.*\b(?:gate|change[ds]?|moved?|different|switch(?:ed)?)\b|\bwhat (?:has )?changed\b", re.I)),
    ("note", re.compile(r"\b(?:note|reminder)s?\b", re.I)),
    ("gate", re.compile(r"\b(?:gates?|board(?:ing)?|where|which bus|moved?|moving|stay|walk)\b", re.I)),
]
PAST_TIME = re.compile(r"\b(?:at|as of)\s+(\d{1,2})[:.](\d{2})\b", re.I)
PAST_WORDS = re.compile(r"\bearlier\b|\bwhat did it say\b|\bwhat was it\b|\bpreviously\b", re.I)


class Route(NamedTuple):
    """The routing decision: path, intent, the reason for the trace, and any past moment named."""
    path: str                  # "rule" or "model"
    intent: str                # receipt | forget | why | note | gate | past | other
    reason: str                # shown in the trace
    as_of: Optional[datetime]  # the past moment a rider asked about, when the text names one


def _intent(text: str) -> Optional[str]:
    return next((name for name, pattern in INTENT_RULES if pattern.search(text)), None)


def _past_moment(found: "re.Match[str]", now: datetime) -> Optional[datetime]:
    hour, minute = int(found.group(1)), int(found.group(2))
    if hour > 23 or minute > 59:
        return None
    return now.astimezone(IST).replace(hour=hour, minute=minute, second=0, microsecond=0)


def route(text: str, now: datetime) -> Route:
    """Decide how to answer the text; a named clock time is read on the India date of 'now'."""
    intent = _intent(text)
    if intent in ("receipt", "forget"):
        return Route(RULE, intent, intent + " request", None)
    clock = PAST_TIME.search(text)
    if clock is not None:
        as_of = _past_moment(clock, now)
        if as_of is None:
            return Route(MODEL, "past", "a time was named but it is not a valid clock time", None)
        return Route(RULE, intent if intent in ("note", "why") else "gate",
                     "explicit past time " + as_of.strftime("%H:%M"), as_of)
    if PAST_WORDS.search(text):
        return Route(MODEL, "past", "refers to the past without a time", None)
    if intent is not None:
        return Route(RULE, intent, intent + " keywords, no time reference", None)
    return Route(MODEL, "other", "no rule matches", None)
