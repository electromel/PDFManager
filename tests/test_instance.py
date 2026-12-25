"""D'une application à l'autre : fenêtre partagée, et ce qui est retenu."""

import os
import subprocess
import sys
import time
import unittest
from unittest import mock

from support import ROOT, FileCase

from pdf_manager.core import files, instance, memory


class DataCase(FileCase):
    """Chaque test a son propre dossier de données."""

    def setUp(self):
        super().setUp()
        patcher = mock.patch.dict(os.environ, LOCALAPPDATA=self.dir)
        patcher.start()
        self.addCleanup(patcher.stop)


class InstanceTest(DataCase):
    """Les autres applications sont de vrais processus."""

    def setUp(self):
        super().setUp()
        self.addCleanup(instance.release)

    def claim_soon(self) -> bool:
        """Windows tarde un peu à lever le verrou d'un processus arrêté."""
        end = time.monotonic() + 5
        while not instance.claim() and time.monotonic() < end:
            time.sleep(0.02)
        return instance.claim()

    def launch(self, code: str) -> subprocess.Popen:
        other = subprocess.Popen(
            [sys.executable, "-c", "from pdf_manager.core import instance\n" + code],
            cwd=ROOT, stdin=subprocess.PIPE, stdout=subprocess.PIPE, text=True,
            env={**os.environ, "PYTHONIOENCODING": "utf-8"}, encoding="utf-8")
        self.addCleanup(other.communicate)
        self.addCleanup(other.kill)
        return other

    def test_only_one_is_the_first(self):
        self.assertTrue(instance.claim())
        other = self.launch("print(instance.claim())")
        self.assertEqual(other.stdout.readline().strip(), "False")

    def test_place_is_free_after_a_crash(self):
        other = self.launch("print(instance.claim(), flush=True)\ninput()")
        self.assertEqual(other.stdout.readline().strip(), "True")
        self.assertFalse(instance.claim())
        other.kill()
        self.assertTrue(self.claim_soon())

    def test_documents_are_handed_over_once(self):
        instance.claim()
        other = self.launch("print(instance.hand_over(['a.pdf', r'C:\\x\\été.pdf']))")
        paths = []
        while not paths and other.poll() is None:
            time.sleep(0.02)                 # la fenêtre ne regarde pas sans arrêt
            paths = instance.take()
        # Chemins absolus : les deux applications n'ont pas le même dossier courant.
        self.assertEqual(paths, [os.path.join(ROOT, "a.pdf"), r"C:\x\été.pdf"])
        self.assertEqual(other.stdout.readline().strip(), "True")
        self.assertEqual(instance.take(), [])

    def test_first_one_is_stuck(self):
        """La demande est reprise : le document ne sera pas ouvert deux fois."""
        instance.claim()
        other = self.launch("print(instance.hand_over(['a.pdf'], patience=0.1))")
        self.assertEqual(other.stdout.readline().strip(), "False")
        self.assertEqual(instance.take(), [])

    def test_first_one_is_closing(self):
        """La suivante prend sa place aussitôt, sans attendre."""
        instance.claim()
        other = self.launch("print('ici', flush=True)\n"
                            "print(instance.hand_over(['a.pdf']), instance.claim())")
        self.assertEqual(other.stdout.readline().strip(), "ici")
        start = time.monotonic()
        instance.release()
        self.assertEqual(other.stdout.readline().strip(), "False True")
        self.assertLess(time.monotonic() - start, 3)

    def test_old_or_damaged_requests(self):
        request = os.path.join(instance.mailbox(), "12.json")
        files.write_bytes(request, b'["a.pdf"]')
        instance.claim()                     # personne ne l'attend plus
        self.assertEqual(instance.take(), [])
        files.write_bytes(request, b'["a.p')
        self.assertEqual(instance.take(), [])
        self.assertEqual(os.listdir(instance.mailbox()), [])

    def test_no_data_folder(self):
        """L'application démarre quand même, chacune dans sa fenêtre."""
        files.write_bytes(self.path("PDFManager"), b"")
        self.assertFalse(instance.claim())
        self.assertFalse(instance.hand_over(["a.pdf"]))


class MemoryTest(DataCase):
    def write(self, text: str):
        files.write_bytes(os.path.join(files.data_folder(), "memoire.json"),
                          text.encode("utf-8"))

    def test_values_are_kept(self):
        self.assertEqual(memory.load(), {})
        memory.save(list_width=300, geometry="abc")
        memory.save(documents=["été.pdf"], list_width=350)
        self.assertEqual(memory.load(), {
            "list_width": 350, "geometry": "abc", "documents": ["été.pdf"]})

    def test_damaged_file(self):
        for text in ("", "{", "[1, 2]", "3", "null", '{"list_width": "large"}'):
            with self.subTest(text):
                self.write(text)
                self.assertEqual(memory.load(), {})
        self.write('{"list_width": "large", "geometry": "abc", "inconnu": 1}')
        self.assertEqual(memory.load(), {"geometry": "abc"})

    def test_no_data_folder(self):
        files.write_bytes(self.path("PDFManager"), b"")
        with self.assertLogs("pdf_manager", "WARNING"):
            memory.save(list_width=300)
        self.assertEqual(memory.load(), {})


if __name__ == "__main__":
    unittest.main()
