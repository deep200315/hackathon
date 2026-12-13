"""Leak audit for forgotten text: fingerprints only, so the audit never holds the text it guards."""
import hashlib
import re
from collections import defaultdict
from typing import DefaultDict, List, NamedTuple, Optional, Set, Tuple

_NOT_WORD = re.compile(r"[^\w]+")
Rider = Optional[Tuple[str, str]]   # (org, staff) of the rider an emission was for


class Fingerprint(NamedTuple):
    """How many words a forgotten text had, and the sha256 of its normalised words."""
    words: int
    digest: str


def normalise_words(text: str) -> List[str]:
    """Case-fold, turn punctuation into spaces, and split into words."""
    return _NOT_WORD.sub(" ", text.casefold().replace("_", " ")).split()


def _digest(words: List[str]) -> str:
    return hashlib.sha256(" ".join(words).encode("utf-8")).hexdigest()


def fingerprint(text: str) -> Fingerprint:
    """Fingerprint of a text as the audit sees it (normalised, words joined by single spaces)."""
    words = normalise_words(text)
    return Fingerprint(len(words), _digest(words))


class LeakAudit:
    """Detects registered texts, even quoted inside longer sentences, by hashing word windows.

    A fingerprint belongs to the rider who forgot the text: the same words in another rider's own note
    are not a leak. A text with no rider is checked against every rider's fingerprints, and a fingerprint
    with no rider guards every rider.
    """

    def __init__(self) -> None:
        self._digests: DefaultDict[Rider, DefaultDict[int, Set[str]]] = defaultdict(lambda: defaultdict(set))

    @property
    def size(self) -> int:
        """Number of distinct (rider, fingerprint) pairs registered."""
        return sum(len(digests) for groups in self._digests.values() for digests in groups.values())

    def register(self, print_: Fingerprint, rider: Rider = None) -> None:
        """Start guarding a text. Empty texts are ignored (they would match everything)."""
        if print_.words > 0:
            self._digests[rider][print_.words].add(print_.digest)

    def leaks(self, text: str, rider: Rider = None) -> bool:
        """True when any window of consecutive words in the text matches a fingerprint that applies."""
        words = normalise_words(text)
        groups = (list(self._digests.values()) if rider is None
                  else [self._digests.get(rider, {}), self._digests.get(None, {})])
        return any(_digest(words[start:start + count]) in digests
                   for group in groups for count, digests in group.items()
                   for start in range(len(words) - count + 1))
