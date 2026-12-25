"""Copies de secours : le travail non enregistré survit à un arrêt brutal."""

import glob
import json
import os
import subprocess
import sys
import threading
import unittest
from unittest import mock

import pymupdf

from support import (
    PASSWORD, QtCase, added_texts, describe, make_encrypted, make_pdf, page_texts,
)

from PySide6.QtTest import QTest

from pdf_manager.core import annotations, document, files, instance, recovery
from pdf_manager.ui.library import Inbox
from pdf_manager.ui.viewer import session

APP = os.path.join(os.path.dirname(os.path.abspath(__file__)), "fake_app.py")
QUESTION = "Travail non enregistré"
UNSAVED = "Modifications non enregistrées"


def add_text(doc, text="TRAVAIL") -> int:
    return annotations.add_text_box(doc, 0, (50, 300), text)


class RecoveryCase(QtCase):
    """Chaque test a son propre dossier de données, et les copies n'attendent pas."""

    def setUp(self):
        super().setUp()
        for patcher in (mock.patch.dict(os.environ, LOCALAPPDATA=self.path("poste")),
                        mock.patch.object(session, "_DELAY", 0)):
            patcher.start()
            self.addCleanup(patcher.stop)
        self.a = make_pdf(self.path("a.pdf"), 2)
        self.b = make_pdf(self.path("b.pdf"))

    def _close_windows(self):
        super()._close_windows()
        recovery.release()                   # comme à la fin de l'application

    def edit(self, panel, text="TRAVAIL"):
        panel.session.edit(lambda doc: add_text(doc, text), page=0)
        self.settle()

    def relaunch(self, answer="Rouvrir"):
        """Relance l'application, qui propose de rouvrir le travail interrompu."""
        self.dialogs.answers[QUESTION] = answer
        self.dialogs.log.clear()
        self.window = self.library()
        self.window.recover()
        self.settle()

    # ------------------------------------------------------- constater --
    def tabs(self) -> list:
        tabs = self.window.tabs
        return [tabs.tabText(index) for index in range(tabs.count())]

    def folders(self) -> list:
        return glob.glob(self.path("poste/PDFManager/recuperation-*"))

    def copies(self) -> list:
        """Copies sur le disque, une fois fait ce qui était demandé."""
        recovery._disk.submit(int).result()
        return glob.glob(self.path("poste/PDFManager/recuperation-*/*.pdf"))

    def kept(self) -> dict:
        """Textes ajoutés que l'on retrouverait, par document."""
        backups = map(recovery._identify, self.copies())
        return {os.path.basename(backup.path):
                added_texts(document.open_bytes(backup.read())) for backup in backups}

    def texts(self, path, password="") -> list:
        """Textes ajoutés enregistrés dans le fichier."""
        return added_texts(document.open_file(path, password))


class CrashTest(RecoveryCase):
    """Les applications qui s'arrêtent sont de vrais processus : voir `fake_app.py`."""

    def launch(self, *paths) -> subprocess.Popen:
        """Lance une application qui modifie ces documents."""
        app = subprocess.Popen(
            [sys.executable, APP, *paths], stdin=subprocess.PIPE, stdout=subprocess.PIPE,
            encoding="utf-8", env={**os.environ, "PYTHONIOENCODING": "utf-8"})
        self.addCleanup(app.communicate)
        self.addCleanup(app.kill)
        self.shown = app.stdout.readline().strip()
        return app

    def wait_for_copies(self, count: int):
        self.wait_until(lambda: len(self.copies()) == count, what="copies de secours")

    def kill(self, app):
        """Arrêt brutal. Windows tarde un peu à lever les verrous du processus."""
        def is_free() -> bool:
            try:
                files.lock(os.path.join(self.folders()[0], "verrou")).close()
                return True
            except OSError:
                return False
        app.kill()
        app.wait()
        self.wait_until(is_free, what="verrou levé")

    def test_killed_then_relaunched(self):
        before = files.digest(self.a)
        app = self.launch(self.a, self.b)
        self.wait_for_copies(2)
        self.kill(app)
        self.relaunch()
        self.assertEqual(self.dialogs.titles(), [QUESTION])
        for name in ("a.pdf  (", "b.pdf  ("):
            self.assertIn(name, self.dialogs.last()[2])
        self.assertEqual(sorted(self.tabs()), ["a.pdf*", "b.pdf*"])
        self.assertEqual(sorted(self.window.gallery.paths()), [self.a, self.b])
        self.assertEqual(files.digest(self.a), before)       # rien d'enregistré d'office
        self.assertTrue(self.window.tabs.find(self.a).save())
        self.assertEqual(self.texts(self.a), ["TRAVAIL"])
        self.assertEqual(self.kept(), {"b.pdf": ["TRAVAIL"]})
        self.dialogs.answers[UNSAVED] = "Enregistrer"
        self.assertTrue(self.window.tabs.close_path(self.b))
        self.assertEqual((self.texts(self.b), self.copies()), (["TRAVAIL"], []))

    def test_protected_document(self):
        """La copie est chiffrée comme l'original, et son mot de passe redemandé."""
        path = make_encrypted(self.path("prive.pdf"))
        app = self.launch(path)
        self.wait_for_copies(1)
        self.kill(app)
        with open(self.copies()[0], "rb") as f:
            copy = f.read()
        for word in (b"TRAVAIL", PASSWORD.encode()):
            self.assertNotIn(word, copy)
        with pymupdf.open(stream=copy) as doc:
            self.assertTrue(doc.needs_pass)
        self.dialogs.inputs = [None]
        self.relaunch()
        self.assertEqual(self.tabs(), [])
        self.assertIn("Votre travail est gardé", self.dialogs.last()[2])
        self.window.close()
        recovery.release()
        self.dialogs.inputs = ["faux", PASSWORD]
        self.relaunch()
        self.assertIn("« prive.pdf » est protégé", self.dialogs.log[1][2])
        self.assertEqual(self.tabs(), ["prive.pdf*"])
        self.assertTrue(self.window.tabs.currentWidget().save())
        self.assertTrue(describe(path)["mot de passe"])
        self.assertEqual(self.texts(path, PASSWORD), ["TRAVAIL"])

    def test_another_window_then_the_same_document(self):
        """Rien n'est proposé tant que l'autre fenêtre est ouverte. Une fois tuée, un
        double-clic sur son document mène au travail retrouvé, dans un seul onglet."""
        app = self.launch(self.a)
        self.wait_for_copies(1)
        self.relaunch()
        self.assertEqual((self.dialogs.log, self.tabs()), ([], []))
        self.window.close()
        self.kill(app)
        app = self.launch(self.a)
        self.assertEqual(self.shown, "['a.pdf*']")
        self.wait_until(lambda: self.kept() == {"a.pdf": ["TRAVAIL"] * 2})
        app.communicate(timeout=30)          # fermeture normale : il ne reste rien
        self.assertEqual((app.returncode, self.folders()), (0, []))
        self.assertEqual(self.texts(self.a), [])


class RecoveredTest(RecoveryCase):
    def leave(self, path):
        """Ce que laisse un arrêt brutal : la copie d'un document modifié."""
        doc = document.open_file(path)
        add_text(doc)
        recovery.Backup().write(doc, path, files.digest(path))
        recovery.release()

    def test_refusal(self):
        before = files.digest(self.a)
        self.leave(self.a)
        self.relaunch("Effacer ce travail")
        self.assertEqual((self.tabs(), self.copies()), ([], []))
        self.assertEqual(files.digest(self.a), before)

    def test_file_changed_since(self):
        self.leave(self.a)
        make_pdf(self.a, 7)
        self.relaunch()
        self.dialogs.answers["Fichier modifié ailleurs"] = "Annuler"
        self.assertFalse(self.window.tabs.currentWidget().save())
        self.assertEqual(len(page_texts(self.a)), 7)
        self.assertEqual(self.kept(), {"a.pdf": ["TRAVAIL"]})

    def test_file_is_gone(self):
        self.leave(self.a)
        os.remove(self.a)
        self.relaunch()
        self.assertEqual((self.tabs(), self.window.gallery.paths()), (["a.pdf*"], []))
        self.assertTrue(self.window.tabs.currentWidget().save())
        self.assertEqual(self.texts(self.a), ["TRAVAIL"])

    def test_two_versions_of_a_document(self):
        """Il était modifié dans deux fenêtres : aucune version n'est perdue."""
        self.leave(self.a)
        self.leave(self.a)
        self.relaunch()
        self.assertEqual(self.tabs(), ["a.pdf*", "a_recupere.pdf*"])
        for panel in self.window.tabs.panels():
            self.assertTrue(panel.save())
        self.assertEqual(self.texts(self.path("a_recupere.pdf")), ["TRAVAIL"])
        self.assertEqual(self.copies(), [])

    def test_document_asked_for_meanwhile(self):
        """Il s'ouvre une fois la question réglée, dans l'onglet du travail retrouvé."""
        self.leave(self.a)
        files.write_bytes(os.path.join(instance.mailbox(), "1.json"),
                          json.dumps([self.a]).encode())
        self.dialogs.answers[QUESTION] = "Rouvrir"
        self.window = self.library()
        Inbox(self.window)
        self.window.recover()
        self.settle()
        self.assertEqual((self.tabs(), instance.take()), (["a.pdf*"], []))

    def test_damaged_or_unreadable_copies(self):
        folder = os.path.join(files.data_folder(), "recuperation-1")
        os.makedirs(os.path.join(folder, "illisible.pdf"))
        for name, content in (("tronquee.pdf", b"%PDF-1.7"), ("brouillon.pdf.tmp", b""),
                              ("inconnue.pdf", b'%PDF-1.7\n%{"a": 1}')):
            files.write_bytes(os.path.join(folder, name), content)
        with self.assertLogs("pdf_manager", "WARNING") as journal:
            self.relaunch()
        self.assertEqual((len(journal.output), self.dialogs.log), (3, []))
        self.assertEqual(os.listdir(folder), ["illisible.pdf", "verrou"])


class CopyTest(RecoveryCase):
    def test_kept_only_while_there_is_something_to_save(self):
        window = self.library()
        panel = self.viewer(self.a, window)
        self.assertEqual(self.folders(), [])
        self.edit(panel, "UN")
        self.assertEqual(self.kept(), {"a.pdf": ["UN"]})
        self.edit(panel, "DEUX")
        self.assertEqual(self.kept(), {"a.pdf": ["UN", "DEUX"]})
        self.assertTrue(panel.save())
        self.assertEqual(self.kept(), {})
        panel.undo()
        self.settle()
        self.assertEqual(self.kept(), {"a.pdf": ["UN"]})
        panel.redo()                         # de nouveau ce que contient le fichier
        self.assertEqual(self.kept(), {})
        self.edit(panel, "TROIS")
        self.dialogs.answers[UNSAVED] = "Ne pas enregistrer"
        self.assertTrue(window.tabs.close_panel(panel))
        self.assertEqual(self.kept(), {})
        recovery.release()
        self.assertEqual(self.folders(), [])

    def test_renamed_document(self):
        panel = self.viewer(self.a)
        self.edit(panel)
        panel.session.relocate(self.path("contrat.pdf"))
        self.settle()
        self.assertEqual(self.kept(), {"contrat.pdf": ["TRAVAIL"]})

    def test_nowhere_to_write(self):
        """Ni question ni blocage : le journal le dit, et l'on enregistre comme avant."""
        files.write_bytes(self.path("poste"), b"")
        self.relaunch()
        panel = self.viewer(self.a, self.window)
        with self.assertLogs("pdf_manager", "WARNING") as journal:
            self.edit(panel)
        self.assertIn("Copie de secours impossible", journal.output[0])
        self.assertTrue(panel.save())
        self.assertEqual((self.texts(self.a), self.dialogs.log), (["TRAVAIL"], []))

    def test_disk_is_full(self):
        """La copie précédente reste entière, et rien ne traîne à côté."""
        panel = self.viewer(self.a)
        self.edit(panel, "UN")
        self.assertEqual(self.kept(), {"a.pdf": ["UN"]})
        full = OSError(28, "No space left on device")

        def cut(_doc, path):
            with open(path, "wb") as f:
                f.write(b"%PDF")
            raise full
        for target, name, failure in ((os, "fsync", mock.Mock(side_effect=full)),
                                      (document, "save_snapshot", cut)):
            with self.subTest(name), mock.patch.object(target, name, failure), \
                    self.assertLogs("pdf_manager", "WARNING") as journal:
                self.edit(panel, "DEUX")
                self.assertEqual(self.kept(), {"a.pdf": ["UN"]})
            self.assertIn("Copie de secours impossible", journal.output[0])
        self.assertEqual(len(os.listdir(self.folders()[0])), 2)      # copie et verrou
        self.edit(panel, "TROIS")
        self.assertEqual(self.kept(), {"a.pdf": ["UN", "DEUX", "DEUX", "TROIS"]})

    def test_first_copy_failed(self):
        """Il n'y a rien à effacer : l'enregistrement n'en dit rien."""
        panel = self.viewer(self.a)
        with mock.patch.object(os, "fsync", side_effect=OSError), \
                self.assertLogs("pdf_manager", "WARNING"):
            self.edit(panel)
            self.assertEqual(self.copies(), [])
        with self.assertNoLogs("pdf_manager", "WARNING"):
            self.assertTrue(panel.save())
            self.assertEqual(self.copies(), [])

    def test_window_does_not_wait_for_the_disk(self):
        panel, disk = self.viewer(self.a), threading.Event()
        self.addCleanup(disk.set)
        with mock.patch.object(os, "fsync", lambda _file: disk.wait(60)), \
                mock.patch.object(self, "settle", lambda _ms=0: QTest.qWait(20)):
            self.edit(panel, "UN")
            self.wait_until(lambda: panel.session._backup._writing)
            self.edit(panel, "DEUX")         # la première copie s'écrit encore
            self.assertEqual(glob.glob(os.path.join(self.folders()[0], "*.pdf")), [])
            disk.set()
        self.settle()
        self.assertEqual(self.kept(), {"a.pdf": ["UN", "DEUX"]})

    def test_copy_held_by_another_program(self):
        """Un antivirus, par exemple : l'enregistrement n'en souffre pas."""
        panel = self.viewer(self.a)
        self.edit(panel)
        with open(self.copies()[0], "rb"), mock.patch("time.sleep"), \
                self.assertLogs("pdf_manager", "WARNING") as journal:
            self.assertTrue(panel.save())
            self.assertEqual(len(self.copies()), 1)
        self.assertIn("Copie de secours non effacée", journal.output[0])
        self.assertFalse(panel.session.modified)


if __name__ == "__main__":
    unittest.main()
