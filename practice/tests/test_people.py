import unittest

from tracks import people


def row(uid, name, route="R017", org="TW", role="rider", state="member", active=True):
    return {"org": org, "id": uid, "name": name, "route": route, "role": role,
            "state": state, "active": active}


DIRECTORY = [
    row("U1", "Priya Rao", role="marshal"),
    row("U2", "Priya Rao", role="coordinator"),
    row("U3", "Priya Rao", role="marshal", active=False),
    row("U4", "Priya Rao", role="marshal", state="invite"),
    row("U5", "Priya Rao", role="marshal", org="ZZ"),
    row("U6", "Priya Rao", role="marshal", state="orphan"),
    row("U7", "Priya Rao", role="marshal", route="R018"),
    row("U8", "Hamid Varghese", role="rider"),
    row("U9", "Meera Das", role="rider"),
    row("U10", "Meera Das", role="rider", active=False),
]


def query(name, role=None, caller="U8", org="TW", route="R017"):
    return {"q": "q", "org": org, "caller": caller, "name": name, "route": route, "role": role}


class PeopleTest(unittest.TestCase):
    def answers(self, q):
        """Index path and scan-everything baseline must agree; return the shared answer."""
        indexed = people.answer(people.build_index(DIRECTORY), q)
        scanned = people.baseline_answer(DIRECTORY, q)
        self.assertEqual(indexed, scanned)
        return indexed

    def test_two_eligible_people_ask(self):
        self.assertEqual(self.answers(query("Priya Rao")), {"q": "q", "action": "ask", "user": None})

    def test_role_narrows_to_single_match_despite_inactive_namesake(self):
        self.assertEqual(self.answers(query("Priya Rao", "marshal")),
                         {"q": "q", "action": "match", "user": "U1"})

    def test_case_and_spacing_are_normalised(self):
        self.assertEqual(self.answers(query("  PRIYA   rao ", "coordinator"))["user"], "U2")

    def test_partial_name_never_qualifies(self):
        self.assertEqual(self.answers(query("Hamid Varghes."))["action"], "none")
        self.assertEqual(self.answers(query("Priya"))["action"], "none")

    def test_other_org_is_isolated(self):
        self.assertEqual(self.answers(query("Priya Rao", org="ZZ"))["user"], "U5")
        self.assertEqual(self.answers(query("Hamid Varghese", org="ZZ"))["action"], "none")

    def test_invite_and_orphan_are_not_members(self):
        self.assertEqual(self.answers(query("Priya Rao", "marshal", org="TW"))["user"], "U1")
        self.assertEqual(self.answers(query("Priya Rao", "rider"))["action"], "none")

    def test_other_route_is_excluded(self):
        self.assertEqual(self.answers(query("Priya Rao", route="R018", caller="U7"))["user"], "U7")
        self.assertEqual(self.answers(query("Hamid Varghese", route="R018"))["action"], "none")

    def test_orphan_with_missing_name_is_tolerated(self):
        rows = DIRECTORY + [row("U11", None, state="orphan")]
        self.assertEqual(people.answer(people.build_index(rows), query("Priya Rao", "marshal"))["user"], "U1")
        self.assertEqual(people.baseline_answer(rows, query("Priya Rao", "marshal"))["user"], "U1")

    def test_me_matches_caller_when_eligible(self):
        self.assertEqual(self.answers(query("me", caller="U9"))["user"], "U9")
        self.assertEqual(self.answers(query("Me", caller="U9"))["user"], "U9")

    def test_me_fails_for_inactive_caller_and_respects_role(self):
        self.assertEqual(self.answers(query("me", caller="U10"))["action"], "none")
        self.assertEqual(self.answers(query("me", "marshal", caller="U9"))["action"], "none")

    def test_me_for_caller_on_another_route_is_none(self):
        self.assertEqual(self.answers(query("me", caller="U7"))["action"], "none")

    def test_index_inspects_only_same_org_route_name_candidates(self):
        index = people.build_index(DIRECTORY)
        q = query("Priya Rao")
        # U1..U4 and U6: same org, route and name; U5 other org, U7 other route
        self.assertEqual(len(people.candidates(index, q)), 5)
        self.assertEqual(len(DIRECTORY), 10)
        self.assertEqual(len(people.candidates(index, query("me", caller="U9"))), 1)

    def test_mean_inspected_rows_index_versus_baseline(self):
        index = people.build_index(DIRECTORY)
        qs = [query("Priya Rao"), query("me", caller="U9")]
        self.assertEqual(people.mean_inspected(index, qs), 3.0)  # (5 + 1) / 2
        self.assertEqual(people.mean_inspected(DIRECTORY, qs), 10.0)

    def test_deactivating_a_previewed_match_changes_the_answer(self):
        index = people.build_index(DIRECTORY)
        q = query("Priya Rao", "marshal")
        self.assertEqual(people.answer(index, q)["user"], "U1")
        people.deactivate(index, "U1")
        self.assertEqual(people.answer(index, q), {"q": "q", "action": "none", "user": None})

    def test_counts_for_the_demo(self):
        self.assertEqual(people.directory_counts(DIRECTORY, "TW"),
                         {"members": 7, "active": 5, "deactivated": 2, "invites": 1, "orphans": 1})


class ExplainTest(unittest.TestCase):
    def setUp(self):
        self.index = people.build_index(DIRECTORY)

    def test_ask_offers_role_distinction_without_excluded_people(self):
        text = " ".join(people.explain(self.index, query("Priya Rao")))
        self.assertIn("coordinator", text)
        self.assertIn("marshal", text)
        for hidden in ("U3", "U4", "U5", "U6", "U7"):
            self.assertNotIn(hidden, text)
        self.assertNotIn("inactive", text)
        self.assertNotIn("ZZ", text)

    def test_ask_with_identical_roles_says_roles_do_not_help(self):
        twins = [row("A", "Sam Lee"), row("B", "Sam Lee")]
        text = " ".join(people.explain(people.build_index(twins), query("Sam Lee")))
        self.assertIn("same role", text)

    def test_match_and_none_are_explained(self):
        self.assertIn("U1", " ".join(people.explain(self.index, query("Priya Rao", "marshal"))))
        self.assertIn("No eligible", " ".join(people.explain(self.index, query("Nobody Here"))))


if __name__ == "__main__":
    unittest.main()
