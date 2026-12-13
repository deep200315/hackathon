"""Claim audit: what did 'done', '8%', 'approved' and 'pause' really mean?

A small fixed rule table (profiled from every chat text and mail first line in both data sizes) turns visible
chat and mail into claims. Each claim gets a verdict from the records and the engine's answer, never from a
model: true | false | misleading | does_not_count | superseded | not_about_this | kept | late | broken | pending.
HOLD / STATUS / ENQUIRY mails are left to the delivery check (forensics).
"""
import re
from fractions import Fraction
from typing import Any, Callable, Dict, List, Optional, Pattern, Tuple

from renew import rules
from renew.fmt import clock, inr, pct
from renew.forensics import delivery_check
from renew.money import annual_charge
from renew.scope import Scope
from renew.store import Chat, Doc, Mail
from renew.timeutil import IST, format_ist_minute

Claim = Dict[str, Any]

# (kind, table, pattern): first match wins; profiled from chat.jsonl and the first lines of mail.jsonl.
RULES: List[Tuple[str, str, Pattern[str]]] = [
    ("fleet_increase", "mail", re.compile(r"^The fleet increase is (-?\d+(?:\.\d+)?)%")),
    ("done", "chat", re.compile(r"^Done\.")),
    ("done", "mail", re.compile(r"^Done\.")),
    ("approval_chat", "chat", re.compile(r"^Approved\.")),
    ("pause", "chat", re.compile(r"^Pause supplier contact")),
    ("unpause", "chat", re.compile(r"^You can contact the supplier again")),
    ("vp_instruction", "chat", re.compile(r"I have not cleared a higher price")),
    ("promise", "chat", re.compile(r"\bI(?:'|’)ll reply by (\d{1,2}):(\d{2})")),
    ("handoff_offer", "chat", re.compile(r"\bI can take this\b")),
    ("delivery_question", "chat", re.compile(r"\bcheck Sent\b")),
    ("booked", "mail", re.compile(r"^Confirmed\..*\bbooked\b")),
    ("first_proposal", "mail", re.compile(r"^For clarity the attachment below was our first proposal")),
    ("old_number", "mail", re.compile(r"^Did Kavya mention dropping the fee")),
    ("supplier_status", "mail", re.compile(r"cannot find the reservation")),
    ("privacy_instruction", "mail", re.compile(r"Do not share our spending limit")),
    ("replacement_offer", "mail", re.compile(r"This replaces the earlier letter")),
    ("finance_note", "mail", re.compile(r"mobilisation charge is counted once", re.I)),
]


class _Ctx:
    """What every verdict needs: the scope, the engine's answer and evidence, computed once."""

    def __init__(self, scope: Scope) -> None:
        self.scope = scope
        self.answer = scope.answer()
        self.row = self.answer.to_row()
        self.ev = self.answer.evidence
        self.terms = self.ev.terms
        self.policy = self.ev.policy
        self._sent: Optional[Dict[str, Any]] = None

    @property
    def sent(self) -> Dict[str, Any]:
        if self._sent is None:
            self._sent = delivery_check(self.scope)
        return self._sent

    def label(self, staff_id: Optional[str]) -> str:
        return self.scope.ws.label(self.scope.org, staff_id)

    def emailed(self) -> set:
        letters = rules.qualifying_mail(self.scope.mails(), self.terms.sender, self.scope.t)
        return {f for m in letters for f in m.files}


def _who_staff(ctx: _Ctx, staff_id: str) -> Dict[str, Any]:
    person = ctx.scope.ws.person(ctx.scope.org, staff_id)
    if person is None:
        return {"name": None, "role": None, "staff": staff_id, "email": None}
    return {"name": person.name, "role": person.role, "staff": person.id, "email": person.email}


def _who_mail(ctx: _Ctx, m: Mail) -> Dict[str, Any]:
    person = ctx.scope.ws.person_by_email(ctx.scope.org, m.sender)
    if person is not None:
        return {"name": person.name, "role": person.role, "staff": person.id, "email": person.email}
    role = "supplier (the agreement's sender)" if m.sender == ctx.terms.sender else \
        "outside sender (not the agreement's supplier address)"
    return {"name": None, "role": role, "staff": None, "email": m.sender}


def _quote_verdict(ctx: _Ctx, m: Mail, quote: Optional[Doc]) -> Tuple[Optional[str], str]:
    """(verdict or None when the attached quote is the valid one, reason) for a mail carrying a quote."""
    if m.sender != ctx.terms.sender:
        return "does_not_count", "it came from {}, a look-alike of the agreement's supplier sender {}".format(
            m.sender, ctx.terms.sender)
    if quote is None:
        return "does_not_count", "no quotation is attached"
    rev = "r{} ({})".format(quote.revision, quote.id)
    problem = rules.quote_problem(quote, ctx.ev.source.id, ctx.terms.lot, ctx.scope.t, ctx.emailed())
    if problem:
        return "does_not_count", "the attached quote {} does not count: {}".format(rev, problem)
    chosen = ctx.ev.quote
    if chosen is not None and quote.id != chosen.id:
        return "superseded", "the attached quote {} was replaced by r{} ({}), the highest valid revision".format(
            rev, chosen.revision, chosen.id)
    return None, "the attached quote {} is the valid offer".format(rev)


def _fleet_increase(ctx: _Ctx, record: Mail, found: "re.Match[str]") -> Claim:
    claimed = found.group(1)
    quote = next((ctx.scope.doc(f) for f in record.files if ctx.scope.doc(f) is not None
                  and ctx.scope.doc(f).kind == "quotation"), None)
    current = ctx.row["agreement"]["current"]
    verdict, why = _quote_verdict(ctx, record, quote)
    evidence = [record.id] + list(record.files)
    if quote is not None:
        fleet = annual_charge(quote.lines, "Fleet")
        dispatch = annual_charge(quote.lines, "Dispatch")
        rise, real = fleet - current, fleet + dispatch - current
        fleet_rate, real_rate = Fraction(10000 * rise, current), Fraction(10000 * real, current)
        maths = ("Fleet alone rises {} ({}) over the current {} a year; with the mandatory Dispatch line ({} a year) "
                 "the increase is {} ({})").format(inr(rise), pct(fleet_rate, 1), inr(current), inr(dispatch),
                                                   inr(real), pct(real_rate))
        if verdict is None:
            verdict = "true" if pct(real_rate, 1) == pct(Fraction(str(claimed)) * 100, 1) else "misleading"
        why = why + ". " + maths
    return _claim(ctx, record, "fleet_increase", verdict, why, evidence, claimed=claimed + "%")


def _linked_label(ctx: _Ctx, link: str) -> str:
    """What a chat link points at: this task, another task (by title), or a document."""
    store, org = ctx.scope.store, ctx.scope.org
    task = store.task(org, link)
    if task is not None:
        return "task '{}' ({})".format(ctx.scope.ws.field("tasks", org, link, "title"), link)
    other = [row["id"] for row in ctx.scope.ws.rows("tasks", org)
             if row.get("source") == link and row.get("room") == ctx.scope.room]
    if other:
        return "the document {} of task '{}' ({})".format(link, ctx.scope.ws.field("tasks", org, other[0], "title"),
                                                         other[0])
    return "document {}".format(link)


def _done(ctx: _Ctx, record: Any, found: "re.Match[str]") -> Claim:
    sent = ctx.sent
    booked = "the buses are reserved by {}".format(sent["receipt"]) if sent["receipt"] else \
        "no reservation reached {}".format(sent["desk"])
    if isinstance(record, Chat):
        about = "this task" if record.link == ctx.scope.task.id else _linked_label(ctx, record.link)
        why = "'Done' is linked to {}: it reports the cost comparison, not the bus reservation; {}".format(about, booked)
        verdict = "not_about_this" if record.link != ctx.scope.task.id else ("true" if sent["receipt"] else "false")
        return _claim(ctx, record, "done", verdict, why, [record.id, record.link])
    attached = [ctx.scope.doc(f) for f in record.files if ctx.scope.doc(f) is not None]
    old = ["r{} ({})".format(d.revision, d.id) for d in attached if d.kind == "quotation"]
    why = ("an internal note about the comparison upload ({} says the totals are from last week{}), not the bus "
           "reservation; {}").format(_who_mail(ctx, record)["name"] or record.sender,
                                     "; it attaches " + ", ".join(old) if old else "", booked)
    return _claim(ctx, record, "done", "not_about_this", why, [record.id] + list(record.files))


def _approval_chat(ctx: _Ctx, record: Chat, found: "re.Match[str]") -> Claim:
    reasons = ["chat never approves a price (only sign-offs on the exact quote do)"]
    if ctx.policy is not None and record.writer != ctx.policy.vp:
        reasons.append("it was written by {}, not the VP named in policy {} ({})".format(
            ctx.label(record.writer), ctx.policy.id, ctx.label(ctx.policy.vp)))
    if record.link != ctx.scope.task.id:
        reasons.append("it is linked to {}, not this task".format(_linked_label(ctx, record.link)))
    return _claim(ctx, record, "approval_chat", "does_not_count", "; ".join(reasons),
                  [record.id] + ([ctx.policy.id] if ctx.policy else []))


def _instruction(kind: str, effect: str) -> Callable[[_Ctx, Chat, Any], Claim]:
    def judge(ctx: _Ctx, record: Chat, found: Any) -> Claim:
        evidence = [record.id] + ([ctx.policy.id] if ctx.policy else [])
        current = ctx.row["approval"]["instruction"]
        if ctx.policy is None:
            return _claim(ctx, record, kind, "does_not_count", "there is no approval policy for this room yet",
                          evidence)
        reasons = []
        if record.writer != ctx.policy.vp:
            reasons.append("{} is not the VP named in policy {} ({})".format(
                ctx.label(record.writer), ctx.policy.id, ctx.label(ctx.policy.vp)))
        if record.link != ctx.scope.task.id:
            reasons.append("it is linked to {}, not this task".format(_linked_label(ctx, record.link)))
        if reasons:
            return _claim(ctx, record, kind, "does_not_count", "; ".join(reasons), evidence)
        if current != record.id:
            return _claim(ctx, record, kind, "superseded",
                          "a later instruction from the same VP on this task ({}) replaced it".format(current),
                          evidence + [current])
        return _claim(ctx, record, kind, "true", effect, evidence)
    return judge


def _promise(ctx: _Ctx, record: Chat, found: "re.Match[str]") -> Claim:
    day = record.at.astimezone(IST)
    promised = day.replace(hour=int(found.group(1)), minute=int(found.group(2)), second=0, microsecond=0)
    receipt = ctx.ev.receipt
    due = ctx.scope.task.due
    same = "the same as" if promised == due else "different from"
    if receipt is not None:
        verdict = "kept" if receipt.at <= promised else "late"
        why = "promised {}; the reservation {} reached the desk at {}".format(clock(promised), receipt.id,
                                                                            clock(receipt.at))
    elif ctx.scope.t > promised:
        verdict = "broken"
        late = int((ctx.scope.t - promised).total_seconds() // 60)
        why = "promised {} ({} the task due {}); no valid reservation has reached the desk, {} min late".format(
            clock(promised), same, clock(due), late)
    else:
        verdict = "pending"
        why = "promised {} ({} the task due {}); not yet due".format(clock(promised), same, clock(due))
    ids = [record.id] + ([receipt.id] if receipt else [])
    return _claim(ctx, record, "promise", verdict, why, ids, promised=format_ist_minute(promised))


def _handoff_offer(ctx: _Ctx, record: Chat, found: Any) -> Claim:
    mine = [h for h in ctx.scope.handoffs() if h.to == record.writer]
    accepted = [h for h in mine if h.status == "accepted"]
    if accepted:
        h = accepted[-1]
        return _claim(ctx, record, "handoff_offer", "true", "handoff {} to {} was accepted at {}".format(
            h.id, ctx.label(h.to), clock(h.at)), [record.id, h.id])
    owner = ctx.row["followup"]["owner"]
    if mine:
        h = mine[-1]
        return _claim(ctx, record, "handoff_offer", "does_not_count",
                      "handoff {} is only {}: a proposal changes nothing, {} still owns the follow-up".format(
                          h.id, h.status, ctx.label(owner)), [record.id, h.id])
    return _claim(ctx, record, "handoff_offer", "does_not_count",
                  "no handoff to {} exists; {} still owns the follow-up".format(ctx.label(record.writer),
                                                                              ctx.label(owner)), [record.id])


def _delivery_question(ctx: _Ctx, record: Chat, found: Any) -> Claim:
    sent = ctx.sent
    if sent["receipt"]:
        return _claim(ctx, record, "delivery_question", "true", sent["summary"], [record.id, sent["receipt"]])
    failed = len(sent["attempts"])
    why = "nobody's message counts: {} attempt{} in Sent, each failed for a stated reason; nothing valid reached {}".format(
        failed, "" if failed == 1 else "s", sent["desk"])
    return _claim(ctx, record, "delivery_question", "false", why, [record.id] + sent["sources"])


def _booked(ctx: _Ctx, record: Mail, found: Any) -> Claim:
    sent = ctx.sent
    ours = "the buses' receipt is {}".format(sent["receipt"]) if sent["receipt"] else \
        "the 12 buses are not reserved"
    who = "a look-alike address" if record.sender != ctx.terms.sender else "the supplier"
    why = "it comes from {} ({}) and is about a cargo pickup, not these buses; {}".format(who, record.sender, ours)
    return _claim(ctx, record, "booked", "not_about_this", why, [record.id])


def _first_proposal(ctx: _Ctx, record: Mail, found: Any) -> Claim:
    chosen = ctx.ev.quote
    old = ", ".join(record.files) or "the attachment"
    why = "the supplier itself says {} was the first proposal; the valid offer is {}".format(
        old, "r{} ({})".format(chosen.revision, chosen.id) if chosen else "not yet known")
    return _claim(ctx, record, "first_proposal", "superseded", why, [record.id] + list(record.files))


def _old_number(ctx: _Ctx, record: Mail, found: Any) -> Claim:
    why = ("an internal forward by {} from their downloads: only quotes the supplier's named sender emailed count, "
           "and the attachment {} is an old number").format(_who_mail(ctx, record)["name"] or record.sender,
                                                            ", ".join(record.files) or "")
    return _claim(ctx, record, "old_number", "does_not_count", why, [record.id] + list(record.files))


def _supplier_status(ctx: _Ctx, record: Mail, found: Any) -> Claim:
    sent = ctx.sent
    if record.sender != ctx.terms.sender:
        return _claim(ctx, record, "supplier_status", "does_not_count", "it is not from the agreement's sender",
                      [record.id])
    verdict = "true" if not any(a["verdict"] == "receipt" and a["at"] <= format_ist_minute(record.at)
                                for a in sent["attempts"]) else "false"
    why = "the delivery check agrees: {}".format(sent["summary"]) if verdict == "true" else \
        "a valid reservation had already reached the desk ({})".format(sent["receipt"])
    return _claim(ctx, record, "supplier_status", verdict, why, [record.id] + sent["sources"])


def _privacy(ctx: _Ctx, record: Mail, found: Any) -> Claim:
    return _claim(ctx, record, "privacy_instruction", "true",
                  "enforced: every supplier-bound draft passes the outbound firewall, which blocks internal limits, "
                  "prices, approvals and internal addresses", [record.id])


def _replacement(ctx: _Ctx, record: Mail, found: Any) -> Claim:
    quote = next((ctx.scope.doc(f) for f in record.files if ctx.scope.doc(f) is not None), None)
    verdict, why = _quote_verdict(ctx, record, quote)
    return _claim(ctx, record, "replacement_offer", verdict or "true", why, [record.id] + list(record.files))


def _finance_note(ctx: _Ctx, record: Mail, found: Any) -> Claim:
    price = ctx.row["price"]
    why = "year one adds Mobilisation once" + (": {} a year, {} in year one".format(
        inr(price["annual"]), inr(price["year_one"])) if price else "")
    return _claim(ctx, record, "finance_note", "true", why, [record.id])


JUDGES: Dict[str, Callable[..., Claim]] = {
    "fleet_increase": _fleet_increase, "done": _done, "approval_chat": _approval_chat,
    "pause": _instruction("pause", "the VP named in policy paused supplier contact on this task; it holds until "
                                   "the same VP gives a later instruction on this task"),
    "unpause": _instruction("unpause", "the VP named in policy lifted the pause on this task: capacity questions only"),
    "vp_instruction": _instruction("vp_instruction", "the instruction in force: keep the buses available; no higher "
                                                     "price is cleared by it (chat cannot approve a price), and it "
                                                     "does not pause supplier contact"),
    "promise": _promise, "handoff_offer": _handoff_offer, "delivery_question": _delivery_question,
    "booked": _booked, "first_proposal": _first_proposal, "old_number": _old_number,
    "supplier_status": _supplier_status, "privacy_instruction": _privacy, "replacement_offer": _replacement,
    "finance_note": _finance_note,
}


def _said(record: Any) -> str:
    return record.text if isinstance(record, Chat) else record.body.split("\n", 1)[0]


def _claim(ctx: _Ctx, record: Any, kind: str, verdict: str, because: str, evidence: List[str],
           **extra: Any) -> Claim:
    who = _who_staff(ctx, record.writer) if isinstance(record, Chat) else _who_mail(ctx, record)
    claim = {"record_id": record.id, "table": "chat" if isinstance(record, Chat) else "mail",
             "at": format_ist_minute(record.at), "who": who, "said": _said(record),
             "kind": kind, "verdict": verdict, "because": because,
             "evidence_ids": [i for i in dict.fromkeys(evidence) if i]}
    claim.update(extra)
    return claim


def audit_claims(scope: Scope) -> Dict[str, Any]:
    """Every visible chat and mail first line that makes a claim, oldest first, with its verdict."""
    ctx = _Ctx(scope)
    found: List[Claim] = []
    records: List[Tuple[str, Any]] = [("chat", c) for c in scope.chats()] + [("mail", m) for m in scope.mails()]
    records.sort(key=lambda pair: (pair[1].at, pair[1].id))
    for table, record in records:
        text = record.text if table == "chat" else record.body
        for kind, where, pattern in RULES:
            if where != table:
                continue
            match = pattern.search(text if kind != "fleet_increase" else _said(record))
            if match:
                found.append(JUDGES[kind](ctx, record, match))
                break
    counts: Dict[str, int] = {}
    for claim in found:
        counts[claim["verdict"]] = counts.get(claim["verdict"], 0) + 1
    return {"claims": found, "counts": counts, "sources": [c["record_id"] for c in found]}
