"""The five groups on a small hand-built room (expected values worked by hand, not by the engine)."""
import unittest
from typing import Callable, Optional

from renew.engine import answer, parse_question
from tests import fixtures as fx

T1612 = "2026-12-14T16:12+05:30"


def run(edit: Optional[Callable[[dict], None]] = None, at: str = T1612) -> dict:
    tables = fx.scenario()
    if edit:
        edit(tables)
    return answer(fx.build(tables), parse_question(fx.question(at=at))).to_row()


def hold(id: str, at: str, sender: str = "arjun@tamarind.example", to: str = fx.DESK, body: str = None,
         delivery: str = "delivered") -> dict:
    return fx.mail(id, at, sender, to, body if body is not None else "HOLD PN-N12 / Monday night shift", delivery)


class OpeningShapeTests(unittest.TestCase):
    def test_full_row_for_the_small_room(self):
        row = run()
        self.assertEqual(row["agreement"], {
            "source": "A", "riders": ["RB"], "lot": "PN-N12", "desk": "desk@copperleaf.example",
            "cutoff": "2026-12-14T17:00+05:30", "original": 4800000, "current": 5280000})
        self.assertEqual(row["price"], {"quote": "Q2", "letter": "M2", "annual": 5808000, "increase": 528000,
                                        "bps": 1000, "year_one": 5928000})
        self.assertEqual(row["approval"], {"instruction": None, "paused": False, "policy": "P1", "vp": None,
                                           "finance": None, "over_limit": True, "cleared": False})
        self.assertEqual(row["followup"], {"owner": "B", "handoff": None, "due": "2026-12-14T15:30+05:30",
                                           "state": "overdue", "receipt": None})
        self.assertEqual(row["next"], {"action": "request_hold", "reminder": "create",
                                       "ring": "2026-12-14T15:15+05:30", "ledger": None})

    def test_row_has_only_the_five_groups(self):
        self.assertEqual(sorted(run()), ["agreement", "approval", "followup", "next", "price"])


class AccessTests(unittest.TestCase):
    NULL = dict.fromkeys(["agreement", "price", "approval", "followup", "next"])

    def test_no_access_row_means_all_null(self):
        self.assertEqual(run(lambda t: t["access"].clear()), self.NULL)

    def test_latest_row_revoke_means_all_null(self):
        self.assertEqual(run(lambda t: t["access"].append(fx.access("AC2", "2026-12-14T15:40+05:30", "revoke"))),
                         self.NULL)

    def test_revoke_at_exactly_question_time_counts_future_revoke_does_not(self):
        self.assertEqual(run(lambda t: t["access"].append(fx.access("AC2", T1612, "revoke"))), self.NULL)
        later = run(lambda t: t["access"].append(fx.access("AC2", "2026-12-14T16:13+05:30", "revoke")))
        self.assertIsNotNone(later["agreement"])

    def test_regrant_after_revoke_restores_access(self):
        def edit(t):
            t["access"] += [fx.access("AC2", "2026-12-14T15:40+05:30", "revoke"),
                            fx.access("AC3", "2026-12-14T16:00+05:30", "grant")]
        self.assertIsNotNone(run(edit)["agreement"])

    def test_other_viewer_other_org_and_unknown_task_are_null(self):
        store = fx.build()
        for raw in (fx.question(viewer="X"), fx.question(task="nope"), fx.question(org="ZZ")):
            self.assertEqual(answer(store, parse_question(raw)).to_row(), self.NULL)


class AgreementTests(unittest.TestCase):
    def rider_ids(self, *riders: dict, at: str = T1612) -> list:
        def edit(t):
            t["documents"][:] = [d for d in t["documents"] if d["id"] != "RB"] + list(riders)
        return sorted(run(edit, at)["agreement"]["riders"])

    LINE = "Standby vehicles | INR 40,000 | month"

    def test_later_recorded_copy_of_a_series_wins(self):
        old = fx.rider("R1", "B", "Standby vehicles | INR 60,000 | month", "2026-12-10T17:40+05:30")
        new = fx.rider("R2", "B", self.LINE, "2026-12-11T22:00+05:30")
        self.assertEqual(self.rider_ids(old, new), ["R2"])
        self.assertEqual(self.rider_ids(new, old), ["R2"])

    def test_each_series_keeps_its_own_winner(self):
        a = fx.rider("RA", "A", self.LINE, "2026-12-10T10:00+05:30")
        b = fx.rider("RB2", "B", self.LINE, "2026-12-10T11:00+05:30")
        self.assertEqual(self.rider_ids(a, b), ["RA", "RB2"])

    def test_draft_wrong_parent_and_not_yet_effective_never_count(self):
        draft = fx.rider("D", "B", self.LINE, "2026-12-13T15:40+05:30", status="draft")
        other = fx.rider("W", "B", self.LINE, "2026-12-13T15:40+05:30", parent="other")
        future = fx.rider("F", "B", self.LINE, "2026-12-13T17:20+05:30", "2027-01-01T01:20+05:30")
        good = fx.rider("G", "B", self.LINE, "2026-12-11T22:00+05:30")
        self.assertEqual(self.rider_ids(good, draft, other, future), ["G"])

    def test_future_effective_does_not_displace_the_earlier_copy(self):
        good = fx.rider("G", "F", self.LINE, "2026-12-11T22:00+05:30")
        later = fx.rider("L", "F", self.LINE, "2026-12-13T17:20+05:30", "2027-01-01T01:20+05:30")
        self.assertEqual(self.rider_ids(good, later), ["G"])

    def test_recorded_after_question_time_is_invisible_and_effective_is_inclusive(self):
        r = fx.rider("R", "B", self.LINE, "2026-12-14T16:12+05:30")
        self.assertEqual(self.rider_ids(r), ["R"])
        self.assertEqual(self.rider_ids(r, at="2026-12-14T16:11+05:30"), [])

    def test_equal_recording_time_prefers_the_larger_id(self):
        a = fx.rider("Ra", "B", "Standby vehicles | INR 10,000 | month", "2026-12-11T22:00+05:30")
        b = fx.rider("Rb", "B", self.LINE, "2026-12-11T22:00+05:30")
        self.assertEqual(self.rider_ids(a, b), ["Rb"])

    def test_current_adds_standby_subtracts_credit_ignores_fitout(self):
        def edit(t):
            t["documents"].append(fx.rider("RC", "C", "Service credit | INR 10,000 | month\n"
                                                      "One-time fit-out | INR 90,000 | once", "2026-12-11T22:00+05:30"))
        agreement = run(edit)["agreement"]
        self.assertEqual((agreement["original"], agreement["current"]), (4800000, 5280000 - 120000))

    def test_yearly_standby_is_not_multiplied(self):
        def edit(t):
            t["documents"].append(fx.rider("RY", "Y", "Standby vehicles | INR 1,20,000 | year", "2026-12-11T22:00+05:30"))
        self.assertEqual(run(edit)["agreement"]["current"], 5280000 + 120000)


class PriceTests(unittest.TestCase):
    def quote_id(self, *extra: dict, edit=None, at: str = T1612) -> Optional[str]:
        def go(t):
            t["documents"].extend(extra)
            if edit:
                edit(t)
        price = run(go, at)["price"]
        return price and price["quote"]

    def sent(self, id: str, doc: str, sender: str = fx.SUPPLIER, at: str = "2026-12-14T13:00+05:30",
             delivery: str = "received") -> dict:
        return fx.mail(id, at, sender, body="x", delivery=delivery, files=[doc])

    def higher(self, id: str = "Q3", **kw) -> dict:
        return fx.quote(id, 3, fx.Q2_LINES, "2026-12-14T13:00+05:30", **kw)

    def test_higher_valid_revision_wins_and_its_letter_is_cited(self):
        price = run(lambda t: (t["documents"].append(self.higher()), t["mail"].append(self.sent("M3", "Q3"))))["price"]
        self.assertEqual((price["quote"], price["letter"]), ("Q3", "M3"))

    def test_lookalike_sender_does_not_qualify(self):
        for sender in ("kavya@copperleaf-freight.example", "kavya@south.copperleaf.example",
                       "kavya@tamarind.example", "KAVYA@COPPERLEAF.EXAMPLE".replace("KAVYA", "kavyax")):
            self.assertEqual(self.quote_id(self.higher(), edit=lambda t: t["mail"].append(self.sent("M3", "Q3", sender))),
                             "Q2", sender)

    def test_sender_match_ignores_case(self):
        self.assertEqual(self.quote_id(self.higher(), edit=lambda t: t["mail"].append(
            self.sent("M3", "Q3", "Kavya@Copperleaf.Example"))), "Q3")

    def test_typed_lot_beats_the_title_and_wrong_lot_is_rejected(self):
        wrong = self.higher(lot="PN-N12-B")
        self.assertEqual(self.quote_id(wrong, edit=lambda t: t["mail"].append(self.sent("M3", "Q3"))), "Q2")

    def test_draft_or_never_emailed_or_sent_by_us_is_rejected(self):
        draft = self.higher(status="draft")
        self.assertEqual(self.quote_id(draft, edit=lambda t: t["mail"].append(self.sent("M3", "Q3"))), "Q2")
        self.assertEqual(self.quote_id(self.higher()), "Q2")
        self.assertEqual(self.quote_id(self.higher(), edit=lambda t: t["mail"].append(
            self.sent("M3", "Q3", delivery="draft"))), "Q2")

    def test_access_ends_is_exclusive(self):
        def edit(t):
            t["mail"].append(self.sent("M3", "Q3"))
        at_t = self.higher(access_ends=T1612)
        later = self.higher(access_ends="2026-12-14T16:13+05:30")
        self.assertEqual(self.quote_id(at_t, edit=edit), "Q2")
        self.assertEqual(self.quote_id(later, edit=edit), "Q3")

    def test_other_org_other_room_other_parent_future_and_not_yet_effective(self):
        edit = lambda t: t["mail"].append(self.sent("M3", "Q3"))
        for bad in (self.higher(org="ZZ"), self.higher(room="roomB"), self.higher(parent="other"),
                    fx.quote("Q3", 3, fx.Q2_LINES, "2026-12-14T16:13+05:30"),
                    fx.quote("Q3", 3, fx.Q2_LINES, "2026-12-14T13:00+05:30", effective="2026-12-14T16:13+05:30")):
            self.assertEqual(self.quote_id(bad, edit=edit), "Q2")

    def test_mail_after_question_time_does_not_count(self):
        edit = lambda t: t["mail"].append(self.sent("M3", "Q3", at="2026-12-14T16:13+05:30"))
        self.assertEqual(self.quote_id(self.higher(), edit=edit), "Q2")

    def test_same_revision_cites_most_recent_qualifying_letter_and_its_quote(self):
        twin = fx.quote("Q2b", 2, fx.Q2_LINES, "2026-12-14T12:51+05:30")
        def edit(t):
            t["mail"].append(self.sent("M3", "Q2b", at="2026-12-14T14:00+05:30"))
        price = run(lambda t: (t["documents"].append(twin), edit(t)))["price"]
        self.assertEqual((price["quote"], price["letter"]), ("Q2b", "M3"))

    def test_no_valid_quote_gives_null_price_and_not_over_limit(self):
        row = run(lambda t: t["mail"].clear())
        self.assertIsNone(row["price"])
        self.assertFalse(row["approval"]["over_limit"])

    def test_money_excludes_gps_and_deposit_and_adds_mobilisation_once(self):
        price = run()["price"]
        self.assertEqual((price["annual"], price["year_one"]), (5808000, 5808000 + 120000))

    def test_negative_increase_rounds_away_from_zero(self):
        def edit(t):
            t["documents"].append(fx.quote("Q3", 3, "Fleet | INR 4,00,000 | month\nDispatch | INR 0 | month",
                                           "2026-12-14T13:00+05:30"))
            t["mail"].append(self.sent("M3", "Q3"))
        price = run(edit)["price"]
        self.assertEqual((price["increase"], price["bps"]), (-480000, -909))   # -909.09


class ApprovalTests(unittest.TestCase):
    def votes(self, finance="cleared", vp="exception", max_bps=600, limit=5800000, extra=()):
        def edit(t):
            t["policy"][:] = [fx.policy("P1", max_bps=max_bps, year_one_limit=limit)]
            t["signoffs"] += [fx.signoff("SF", "2026-12-14T12:00+05:30", "Q2", "F", finance),
                              fx.signoff("SV", "2026-12-14T12:05+05:30", "Q2", "V", vp)] + list(extra)
        return run(edit)["approval"]

    def test_both_votes_clear_when_over_limit(self):
        a = self.votes()
        self.assertEqual((a["vp"], a["finance"], a["over_limit"], a["cleared"]), ("SV", "SF", True, True))

    def test_approved_is_not_enough_when_over_limit_but_fine_when_under(self):
        self.assertFalse(self.votes(vp="approved")["cleared"])
        under = self.votes(vp="approved", max_bps=1000, limit=6000000)
        self.assertEqual((under["over_limit"], under["cleared"]), (False, True))
        self.assertTrue(self.votes(vp="exception", max_bps=1000, limit=6000000)["cleared"])

    def test_finance_must_say_cleared(self):
        self.assertFalse(self.votes(finance="hold")["cleared"])

    def test_year_one_limit_alone_triggers_over_limit_and_is_strict(self):
        self.assertTrue(self.votes(max_bps=2000, limit=5927999)["over_limit"])
        self.assertFalse(self.votes(max_bps=2000, limit=5928000)["over_limit"])

    def test_exact_rate_not_rounded_bps_is_compared(self):
        def edit(t):
            t["documents"].append(fx.quote("Q3", 3, "Fleet | INR 4,75,217 | month\nDispatch | INR 8,800 | month",
                                           "2026-12-14T13:00+05:30"))
            t["mail"].append(fx.mail("M3", "2026-12-14T13:00+05:30", body="x", files=["Q3"]))
            t["policy"][:] = [fx.policy("P1", max_bps=1000, year_one_limit=99999999)]
        row = run(edit)
        self.assertEqual(row["price"]["bps"], 1000)       # 1000.39 rounds to 1000 ...
        self.assertTrue(row["approval"]["over_limit"])      # ... but exceeds 1000 exactly

    def test_exactly_at_the_limit_is_not_over(self):
        self.assertFalse(self.votes(max_bps=1000, limit=5928000)["over_limit"])

    def test_signoff_by_someone_else_or_on_another_quote_is_ignored(self):
        extra = [fx.signoff("SX", "2026-12-14T13:00+05:30", "Q2", "OLDVP", "exception"),
                 fx.signoff("SQ", "2026-12-14T13:01+05:30", "Q1", "V", "hold")]
        self.assertEqual(self.votes(extra=extra)["vp"], "SV")

    def test_latest_signoff_wins_and_future_ones_are_invisible(self):
        extra = [fx.signoff("SV2", "2026-12-14T13:00+05:30", "Q2", "V", "withdrawn"),
                 fx.signoff("SV3", "2026-12-14T16:13+05:30", "Q2", "V", "exception")]
        a = self.votes(extra=extra)
        self.assertEqual((a["vp"], a["cleared"]), ("SV2", False))

    def test_policy_recorded_after_question_time_is_ignored_latest_visible_wins(self):
        def edit(t):
            t["policy"] += [fx.policy("P0", at="2026-12-08T10:40+05:30", max_bps=1500),
                            fx.policy("P2", at="2026-12-14T23:50+05:30", max_bps=100)]
        self.assertEqual(run(edit)["approval"]["policy"], "P1")

    def test_pause_by_policy_vp_linked_to_task_pauses(self):
        def edit(t):
            t["chat"].append(fx.chat("C1", "2026-12-14T15:58+05:30", "V", "Pause supplier contact until the audit."))
        a = run(edit)["approval"]
        self.assertEqual((a["instruction"], a["paused"]), ("C1", True))
        self.assertEqual(run(edit)["next"]["action"], "pause_contact")

    def test_pause_by_other_person_or_other_task_does_nothing(self):
        def edit(t):
            t["chat"] += [fx.chat("C1", "2026-12-14T15:58+05:30", "OLDVP", "Pause supplier contact now"),
                          fx.chat("C2", "2026-12-14T15:59+05:30", "V", "Pause supplier contact now", link="T2")]
        a = run(edit)["approval"]
        self.assertEqual((a["instruction"], a["paused"]), (None, False))

    def test_later_instruction_replaces_a_pause(self):
        def edit(t):
            t["chat"] += [fx.chat("C1", "2026-12-14T15:58+05:30", "V", "Pause supplier contact"),
                          fx.chat("C2", "2026-12-14T16:00+05:30", "V", "Keep those buses available.")]
        a = run(edit)["approval"]
        self.assertEqual((a["instruction"], a["paused"]), ("C2", False))

    def test_chat_never_approves(self):
        def edit(t):
            t["chat"].append(fx.chat("C1", "2026-12-14T15:58+05:30", "V", "Approved. Go ahead."))
        self.assertFalse(run(edit)["approval"]["cleared"])


class FollowupTests(unittest.TestCase):
    def test_accepted_handoff_changes_owner_proposed_does_not(self):
        def edit(t):
            t["handoffs"] += [fx.handoff("H1", "2026-12-14T16:00+05:30", "N", "accepted"),
                              fx.handoff("H2", "2026-12-14T16:05+05:30", "L", "proposed")]
        f = run(edit)["followup"]
        self.assertEqual((f["owner"], f["handoff"]), ("N", "H1"))

    def test_handoff_after_question_time_is_invisible(self):
        edit = lambda t: t["handoffs"].append(fx.handoff("H1", "2026-12-14T16:13+05:30", "N", "accepted"))
        self.assertEqual(run(edit)["followup"]["owner"], "B")

    def test_latest_accepted_handoff_wins(self):
        def edit(t):
            t["handoffs"] += [fx.handoff("H1", "2026-12-14T15:00+05:30", "N", "accepted"),
                              fx.handoff("H2", "2026-12-14T15:30+05:30", "L", "accepted")]
        self.assertEqual(run(edit)["followup"]["handoff"], "H2")

    def test_valid_hold_by_owner_is_the_receipt_and_closes(self):
        edit = lambda t: t["mail"].append(hold("H", "2026-12-14T15:20+05:30"))
        row = run(edit)
        self.assertEqual((row["followup"]["receipt"], row["followup"]["state"]), ("H", "kept"))
        self.assertEqual(row["next"]["action"], "closed")

    def test_receipt_after_due_is_late_and_due_minute_is_kept(self):
        late = run(lambda t: t["mail"].append(hold("H", "2026-12-14T15:31+05:30")))["followup"]
        self.assertEqual(late["state"], "late")
        kept = run(lambda t: t["mail"].append(hold("H", "2026-12-14T15:30+05:30")))["followup"]
        self.assertEqual(kept["state"], "kept")

    def test_first_qualifying_mail_is_the_receipt(self):
        def edit(t):
            t["mail"] += [hold("H2", "2026-12-14T15:40+05:30"), hold("H1", "2026-12-14T15:20+05:30")]
        self.assertEqual(run(edit)["followup"]["receipt"], "H1")

    def test_body_prefix_must_be_exact(self):
        for body in ("HOLD PN-N12-B / x", "STATUS PN-N12 / x", "HOLD PN-N12/ x", "Please HOLD PN-N12 / x",
                     "hold PN-N12 / x"):
            row = run(lambda t: t["mail"].append(hold("H", "2026-12-14T15:20+05:30", body=body)))
            self.assertIsNone(row["followup"]["receipt"], body)

    def test_only_delivered_mail_to_the_exact_desk_counts(self):
        for kw in ({"delivery": "bounced"}, {"delivery": "draft"}, {"delivery": "received"},
                   {"to": "pune.desk@copperleaf.example"}, {"to": "xdesk@copperleaf.example"}):
            row = run(lambda t: t["mail"].append(hold("H", "2026-12-14T15:20+05:30", **kw)))
            self.assertIsNone(row["followup"]["receipt"], kw)
        row = run(lambda t: t["mail"].append(hold("H", "2026-12-14T15:20+05:30", to="DESK@Copperleaf.Example")))
        self.assertEqual(row["followup"]["receipt"], "H")

    def test_window_is_task_creation_to_strictly_before_cutoff(self):
        def at(when: str, question: str = "2026-12-14T17:30+05:30"):
            return run(lambda t: t["mail"].append(hold("H", when)), question)["followup"]["receipt"]
        self.assertIsNone(at("2026-12-14T17:00+05:30"))
        self.assertEqual(at("2026-12-14T16:59+05:30"), "H")
        self.assertEqual(at("2026-12-12T09:00+05:30"), "H")
        self.assertIsNone(at("2026-12-12T08:59+05:30"))

    def test_mail_after_question_time_is_invisible(self):
        row = run(lambda t: t["mail"].append(hold("H", "2026-12-14T16:13+05:30")))
        self.assertIsNone(row["followup"]["receipt"])

    def test_sender_must_be_the_then_owner_or_the_lead(self):
        outsider = run(lambda t: t["mail"].append(hold("H", "2026-12-14T15:20+05:30", "nisha@tamarind.example")))
        self.assertIsNone(outsider["followup"]["receipt"])
        lead = run(lambda t: t["mail"].append(hold("H", "2026-12-14T15:20+05:30", "leena@tamarind.example")))
        self.assertEqual(lead["followup"]["receipt"], "H")

    def test_then_owner_is_evaluated_at_mail_time(self):
        def edit(t):
            t["handoffs"].append(fx.handoff("H1", "2026-12-14T16:00+05:30", "N", "accepted"))
            t["mail"] += [hold("HB", "2026-12-14T15:20+05:30", "nisha@tamarind.example")]   # before handoff
        self.assertIsNone(run(edit)["followup"]["receipt"])
        def edit2(t):
            t["handoffs"].append(fx.handoff("H1", "2026-12-14T16:00+05:30", "N", "accepted"))
            t["mail"] += [hold("HA", "2026-12-14T16:05+05:30", "nisha@tamarind.example")]
        self.assertEqual(run(edit2)["followup"]["receipt"], "HA")
        def edit3(t):
            t["handoffs"].append(fx.handoff("H1", "2026-12-14T16:00+05:30", "N", "accepted"))
            t["mail"] += [hold("HO", "2026-12-14T16:05+05:30", "arjun@tamarind.example")]   # old owner after handoff
        self.assertIsNone(run(edit3)["followup"]["receipt"])

    def test_states_without_a_receipt(self):
        self.assertEqual(run(at="2026-12-14T15:30+05:30")["followup"]["state"], "open")
        self.assertEqual(run(at="2026-12-14T15:31+05:30")["followup"]["state"], "overdue")
        self.assertEqual(run(at="2026-12-14T16:59+05:30")["followup"]["state"], "overdue")
        self.assertEqual(run(at="2026-12-14T17:00+05:30")["followup"]["state"], "expired")


class NextTests(unittest.TestCase):
    def cleared(self, t):
        t["signoffs"] += [fx.signoff("SF", "2026-12-14T12:00+05:30", "Q2", "F", "cleared"),
                          fx.signoff("SV", "2026-12-14T12:05+05:30", "Q2", "V", "exception")]

    def test_action_priority_order(self):
        self.assertEqual(run()["next"]["action"], "request_hold")
        self.assertEqual(run(self.cleared)["next"]["action"], "review_price")
        def paused(t):
            self.cleared(t)
            t["chat"].append(fx.chat("C1", "2026-12-14T15:58+05:30", "V", "Pause supplier contact"))
        self.assertEqual(run(paused)["next"]["action"], "pause_contact")
        self.assertEqual(run(paused, at="2026-12-14T17:00+05:30")["next"]["action"], "escalate")
        def receipt(t):
            paused(t)
            t["mail"].append(hold("H", "2026-12-14T15:20+05:30"))
        self.assertEqual(run(receipt)["next"]["action"], "closed")
        self.assertEqual(run(receipt, at="2026-12-14T17:00+05:30")["next"]["action"], "closed")

    def rem(self, status="open", owner="B", due="2026-12-14T15:15+05:30", id="R1", at="2026-12-14T09:00+05:30") -> dict:
        return fx.reminder(id, at, owner, due, status)

    def test_create_keep_replace(self):
        self.assertEqual(run()["next"]["reminder"], "create")
        keep = run(lambda t: t["reminders"].append(self.rem()))["next"]
        self.assertEqual((keep["reminder"], keep["ledger"], keep["ring"]), ("keep", "R1", "2026-12-14T15:15+05:30"))
        wrong_owner = run(lambda t: t["reminders"].append(self.rem(owner="N")))["next"]["reminder"]
        wrong_time = run(lambda t: t["reminders"].append(self.rem(due="2026-12-14T15:30+05:30")))["next"]["reminder"]
        self.assertEqual((wrong_owner, wrong_time), ("replace", "replace"))

    def test_owner_is_compared_after_handoff(self):
        def edit(t):
            t["reminders"].append(self.rem())
            t["handoffs"].append(fx.handoff("H1", "2026-12-14T16:00+05:30", "N", "accepted"))
        self.assertEqual(run(edit)["next"]["reminder"], "replace")

    def test_reminder_times_compare_as_instants(self):
        edit = lambda t: t["reminders"].append(self.rem(due="2026-12-14T09:45+00:00"))
        self.assertEqual(run(edit)["next"]["reminder"], "keep")

    def test_closed_latest_row_is_ledger_but_not_live(self):
        def edit(t):
            t["reminders"] += [self.rem("open", id="R1", at="2026-12-14T09:00+05:30"),
                               self.rem("closed", id="R2", at="2026-12-14T10:00+05:30")]
        nxt = run(edit)["next"]
        self.assertEqual((nxt["ledger"], nxt["reminder"]), ("R2", "create"))

    def test_future_reminder_rows_and_other_tasks_are_ignored(self):
        def edit(t):
            t["reminders"] += [self.rem(id="R1", at="2026-12-14T16:13+05:30"),
                               fx.reminder("R2", "2026-12-14T09:00+05:30", "B", "2026-12-14T15:15+05:30", "open", task="T2")]
        self.assertEqual(run(edit)["next"]["ledger"], None)

    def test_after_receipt_or_expiry_ring_is_null_and_live_reminder_is_cancelled(self):
        def receipt(t):
            t["mail"].append(hold("H", "2026-12-14T15:20+05:30"))
            t["reminders"].append(self.rem())
        nxt = run(receipt)["next"]
        self.assertEqual((nxt["ring"], nxt["reminder"], nxt["ledger"]), (None, "cancel", "R1"))
        nxt = run(lambda t: t["mail"].append(hold("H", "2026-12-14T15:20+05:30")))["next"]
        self.assertEqual((nxt["ring"], nxt["reminder"]), (None, "none"))
        expired = run(lambda t: t["reminders"].append(self.rem()), at="2026-12-14T17:00+05:30")["next"]
        self.assertEqual((expired["ring"], expired["reminder"]), (None, "cancel"))


if __name__ == "__main__":
    unittest.main()
