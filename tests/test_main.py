"""Démarrage : arguments, réglages, erreurs inattendues, autotest."""

import os
import subprocess
import sys
import unittest
from unittest import mock

from support import ROOT, FileCase, QtCase, make_pdf

from pdf_manager import main, ocr, selftest


class ArgumentsTest(QtCase):
    def test_only_existing_pdf_files(self):
        path = make_pdf(self.path("Été 2026.PDF"))
        found = main._pdf_args(["--option", path, self.path("absent.pdf"), __file__])
        self.assertEqual(found, [os.path.abspath(path)])

    def test_unexpected_error_is_shown(self):
        previous = sys.excepthook
        try:
            main._install_excepthook()
            self.dialogs.answers["Erreur inattendue"] = "OK"
            with mock.patch.object(sys, "stderr"):
                sys.excepthook(ValueError, ValueError("panne"), None)
        finally:
            sys.excepthook = previous
        self.assertIn("panne", self.dialogs.last()[2])

    def test_application_settings(self):
        self.assertEqual(self.app.applicationName(), "PDF Manager")
        self.assertFalse(self.app.windowIcon().isNull())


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
