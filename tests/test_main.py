"""Démarrage : arguments, réglages, erreurs inattendues, autotest."""

import os
import subprocess
import sys
import unittest
from unittest import mock

from support import ROOT, FileCase, QtCase

from pdf_manager import main, selftest
from pdf_manager.core import ocr


class SetupTest(QtCase):
    def test_unexpected_error_is_shown_and_logged(self):
        previous = sys.excepthook
        try:
            main._install_excepthook()
            self.dialogs.answers["Erreur inattendue"] = "Fermer"
            with self.assertLogs("pdf_manager", "CRITICAL") as journal:
                sys.excepthook(ValueError, ValueError("panne"), None)
        finally:
            sys.excepthook = previous
        self.assertIn("panne", self.dialogs.last()[2])
        self.assertIn("journal.log", self.dialogs.last()[2])
        self.assertIn("ValueError: panne", journal.output[0])

    def test_application_settings(self):
        self.assertEqual(self.app.applicationName(), "PDF Manager")
        self.assertFalse(self.app.windowIcon().isNull())


class LayersTest(unittest.TestCase):
    def test_core_needs_no_interface(self):
        """`core` traite des documents sans fenêtre ni Qt : c'est ce que charge
        le processus des traitements longs."""
        code = ("import importlib, pkgutil, sys; from pdf_manager import core\n"
                "for module in pkgutil.iter_modules(core.__path__):\n"
                "    importlib.import_module('pdf_manager.core.' + module.name)\n"
                "print([name for name in sys.modules if name.startswith("
                "('PySide6', 'pdf_manager.ui'))])")
        done = subprocess.run([sys.executable, "-c", code], cwd=ROOT, timeout=30,
                              capture_output=True, text=True)
        self.assertEqual(done.stdout.strip(), "[]", done.stderr)


class JournalTest(FileCase):
    """Journal d'une session, puis trace d'un plantage natif au démarrage
    suivant. Chaque session est un vrai processus."""

    def session(self, code: str) -> str:
        subprocess.run(
            [sys.executable, "-c", "import ctypes\nfrom pdf_manager.core import log\n"
             "log.start()\n" + code],
            cwd=ROOT, env={**os.environ, "LOCALAPPDATA": self.dir}, timeout=30,
            capture_output=True)
        with open(self.path("PDFManager/journal.log"), encoding="utf-8") as f:
            return f.read()

    def test_errors_and_native_crashes(self):
        text = self.session("log.logger.error('échec de %s', 'a.pdf')")
        self.assertIn("Démarrage, version", text)
        self.assertIn("ERROR <string> : échec de a.pdf", text)
        text = self.session("ctypes.string_at(0)")
        self.assertNotIn("arrêtée brutalement", text)
        text = self.session("")
        self.assertIn("La session précédente s'est arrêtée brutalement", text)
        self.assertIn("access violation", text)
        # Une session finie normalement ne laisse rien.
        text = self.session("try: ctypes.string_at(0)\nexcept OSError: log.stop()")
        self.assertEqual(self.session("").count("arrêtée brutalement"), 1)


class SelfTestTest(FileCase):
    """Autotest livré avec l'exécutable, joué ici sur les sources."""

    def run_selftest(self):
        report = self.path("rapport.txt")
        done = subprocess.run(
            [sys.executable, os.path.join(ROOT, "run.py"), "--autotest", report],
            timeout=60, capture_output=True)
        with open(report, encoding="utf-8") as f:
            return done.returncode, f.read()

    @unittest.skipUnless(ocr.is_available(), "Tesseract absent")
    def test_everything_works(self):
        code, report = self.run_selftest()
        self.assertEqual(code, 0, report)
        self.assertIn("Autotest réussi", report)

    def test_failure_is_reported(self):
        def broken(_folder):
            raise ValueError("bibliothèque absente")
        environment = mock.patch.dict(os.environ)
        with environment, mock.patch.object(selftest, "CHECKS", [("Panne", broken)]):
            self.assertEqual(selftest.run(self.path("rapport.txt")), 1)
        with open(self.path("rapport.txt"), encoding="utf-8") as f:
            self.assertIn("bibliothèque absente", f.read())


if __name__ == "__main__":
    unittest.main()
