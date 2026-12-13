"""Memory against the engine on every pilot question: same trip, same gate state, same note."""
import unittest
from pathlib import Path

from mira.engine import answer
from mira.memory import Memory
from mira.store import load_store
from solve import questions_of
from mira.paths import shuttle_data

PILOT = shuttle_data("1000")


def engine_state(decision) -> tuple:
    """(state, gate, sheet id, marshal id) as the engine's decision implies, written from the spec rules."""
    if decision is None:
        return ("unknown", None, None, None)
    if decision.marshal is None:
        return ("unconfirmed", None, decision.sheet.id, None)
    state = "conflicting" if decision.gate is None else "confirmed"
    return (state, decision.gate, decision.sheet.id, decision.marshal.id)


@unittest.skipUnless(PILOT.is_dir(), "pilot data not present")
class MemoryMatchesEngineTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.store = load_store(PILOT)
        cls.memory = Memory.from_store(cls.store)
        cls.questions = questions_of(PILOT)

    def test_every_pilot_question_gets_the_same_passage_gate_state_and_note(self):
        checked = 0
        for question in self.questions:
            expected = answer(self.store, question)
            if expected.identity is None:
                continue
            view = self.memory.view(question.org, expected.identity.staff, question.at)
            passage = view.ticket(question.at)
            self.assertEqual(None if passage is None else passage.mail.id,
                             None if expected.passage is None else expected.passage.mail.id, question.id)
            note = view.note(question.at)
            self.assertEqual(None if note is None else note.id,
                             None if expected.note is None else expected.note.id, question.id)
            if expected.passage is not None and expected.passage.ticket.trip is not None:
                got = view.gate(question.at)
                self.assertEqual((got.state, got.gate, None if got.sheet is None else got.sheet.id,
                                  None if got.marshal is None else got.marshal.id),
                                 engine_state(expected.decision), question.id)
            checked += 1
        self.assertGreater(checked, 1000)


if __name__ == "__main__":
    unittest.main()
