"""One conversation: everything Chief says or sends passes through emit(), which the leak audit reads."""
from datetime import datetime
from typing import Callable, List, NamedTuple, Optional, Tuple

from mira.audit import Fingerprint, LeakAudit, Rider
from mira.costs import Costs
from mira.memory import Memory, Tombstone
from mira.store import Store

SCRUBBED = "[removed: forgotten note]"


class Emission(NamedTuple):
    """One thing Chief produced for a rider: a prompt, a tool result, a trace line or a reply."""
    kind: str
    text: str
    rider: Rider = None


class Session:
    """Holds the memory, the audit and the cost counters of a conversation (never writes input files)."""

    def __init__(self, store: Store, memory: Optional[Memory] = None) -> None:
        self.store = store
        self.memory = memory if memory is not None else Memory.from_store(store)
        self.audit = LeakAudit()
        self.costs = Costs()
        self.log: List[Emission] = []
        self.on_forget: List[Callable[[LeakAudit], None]] = []

    def emit(self, kind: str, text: str, rider: Rider = None) -> str:
        """The choke point: record the text for the audit and hand it back unchanged."""
        self.log.append(Emission(kind, text, rider))
        return text

    def clean(self, text: str, rider: Rider = None) -> str:
        """The text, or the scrub marker when it would quote a note the rider has forgotten."""
        return SCRUBBED if self.audit.leaks(text, rider) else text

    def forget_note(self, org: str, staff: str, at: datetime) -> Optional[Tombstone]:
        """Simulated forget: tombstone the rider's latest note, guard its text, scrub earlier output."""
        receipt = self.memory.forget_latest((org, staff), at)
        if receipt is not None:
            self._guard(receipt.fingerprint, (org, staff))
        return receipt

    def guard(self, org: str, staff: str, at: datetime) -> None:
        """Guard notes the input data had already forgotten by this moment."""
        for print_ in self.memory.withdrawn_fingerprints((org, staff), at):
            self._guard(print_, (org, staff))

    def _guard(self, print_: Fingerprint, rider: Rider) -> None:
        self.audit.register(print_, rider)
        probe = LeakAudit()
        probe.register(print_)
        self.log = [Emission(e.kind, SCRUBBED, e.rider) if e.rider in (rider, None) and probe.leaks(e.text) else e
                    for e in self.log]
        for hook in self.on_forget:
            hook(self.audit)

    def audit_leaks(self) -> List[Tuple[int, str]]:
        """(index, kind) of every emission that quotes a forgotten note."""
        return [(index, e.kind) for index, e in enumerate(self.log) if self.audit.leaks(e.text, e.rider)]
