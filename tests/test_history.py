"""États successifs d'un document : annuler, rétablir, mémoire."""

import unittest
from unittest import mock

from pdf_manager.core import history


def state(number: int, size: int = 1000) -> bytes:
    """Contenu dont un seul objet change d'un état à l'autre."""
    objects = [b"%d 0 obj" % n + bytes([n]) * size for n in range(10)]
    objects[3] += b"etat %d" % number
    return b"endobj".join(objects)


class HistoryTest(unittest.TestCase):
    def setUp(self):
        self.history = history.History()

    def edit(self, *numbers):
        """Passe d'un état au suivant."""
        for before, page in zip(numbers, numbers[1:]):
            self.history.record(state(before), page)

    def test_back_and_forth(self):
        self.edit(0, 1, 2)
        self.assertEqual(self.history.undo(state(2)), (state(1), 2))
        self.assertEqual(self.history.undo(state(1)), (state(0), 1))
        self.assertEqual((self.history.can_undo, self.history.can_redo), (False, True))
        self.assertEqual(self.history.redo(state(0)), (state(1), 1))
        self.assertEqual(self.history.redo(state(1)), (state(2), 2))
        self.assertEqual((self.history.can_undo, self.history.can_redo), (True, False))

    def test_a_new_edit_forgets_what_was_undone(self):
        self.edit(0, 1, 2)
        self.history.undo(state(2))
        self.history.record(state(1), 7)
        self.assertFalse(self.history.can_redo)
        self.assertEqual(self.history.undo(state(7)), (state(1), 7))

    def test_modified_means_different_from_the_file(self):
        self.assertFalse(self.history.modified)
        self.edit(0, 1)
        self.assertTrue(self.history.modified)
        self.history.undo(state(1))
        self.assertFalse(self.history.modified)
        self.history.redo(state(0))
        self.history.mark_saved()
        self.assertFalse(self.history.modified)
        self.history.undo(state(1))
        self.assertTrue(self.history.modified)
        # Une autre modification ne redonne pas l'état enregistré.
        self.history.record(state(0))
        self.assertTrue(self.history.modified)

    def test_recovered_work_is_not_what_the_file_contains(self):
        self.history = history.History(saved=False)
        self.assertTrue(self.history.modified)
        self.edit(0, 1)
        self.history.undo(state(1))
        self.assertTrue(self.history.modified)
        self.history.mark_saved()
        self.assertFalse(self.history.modified)

    def test_common_parts_are_kept_once(self):
        self.edit(*range(50))
        kept = {id(part): len(part) for step in self.history._past for part in step.parts}
        self.assertLess(sum(kept.values()), 70_000)          # au lieu de 500 000

    def test_memory_is_bounded(self):
        with mock.patch.object(history, "_MEMORY", 15_000):
            self.edit(*range(50))
            self.assertLess(len(self.history._past), 20)
            self.assertEqual(self.history.undo(state(49)), (state(48), 49))
        with mock.patch.object(history, "_MEMORY", 10):      # toujours un état au moins
            self.edit(0, 1, 2)
            self.assertEqual(self.history.undo(state(2)), (state(1), 2))

    def test_a_heavy_document_keeps_its_first_state(self):
        """Le document seul dépasse la limite, mais ses modifications sont légères."""
        with mock.patch.object(history, "_MEMORY", 5_000):
            self.edit(0, 1, 2, 3)
            for number in (3, 2, 1):
                self.assertEqual(self.history.undo(state(number))[0], state(number - 1))


if __name__ == "__main__":
    unittest.main()
