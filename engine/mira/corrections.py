"""Corrections and updates: compare what Chief told a rider with what the engine says now.

Everything here is derived from facts the engine's own pick_* rules already chose; no model is involved
and no note text is ever read. A notice names the record that changed the answer.
"""
from typing import Any, Callable, Optional, Sequence, Tuple

from mira.episodes import Claim, Episode, Notice
from mira.timeutil import format_ist_minute

Lookup = Callable[[str], Any]   # record id -> Fact (or None)
_POSTED = {"sheet": "posted", "marshal": "posted", "ticket": "received", "note": "started"}
_CHANGED = {"sheet": "new transport sheet", "marshal": "marshal confirmation", "ticket": "new pass",
            "note": "note changed"}
_ENDED = {"sheet": ("expired", "transport sheet ended"), "marshal": ("expired", "marshal confirmation ended"),
          "note": ("withdrawn", "note withdrawn")}   # (verb in 'because', label in the sentence)


def _clock(moment: Any) -> str:
    return format_ist_minute(moment)[11:16]


def _unchanged(episode: Episode, now: Claim, now_ids: Tuple[str, ...]) -> bool:
    """A gate claim only changes with the gate or route; a note claim also changes with which note it was."""
    return now == episode.claim and (episode.claim.family == "gate" or episode.depends_on == now_ids)


def _cause(was_ids: Sequence[str], now_ids: Sequence[str], lookup: Lookup) -> Tuple[Any, bool]:
    """The record that changed the answer: the newest new one, else the latest one that ended. (fact, is_new)"""
    new = [lookup(i) for i in now_ids if i not in was_ids]
    new = [fact for fact in new if fact is not None]
    if new:
        return max(new, key=lambda f: (f.known_at, f.id)), True
    ended = [lookup(i) for i in was_ids if i not in now_ids]
    ended = [fact for fact in ended if fact is not None and fact.valid_to is not None]
    return (max(ended, key=lambda f: (f.valid_to, f.id)), False) if ended else (None, False)


def _name(fact: Any) -> str:
    if fact.kind in ("sheet", "marshal"):
        return "{} rev {}".format(fact.kind, fact.value["revision"])
    return "pass {}".format(fact.value["pass_no"]) if fact.kind == "ticket" else fact.kind


def _because(fact: Any, is_new: bool) -> Tuple[str, str, str]:
    """(because, label, clock) for the changing record: when it arrived, or when it ended."""
    if is_new:
        clock = _clock(fact.known_at)
        return "{} {} {}".format(_name(fact), _POSTED[fact.kind], clock), _CHANGED[fact.kind], clock
    clock = _clock(fact.valid_to)
    verb, label = _ENDED[fact.kind]
    return "{} {} {}".format(_name(fact), verb, clock), label, clock


def _was_now(episode: Episode, now: Claim) -> Tuple[str, str]:
    asked = _clock(episode.asked_at)
    claim = episode.claim
    if claim.kind == "gate":
        now_text = "Gate {}".format(now.gate) if now.kind == "gate" else "not confirmed"
        return "Gate {} at {}".format(claim.gate, asked), now_text
    if claim.kind == "no_gate":
        return "not confirmed at " + asked, "Gate {}".format(now.gate)
    if claim.kind == "note":
        return "your note at " + asked, "your note" if now.kind == "note" else "no note"
    return "no note at " + asked, "a note"


def _sentence(episode: Episode, now: Claim, label: str, clock: str) -> str:
    if episode.claim.kind == "no_gate":
        return "Update: Gate {} is now confirmed.".format(now.gate)
    if episode.claim.kind == "no_note":
        return "Update: you have a note now."
    told = "Gate {}".format(episode.claim.gate) if episode.claim.kind == "gate" else "your note"
    verb = "told you" if episode.claim.kind == "gate" else "showed you"
    return "Heads up: at {} I {} {}. That changed at {} ({}).".format(_clock(episode.asked_at), verb, told, clock, label)


def notice_for(episode: Episode, now: Claim, now_ids: Tuple[str, ...], lookup: Lookup) -> Optional[Notice]:
    """The notice owed to the rider for this episode, or None when what they were told still holds."""
    if _unchanged(episode, now, now_ids):
        return None
    fact, is_new = _cause(episode.depends_on, now_ids, lookup)
    if fact is None:
        return None
    because, label, clock = _because(fact, is_new)
    was, now_text = _was_now(episode, now)
    kind = "update" if episode.claim.kind in ("no_gate", "no_note") else "correction"
    return Notice(kind, episode.id, was, now_text, because, fact.id, _sentence(episode, now, label, clock))
