"""Outbound privacy firewall (data-loss prevention) for anything addressed to the supplier.

Deny by default: a supplier-bound text may not contain any money amount or rate at all, and the hit is named
when it equals an internal figure (current, annual, increase, year one, original, policy limits) in any format:
'5,800,000', '58,00,000', '5800000', '58 lakh', '5.8 million', 'INR 58L', '6%', '600 bps', '6 per cent'.
It also blocks approval words, the names of approving officers, policy note text and internal addresses.
("Do not share our spending limit with the supplier.") Times, dates, the lot code and small counts pass.
"""
import re
from dataclasses import dataclass, field
from fractions import Fraction
from typing import Dict, FrozenSet, Iterable, List, NamedTuple, Optional, Set, Tuple

from renew.scope import Scope


class Hit(NamedTuple):
    kind: str
    match: str


@dataclass(frozen=True)
class FirewallVerdict:
    ok: bool
    hits: List[Hit]

    def reasons(self) -> List[str]:
        return ["{} ({!r})".format(h.kind, h.match) for h in self.hits]


@dataclass
class Secrets:
    amounts: Dict[int, str] = field(default_factory=dict)      # rupees -> name
    rates: Dict[int, str] = field(default_factory=dict)        # basis points -> name
    names: Set[str] = field(default_factory=set)               # officer names
    emails: Set[str] = field(default_factory=set)
    domains: Set[str] = field(default_factory=set)
    notes: List[str] = field(default_factory=list)
    allowed: FrozenSet[str] = frozenset()                      # tokens stripped before scanning (lot code)


WORDS: List[Tuple[str, "re.Pattern[str]"]] = [
    ("word:approval", re.compile(r"\bapprov\w*", re.I)),
    ("word:cleared", re.compile(r"\bclear(?:ed|ance|s)?\b", re.I)),
    ("word:exception", re.compile(r"\bexception\w*", re.I)),
    ("word:signoff", re.compile(r"\bsign(?:ed)?[- ]?offs?\b", re.I)),
    ("word:finance", re.compile(r"\bfinance\b", re.I)),
    ("word:budget", re.compile(r"\bbudget\w*", re.I)),
    ("word:limit", re.compile(r"\blimit\w*|\bceiling\b|\bcap\b", re.I)),
    ("word:policy", re.compile(r"\bpolic(?:y|ies)\b", re.I)),
    ("word:spend", re.compile(r"\bspend\w*", re.I)),
    ("word:year_one", re.compile(r"\byear[- ]one\b", re.I)),
    ("word:increase", re.compile(r"\bincrease\w*", re.I)),
    ("word:vp", re.compile(r"\bVP\b|\bvice president\b", re.I)),
    ("word:audit", re.compile(r"\baudit\w*", re.I)),
    ("word:internal", re.compile(r"\binternal\b", re.I)),
]
EMAIL = re.compile(r"[\w.+-]+@[\w-]+(?:\.[\w-]+)+", re.I)
STRIP = [re.compile(r"\b\d{4}-\d{2}-\d{2}(?:T\d{2}:\d{2}(?::\d{2})?(?:[+-]\d{2}:\d{2}|Z)?)?"),   # dates and ISO times
         re.compile(r"\b\d{1,2}:\d{2}\b"),                                                         # clock times
         re.compile(r"\bx[0-9a-f]{12}\b"), re.compile(r"\blot[0-9a-f]{12}\b"), EMAIL]
UNITS = {"lakh": 100000, "lakhs": 100000, "lac": 100000, "lacs": 100000, "l": 100000, "crore": 10 ** 7,
         "crores": 10 ** 7, "cr": 10 ** 7, "million": 10 ** 6, "mn": 10 ** 6, "m": 10 ** 6, "k": 1000,
         "thousand": 1000}
RATE_UNITS = {"%": 100, "percent": 100, "per cent": 100, "pc": 100, "bps": 1, "basis points": 1, "basis point": 1}
NUMBER = re.compile(
    r"(?P<cur>₹|\brs\.?|\binr)?\s*(?P<num>\d[\d,]*(?:\.\d+)?)\s*"
    r"(?P<unit>%|per cent|percent|pc\b|bps\b|basis points?|lakhs?\b|lacs?\b|crores?\b|cr\b|million\b|mn\b|"
    r"thousand\b|[lmk]\b)?", re.I)


class Number(NamedTuple):
    """A rate (value in basis points) or an amount (value in rupees) found in a text."""
    kind: str
    value: Fraction
    shown: str
    marked: bool      # has a unit or currency, or is a large plain number: it is meant as money
    start: int


def scan_numbers(text: str, allowed: Iterable[str] = ()) -> List[Number]:
    """Every rate and amount in a text, after times, dates, record ids, lot codes and addresses are blanked out
    (blanking keeps positions, so start points into the original text)."""
    scan = text
    for token in allowed:
        scan = scan.replace(token, " " * len(token))
    for pattern in STRIP:
        scan = pattern.sub(lambda m: " " * len(m.group(0)), scan)
    found: List[Number] = []
    for match in NUMBER.finditer(scan):
        value = Fraction(match.group("num").replace(",", ""))
        unit, currency = (match.group("unit") or "").lower(), match.group("cur")
        shown = match.group(0).strip()
        if unit in RATE_UNITS:
            found.append(Number("rate", value * RATE_UNITS[unit], shown, True, match.start("num")))
            continue
        rupees = value * UNITS.get(unit, 1)
        found.append(Number("amount", rupees, shown, bool(unit or currency or rupees >= 1000), match.start("num")))
    return found


def _amount_name(rupees: Fraction, secrets: Secrets) -> Optional[str]:
    for amount, name in secrets.amounts.items():
        if abs(rupees - amount) <= max(Fraction(amount, 1000), 1):   # '59.28 lakh' style rounding
            return name
    return None


def _rate_name(bps: Fraction, secrets: Secrets) -> Optional[str]:
    for rate, name in secrets.rates.items():
        if abs(bps - rate) <= 5:      # '10%' vs 1000 bps, '4.1%' vs 409 bps
            return name
    return None


def check(text: str, secrets: Secrets) -> FirewallVerdict:
    """Every leak in a supplier-bound text; ok only when there is none."""
    hits: List[Hit] = []
    for address in EMAIL.findall(text):
        domain = address.lower().split("@", 1)[1]
        if address.lower() in secrets.emails or domain in secrets.domains:
            hits.append(Hit("internal_address", address))
    for number in scan_numbers(text, secrets.allowed):
        if number.kind == "rate":
            hits.append(Hit("rate:" + (_rate_name(number.value, secrets) or "unlisted"), number.shown))
        elif number.marked:
            hits.append(Hit("amount:" + (_amount_name(number.value, secrets) or "unlisted"), number.shown))
    for kind, pattern in WORDS:
        for found in pattern.finditer(text):
            hits.append(Hit(kind, found.group(0)))
    lowered = text.lower()
    for name in secrets.names:
        if name.lower() in lowered:
            hits.append(Hit("officer_name", name))
    for note in secrets.notes:
        for sentence in re.split(r"(?<=\.)\s+", note):
            words = sentence.strip().rstrip(".").lower().split()
            if len(words) >= 4 and " ".join(words[:5]) in lowered:
                hits.append(Hit("policy_note", " ".join(words[:5])))
    return FirewallVerdict(not hits, hits)


def secrets_for(scope: Scope) -> Secrets:
    """What must never reach the supplier, from the engine's answer and the room's policies and sign-offs."""
    answer = scope.answer()
    row, ev = answer.to_row(), answer.evidence
    secrets = Secrets()
    agreement, price = row["agreement"] or {}, row["price"] or {}
    for key in ("original", "current"):
        if agreement.get(key) is not None:
            secrets.amounts[agreement[key]] = key
    for key in ("annual", "increase", "year_one"):
        if price.get(key) is not None:
            secrets.amounts.setdefault(price[key], key)
    if price.get("bps") is not None:
        secrets.rates[price["bps"]] = "increase"
    for policy in scope.policies():
        secrets.amounts[policy.year_one_limit] = "year_one_limit"
        secrets.rates[policy.max_bps] = "max_bps"
        note = scope.ws.field("policy", scope.org, policy.id, "note")
        if note:
            secrets.notes.append(note)
    officers = {s.by for s in scope.signoffs()}
    for policy in scope.policies():
        officers.update((policy.vp, policy.finance))
    secrets.names = {scope.ws.name(scope.org, staff) for staff in officers if scope.ws.person(scope.org, staff)}
    for row_ in scope.ws.rows("staff", scope.org):
        email = row_["email"].lower()
        secrets.emails.add(email)
        secrets.domains.add(email.split("@", 1)[1])
    if ev.terms is not None:
        secrets.allowed = frozenset({ev.terms.lot})
    return secrets
