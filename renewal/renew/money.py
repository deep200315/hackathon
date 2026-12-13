"""Money lines such as 'Fleet | INR 4,00,000 | month': whole rupees, integer and Fraction arithmetic only."""
import re
from fractions import Fraction
from math import floor
from typing import Iterable, List, NamedTuple

_LINE = re.compile(r"^(?P<name>[^|\n]+?) \| INR (?P<amount>[\d,]+) \| (?P<term>month|year|once)$", re.MULTILINE)
_MONTHS = {"month": 12, "year": 1}


class MoneyLine(NamedTuple):
    name: str
    amount: int
    term: str


def parse_lines(text: str) -> List[MoneyLine]:
    """Every 'Name | INR amount | term' line of a document; Indian digit grouping is just commas."""
    return [MoneyLine(m["name"], int(m["amount"].replace(",", "")), m["term"]) for m in _LINE.finditer(text)]


def annual_charge(lines: Iterable[MoneyLine], name: str) -> int:
    """Yearly total of the recurring lines called name: monthly x 12, yearly x 1, once-only lines excluded."""
    return sum(l.amount * _MONTHS[l.term] for l in lines if l.name == name and l.term in _MONTHS)


def once_charge(lines: Iterable[MoneyLine], name: str) -> int:
    """Total of the one-time lines called name."""
    return sum(l.amount for l in lines if l.name == name and l.term == "once")


def rate_exact(increase: int, current: int) -> Fraction:
    """The exact increase rate in basis points: 10,000 x increase / current."""
    return Fraction(10000 * increase, current)


def rate_bps(increase: int, current: int) -> int:
    """Basis points rounded to the nearest integer, halves away from zero."""
    exact = rate_exact(increase, current)
    magnitude = floor(abs(exact) + Fraction(1, 2))
    return magnitude if exact >= 0 else -magnitude
