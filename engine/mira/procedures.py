"""How Chief decides, by name: the router and verifier rules, listed read-only for the UI. Nothing is learned."""
from typing import Dict, List

PROCEDURES: List[Dict[str, str]] = [
    {"name": "route:forget", "kind": "router", "description": "A request to forget or delete a note goes to the rule path."},
    {"name": "route:receipt", "kind": "router", "description": "A request for a deletion receipt goes to the rule path."},
    {"name": "route:why", "kind": "router", "description": "A question about why the gate changed is answered from the supersession chain."},
    {"name": "route:note", "kind": "router", "description": "A question about your note or reminder goes to the rule path."},
    {"name": "route:gate", "kind": "router", "description": "Gate, boarding and where-to-go questions go to the rule path."},
    {"name": "route:other", "kind": "router", "description": "Anything else goes to the model path, or to a safe reply when there is no model."},
    {"name": "verify:gate", "kind": "verifier", "description": "A named gate must equal the one gate the sheet and the marshal agree on."},
    {"name": "verify:sources", "kind": "verifier", "description": "Every cited record id must be one the engine used and a tool returned."},
    {"name": "verify:privacy", "kind": "verifier", "description": "No forgotten note text, other rider's key or unseen record may appear."},
    {"name": "correct:self", "kind": "memory", "description": "When a fact Chief relied on changes, the next reply opens with a correction or update."},
]
