"""One conversation: memory (episodes), the simulated outbox, the ledger, costs, and the emit choke point
(adapted from engine/mira/session.py). Everything Chief says, prompts, traces or proposes passes through emit()."""
from typing import Dict, List, NamedTuple, Optional, Tuple

from renew.costs import Costs
from renew.episodes import Episodes
from renew.ledger import Ledger
from renew.outbox import Outbox
from renew.workspace import Workspace

Viewer = Optional[Tuple[str, str]]


class Emission(NamedTuple):
    kind: str            # prompt | tool_result | trace | trajectory | reply | draft | context
    text: str
    viewer: Viewer = None


class Session:
    """Holds what persists between questions; never writes the input files."""

    def __init__(self, ws: Workspace) -> None:
        self.ws = ws
        self.ledger = Ledger()
        self.outbox = Outbox(self.ledger)
        self.episodes = Episodes(self.ledger)
        self.costs = Costs()
        self.log: List[Emission] = []
        self.stats: Dict[str, int] = {"refused": 0, "firewall_checked": 0, "firewall_blocked": 0,
                                      "verify_failed": 0, "model_drafts_blocked": 0}
        self.seeded: set = set()

    def emit(self, kind: str, text: str, viewer: Viewer = None) -> str:
        """The choke point: record the text, hand it back unchanged."""
        self.log.append(Emission(kind, text, viewer))
        return text

    def emitted_by(self, viewer: Viewer) -> List[Emission]:
        return [e for e in self.log if e.viewer == viewer]
