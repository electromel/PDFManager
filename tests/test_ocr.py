"""Reconnaissance de texte : vrai moteur Tesseract, et couche de texte posée."""

import os
import unittest
from unittest import mock

import pymupdf

import support
from support import FileCase, make_scan

from pdf_manager.core import document, ocr


def recognised(*lines, left=100, top=100, width=400, height=30) -> dict:
    """Sortie de Tesseract simulée : une ligne reconnue par élément."""
    count = len(lines)
    return {
        "text": list(lines), "conf": ["95"] * count,
        "block_num": list(range(count)), "par_num": [1] * count,
        "line_num": [1] * count, "left": [left] * count,
        "top": [top + 60 * i for i in range(count)],
        "width": [width] * count, "height": [height] * count,
    }


class TextLayerTest(unittest.TestCase):
    ZOOM = 2.5

    def layer(self, *lines, rotation=0, **box):
        doc = pymupdf.open()
        self.addCleanup(doc.close)
        page = doc.new_page()
        page.set_rotation(rotation)
        ocr._insert_text_layer(page, recognised(*lines, **box), self.ZOOM)
        return page

    def test_french_text(self):
        lines = ["café naïve à été", "contrat de bail"]
        self.assertEqual(self.layer(*lines).get_text().split("\n")[:2], lines)

    @support.known_defect("O1")
    def test_other_alphabets(self):
        lines = ["l’œuvre coûte 12 € – cœur", "Привет мир", "Ελληνικά",
                 "Zażółć gęślą", "你好"]
        self.assertEqual(self.layer(*lines).get_text().splitlines(), lines)

    def test_layer_follows_page_rotation(self):
        for rotation in (0, 90, 180, 270):
            with self.subTest(rotation):
                page = self.layer("Bonjour", rotation=rotation)
                word = pymupdf.Rect(page.get_text("words")[0][:4]) * page.rotation_matrix
                self.assertAlmostEqual(word.x0, 100 / self.ZOOM, delta=4)
                self.assertAlmostEqual(word.y0, 100 / self.ZOOM, delta=4)

    @support.known_defect("O3")
    def test_layer_is_as_wide_as_the_image(self):
        page = self.layer("Texte plutôt long sur la ligne numérisée", height=25)
        words = page.get_text("words")
        self.assertAlmostEqual(words[-1][2] - words[0][0], 400 / self.ZOOM, delta=5)

    def test_uncertain_words_are_dropped(self):
        data = recognised("sûr", "douteux")
        data["conf"] = ["95", "12"]
        doc = pymupdf.open()
        page = doc.new_page()
        ocr._insert_text_layer(page, data, self.ZOOM)
        self.assertEqual(page.get_text().strip(), "sûr")


@unittest.skipUnless(ocr.is_available(), "Tesseract absent")
class EngineTest(FileCase):
    def recognise(self, path, progress=None):
        doc = document.open_file(path)
        self.addCleanup(doc.close)
        return doc, ocr.recognise(doc, progress, download=False)

    def test_scan_becomes_searchable(self):
        steps = []
        doc, language = self.recognise(make_scan(self.path("a.pdf"), [
            "Le contrat de bail commercial est valable\n"
            "pendant cinq ans à compter de la signature",
            "Deuxième page du contrat"]), lambda *step: steps.append(step))
        self.assertIn("contrat de bail commercial", doc[0].get_text())
        self.assertIn("contrat", doc[1].get_text())
        self.assertEqual(language, "fra")
        self.assertEqual(steps[-1], (0.5, "Reconnaissance de la page 2 sur 2…"))

    def test_nothing_is_written_to_the_disk(self):
        """Une page numérisée ne doit pas traîner dans le dossier temporaire."""
        with mock.patch.dict(os.environ, TEMP=self.dir, TMP=self.dir):
            self.recognise(make_scan(self.path("a.pdf")))
        self.assertEqual(self.files(), ["a.pdf"])

    def test_engine_failure_is_reported(self):
        with self.assertRaisesRegex(RuntimeError, "moteur OCR a échoué"):
            ocr._run_engine(ocr._find_tesseract(), self.dir, b"pas une image", "fra")

    @support.known_defect("O2")
    def test_existing_text_is_not_doubled(self):
        doc, _language = self.recognise(support.make_pdf(
            self.path("a.pdf"), 1, "Le contrat est valable en Suisse"))
        self.assertEqual(doc[0].get_text().count("contrat"), 1)


class EngineOutputTest(unittest.TestCase):
    def test_table_columns(self):
        table = "level\tleft\tconf\ttext\r\n4\t10\t-1\n5\t12\t96.5\tété\n\n"
        self.assertEqual(ocr._columns(table), {
            "level": [4, 5], "left": [10, 12], "conf": [-1, 96.5], "text": ["", "été"]})


class LanguageTest(unittest.TestCase):
    def test_detection(self):
        self.assertEqual(ocr._detect_language(
            "Le contrat de bail est valable pendant cinq ans"), "fra")
        self.assertEqual(ocr._detect_language(
            "Der Vertrag ist für fünf Jahre gültig und wird verlängert"), "deu")
        self.assertIsNone(ocr._detect_language("abc"))


if __name__ == "__main__":
    unittest.main()
