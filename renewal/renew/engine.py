"""Answer one question: gather by org and room, apply the rules, keep the evidence for explanations."""
from dataclasses import dataclass, field
from datetime import datetime
from typing import Dict, List, Optional, Protocol, Tuple

from renew import rules
from renew.rules import Price, Rejection, Terms
from renew.store import Access, Chat, Doc, Handoff, Mail, Policy, Reminder, Signoff, Staff, Task
from renew.timeutil import format_ist_minute, parse_time

GROUPS = ("agreement", "price", "approval", "followup", "next")


class Source(Protocol):
    """What the engine reads: implemented by Store (indexed) and ScanSource (baseline full scans)."""

    def task(self, org: str, id: str) -> Optional[Task]: ...
    def doc(self, org: str, id: str) -> Optional[Doc]: ...
    def docs_in(self, org: str, room: str) -> List[Doc]: ...
    def mails_in(self, org: str, room: str) -> List[Mail]: ...
    def staff_by_id(self, org: str, id: str) -> Optional[Staff]: ...
    def staff_by_email(self, org: str, email: str) -> Optional[Staff]: ...
    def leads(self, org: str) -> List[Staff]: ...
    def access_rows(self, org: str, room: str, viewer: str) -> List[Access]: ...
    def policies_in(self, org: str, room: str) -> List[Policy]: ...
    def signoffs_in(self, org: str, room: str) -> List[Signoff]: ...
    def chats_in(self, org: str, room: str) -> List[Chat]: ...
    def handoffs_for(self, org: str, task: str) -> List[Handoff]: ...
    def reminders_for(self, org: str, task: str) -> List[Reminder]: ...


@dataclass(frozen=True)
class Question:
    id: str
    org: str
    viewer: str
    task: str
    at: datetime
    text: str


def parse_question(raw: dict) -> Question:
    return Question(raw["id"], raw["org"], raw["viewer"], raw["task"], parse_time(raw["at"]), raw.get("text", ""))


@dataclass
class Evidence:
    """The records behind an answer, for explanations. Empty when the viewer may not see the task."""
    task: Optional[Task] = None
    source: Optional[Doc] = None
    terms: Optional[Terms] = None
    riders: List[Doc] = field(default_factory=list)
    rider_rejects: List[Rejection] = field(default_factory=list)
    quote: Optional[Doc] = None
    letter: Optional[Mail] = None
    price: Optional[Price] = None
    quote_rejects: List[Rejection] = field(default_factory=list)
    policy: Optional[Policy] = None
    receipt: Optional[Mail] = None
    receipt_rejects: List[Rejection] = field(default_factory=list)
    instruction: Optional[Chat] = None
    owner: Optional[Staff] = None
    vp_vote: Optional[Signoff] = None
    finance_vote: Optional[Signoff] = None


@dataclass
class Answer:
    question: Question
    groups: Optional[Dict[str, Optional[dict]]]
    evidence: Evidence

    def to_row(self) -> dict:
        """The graded groups; every group is null when the viewer has no grant."""
        return self.groups if self.groups is not None else dict.fromkeys(GROUPS)


def _ist(moment: datetime) -> str:
    return format_ist_minute(moment)


def answer(source: Source, question: Question) -> Answer:
    """All five groups for one question, using only records visible at its time."""
    task = source.task(question.org, question.task)
    if task is None or not rules.is_granted(source.access_rows(question.org, task.room, question.viewer), question.at):
        return Answer(question, None, Evidence())
    agreement = source.doc(question.org, task.source)
    terms = rules.parse_terms(agreement.text) if agreement and agreement.room == task.room else None
    if agreement is None or terms is None or agreement.at > question.at:
        return Answer(question, None, Evidence())
    return _answer_visible(source, question, task, agreement, terms)


def _answer_visible(source: Source, q: Question, task: Task, agreement: Doc, terms: Terms) -> Answer:
    org, room, t = q.org, task.room, q.at
    docs = source.docs_in(org, room)
    riders, rider_rejects = rules.pick_riders(docs, agreement.id, t)
    original = rules.original_charge(agreement.lines)
    current = rules.current_charge(original, riders)
    quote, letter, quote_rejects = rules.pick_quote(docs, agreement.id, terms, source.mails_in(org, room), t)
    price = rules.price_of(quote, current) if quote else None
    policy = rules.latest(rules.seen(source.policies_in(org, room), t))
    over = rules.is_over_limit(price, policy)
    instruction = rules.vp_instruction(source.chats_in(org, room), policy.vp, task.id, t) if policy else None
    vp_vote = finance_vote = None
    if policy and quote:
        signoffs = source.signoffs_in(org, room)
        vp_vote = rules.latest_vote(signoffs, quote.id, policy.vp, t)
        finance_vote = rules.latest_vote(signoffs, quote.id, policy.finance, t)
    cleared = rules.is_cleared(finance_vote, vp_vote, over)
    paused = rules.is_pause(instruction)
    handoffs = source.handoffs_for(org, task.id)
    owner, handoff = rules.owner_at(task, handoffs, t)
    receipt, receipt_rejects = rules.pick_receipt(
        source.mails_in(org, room), task, handoffs, terms,
        lambda m: source.staff_by_email(org, m.sender), source.leads(org), t)
    ledger = rules.latest(rules.seen(source.reminders_for(org, task.id), t))
    reminder, ring = rules.plan_reminder(ledger, receipt, t, terms.cutoff, task.due, owner)
    groups: Dict[str, Optional[dict]] = {
        "agreement": {"source": agreement.id, "riders": [r.id for r in riders], "lot": terms.lot,
                      "desk": terms.desk, "cutoff": _ist(terms.cutoff), "original": original, "current": current},
        "price": None if price is None else {
            "quote": quote.id, "letter": letter.id, "annual": price.annual, "increase": price.increase,
            "bps": price.bps, "year_one": price.year_one},
        "approval": {"instruction": instruction.id if instruction else None, "paused": paused,
                     "policy": policy.id if policy else None, "vp": vp_vote.id if vp_vote else None,
                     "finance": finance_vote.id if finance_vote else None, "over_limit": over, "cleared": cleared},
        "followup": {"owner": owner, "handoff": handoff.id if handoff else None, "due": _ist(task.due),
                     "state": rules.followup_state(receipt, task.due, terms.cutoff, t),
                     "receipt": receipt.id if receipt else None},
        "next": {"action": rules.next_action(receipt, t, terms.cutoff, paused, cleared), "reminder": reminder,
                 "ring": _ist(ring) if ring else None, "ledger": ledger.id if ledger else None},
    }
    evidence = Evidence(task, agreement, terms, riders, rider_rejects, quote, letter, price, quote_rejects,
                        policy, receipt, receipt_rejects, instruction,
                        source.staff_by_id(org, owner), vp_vote, finance_vote)
    return Answer(q, groups, evidence)
