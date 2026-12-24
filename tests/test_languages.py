"""Langues de l'OCR : détection, recherche des modèles, contrôle des téléchargements."""

import io
import os
import unittest
from unittest import mock

from support import FileCase

from pdf_manager.core import files, languages
from pdf_manager.core.languages import LANGUAGES


class DetectionTest(unittest.TestCase):
    def test_languages(self):
        for text, expected in (
                ("Le contrat de bail est valable pendant cinq ans", "fra"),
                ("Der Vertrag ist für fünf Jahre gültig und wird verlängert", "deu"),
                ("Il contratto di locazione è valido per cinque anni", "ita"),
                ("The lease is valid for five years and will be renewed", "eng")):
            self.assertEqual(languages.detect(text), expected)

    def test_doubt(self):
        for text in ("", "abc", "Facture 2026", "12 345.00 " * 9, "|| --- ~~ ''" * 9):
            self.assertIsNone(languages.detect(text))

    def test_table(self):
        self.assertEqual(len({language.detected for language in LANGUAGES.values()}),
                         len(LANGUAGES))
        for language in LANGUAGES.values():
            self.assertRegex(language.digest, "^[0-9a-f]{40}$")


class ModelTest(FileCase):
    CONTENT = b"modele" * 30_000

    def setUp(self):
        super().setUp()
        for name in ("livre", "poste"):
            os.mkdir(self.path(name))
        patches = [
            mock.patch.object(languages, "_folders", lambda: [
                self.path("livre"), languages.own_folder()]),
            mock.patch.dict(os.environ, LOCALAPPDATA=self.path("poste")),
            mock.patch.dict(LANGUAGES, deu=LANGUAGES["deu"]._replace(
                digest=languages.digest(self.CONTENT)))]
        for patch in patches:
            patch.start()
            self.addCleanup(patch.stop)
        for code in languages.DEFAULT:
            self.model(self.path("livre"), code)

    def model(self, folder, code, content=CONTENT):
        with open(os.path.join(folder, f"{code}.traineddata"), "wb") as f:
            f.write(content)

    def prepare(self, *codes, answers=(), **options):
        """Dossier retenu et modèles présents ; `answers` : ce que répond le réseau."""
        self.steps = []
        with mock.patch("urllib.request.urlopen", side_effect=answers) as self.network:
            folder = languages.prepare(codes, lambda *step: self.steps.append(step),
                                       **options)
        return os.path.relpath(folder, self.dir), languages.present(folder, codes)

    def test_delivered_models_are_used_where_they_are(self):
        self.assertEqual(self.prepare("eng", "fra"), ("livre", ["eng", "fra"]))
        self.assertEqual(os.listdir(languages.own_folder()), [])

    def test_another_language_is_downloaded_once(self):
        own = os.path.relpath(languages.own_folder(), self.dir)
        found = self.prepare("deu", "eng", answers=[io.BytesIO(self.CONTENT)])
        self.assertEqual(found, (own, ["deu", "eng"]))
        self.assertEqual(self.steps, [(0.0, "Téléchargement du modèle « allemand »…")])
        self.assertIn("4.1.0/deu.traineddata", self.network.call_args[0][0].full_url)
        self.assertEqual(self.prepare("deu", "eng"), (own, ["deu", "eng"]))
        self.assertFalse(self.network.called)

    def test_wrong_file_is_refused(self):
        """Page d'erreur, coupure, contenu modifié : le modèle n'est pas installé."""
        for answers in ([io.BytesIO(b"<html>"), io.BytesIO(self.CONTENT + b"!")],
                        [OSError("coupure"), OSError("coupure")]):
            with self.subTest(answers), self.assertLogs("pdf_manager", "WARNING") as log:
                _folder, present = self.prepare("deu", "eng", answers=answers)
                self.assertEqual(present, ["eng"])
                self.assertEqual(len(log.output), 2)
        self.assertEqual(os.listdir(languages.own_folder()), ["eng.traineddata"])

    def test_second_address(self):
        with self.assertLogs("pdf_manager", "WARNING"):
            _folder, present = self.prepare("deu", answers=[
                OSError("coupure"), io.BytesIO(self.CONTENT)])
        self.assertEqual(present, ["deu"])

    def test_without_network(self):
        self.assertEqual(self.prepare("deu", "eng", download=False)[1], ["eng"])
        self.assertFalse(self.network.called)

    def test_leftover_of_a_broken_copy(self):
        self.model(self.path("livre"), "fra", b"reste")
        self.assertEqual(self.prepare("eng", "fra", download=False)[1], ["eng"])

    def test_filling_a_folder(self):
        """Ce que font build.bat et telecharger_langues.bat."""
        folder = self.path("neuf")
        with mock.patch("urllib.request.urlopen",
                        side_effect=[io.BytesIO(self.CONTENT)]), mock.patch("builtins.print"):
            self.assertEqual(languages.main(folder, ["deu"]), 0)
            self.assertEqual(languages.main(folder, ["deu", "xyz"]), 1)
        self.assertEqual(os.listdir(folder), ["deu.traineddata"])

    def test_digest_is_the_one_of_the_official_repository(self):
        path = os.path.join(files.app_folder(), "tessdata", "fra.traineddata")
        if not os.path.isfile(path):
            self.skipTest("modèle français absent")
        with open(path, "rb") as f:
            self.assertEqual(languages.digest(f.read()),
                             "d9e2b2160be0d1ca3b8f1bf2730fae476ef3b4a6")


if __name__ == "__main__":
    unittest.main()
