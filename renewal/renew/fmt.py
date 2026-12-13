"""Formatting for people: rupees with Indian digit grouping, basis points as percent, India clock times."""
from datetime import datetime
from fractions import Fraction
from typing import Optional, Union

from renew.timeutil import format_ist_minute


def inr(rupees: int) -> str:
    """INR 52,80,000 (Indian grouping: last three digits, then pairs)."""
    sign, digits = ("-" if rupees < 0 else ""), str(abs(int(rupees)))
    head, tail = digits[:-3], digits[-3:]
    groups = []
    while len(head) > 2:
        groups.insert(0, head[-2:])
        head = head[:-2]
    if head:
        groups.insert(0, head)
    return "INR {}{}".format(sign, ",".join(groups + [tail]))


def pct(bps: Union[int, Fraction], places: int = 2) -> str:
    """Basis points as a percent: 1000 -> '10.00%', 409 -> '4.09%'."""
    value = Fraction(bps) / 100
    sign = "-" if value < 0 else ""
    scaled = abs(value) * (10 ** places)
    rounded = int(scaled + Fraction(1, 2))
    whole, frac = divmod(rounded, 10 ** places)
    return "{}{}.{:0{}d}%".format(sign, whole, frac, places) if places else "{}{}%".format(sign, whole)


def clock(moment: Optional[datetime]) -> str:
    """HH:MM in India time ('' for None)."""
    return "" if moment is None else format_ist_minute(moment)[11:16]


def clock_of(iso: Optional[str]) -> str:
    """HH:MM of an engine time string such as 2026-12-14T15:30+05:30."""
    return "" if not iso else iso[11:16]
