"""Démarrage : arguments, réglages, erreurs inattendues, autotest."""

import os
import re
import subprocess
import sys
import time
import unittest
from unittest import mock

from support import ROOT, FileCase, QtCase

from PySide6.QtGui import QPixmap
from PySide6.QtWidgets import QMessageBox

from pdf_manager import main, selftest
from pdf_manager.core import instance, log, ocr
from pdf_manager.ui import theme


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

    def test_buttons_of_qt_are_in_french(self):
        box = QMessageBox()
        for button, label in ((QMessageBox.Yes, "Oui"), (QMessageBox.Cancel, "Annuler")):
            self.assertEqual(box.addButton(button).text().replace("&", ""), label)


class ThemeTest(QtCase):
    @staticmethod
    def luminance(color: str) -> float:
        """Luminance relative, selon WCAG."""
        parts = (int(color[i:i + 2], 16) / 255 for i in (1, 3, 5))
        red, green, blue = (part / 12.92 if part <= 0.04045
                            else ((part + 0.055) / 1.055) ** 2.4 for part in parts)
        return 0.2126 * red + 0.7152 * green + 0.0722 * blue

    def test_texts_are_readable(self):
        """Contraste d'au moins 4,5 pour 1 (WCAG AA)."""
        for text, grounds in ((theme.INK_FAINT, (theme.BASE, theme.SURFACE,
                                                 theme.GOLD_PALE, theme.HOVER)),
                              (theme.STEEL, (theme.INK,)), (theme.INK, (theme.GOLD,))):
            for ground in grounds:
                with self.subTest(text=text, ground=ground):
                    low, high = sorted(map(self.luminance, (text, ground)))
                    self.assertGreaterEqual((high + 0.05) / (low + 0.05), 4.5)

    def test_symbols_exist(self):
        """Une image absente laisserait une case cochée sans coche, sans erreur."""
        names = re.findall(r"url\((.+?)\)", self.app.styleSheet())
        self.assertGreaterEqual(len(names), 3)
        for name in names:
            self.assertFalse(QPixmap(name).isNull(), name)


class SecondLaunchTest(FileCase):
    def test_document_goes_to_the_first_application(self):
        """« Ouvrir avec », alors qu'une fenêtre est déjà ouverte."""
        with mock.patch.dict(os.environ, LOCALAPPDATA=self.dir):
            self.assertTrue(instance.claim())
            self.addCleanup(instance.release)
            second = subprocess.Popen(
                [sys.executable, os.path.join(ROOT, "run.py"), "contrat.pdf"],
                cwd=self.dir)
            self.addCleanup(second.wait)
            paths = []
            while not paths and second.poll() is None:
                time.sleep(0.02)             # la fenêtre ne regarde pas sans arrêt
                paths = instance.take()
            self.assertEqual(paths, [self.path("contrat.pdf")])
            self.assertEqual(second.wait(timeout=20), 0)
            self.assertFalse(os.path.exists(log.path()))     # aucune fenêtre ouverte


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
