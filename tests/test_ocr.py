"""Reconnaissance de texte : vrai moteur Tesseract, et couche de texte posée."""

import os
import unittest

import fitz

import support
from support import FileCase, make_encrypted, make_scan, page_texts

from pdf_manager import ocr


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
        doc = fitz.open()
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
                word = fitz.Rect(page.get_text("words")[0][:4]) * page.rotation_matrix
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
        doc = fitz.open()
        page = doc.new_page()
        ocr._insert_text_layer(page, data, self.ZOOM)
        self.assertEqual(page.get_text().strip(), "sûr")


@unittest.skipUnless(ocr.is_available(), "Tesseract absent")
class EngineTest(FileCase):
    def test_scan_becomes_searchable(self):
        source = make_scan(self.path("a.pdf"), [
            "Le contrat de bail commercial est valable\n"
            "pendant cinq ans à compter de la signature",
            "Deuxième page du contrat"])
        steps = []
        language = ocr.ocr_document(source, self.path("out.pdf"),
                                    progress=lambda *step: steps.append(step))
        first, second = page_texts(self.path("out.pdf"))
        self.assertIn("contrat de bail commercial", first)
        self.assertIn("contrat", second)
        self.assertEqual(language, "fra")
        self.assertEqual(steps[-1][:2], (2, 2))

    def test_cancel_writes_nothing(self):
        source = make_scan(self.path("a.pdf"), ["un", "deux"])
        with self.assertRaises(ocr.OcrCancelled):
            ocr.ocr_document(source, self.path("out.pdf"), cancelled=lambda: True)
        self.assertEqual(self.files(), ["a.pdf"])

    def test_unreadable_and_protected_sources(self):
        with self.assertRaises(Exception):
            ocr.ocr_document(self.path("absent.pdf"), self.path("out.pdf"))
        with self.assertRaises(Exception):
            ocr.ocr_document(make_encrypted(self.path("a.pdf")), self.path("out.pdf"))
        self.assertFalse(os.path.exists(self.path("out.pdf")))

    @support.known_defect("O2")
    def test_existing_text_is_not_doubled(self):
        support.make_pdf(self.path("a.pdf"), 1, "Le contrat est valable en Suisse")
        ocr.ocr_document(self.path("a.pdf"), self.path("out.pdf"))
        self.assertEqual(page_texts(self.path("out.pdf"))[0].count("contrat"), 1)


class LanguageTest(unittest.TestCase):
    def test_detection(self):
        self.assertEqual(ocr._detect_language(
            "Le contrat de bail est valable pendant cinq ans"), "fra")
        self.assertEqual(ocr._detect_language(
            "Der Vertrag ist für fünf Jahre gültig und wird verlängert"), "deu")
        self.assertIsNone(ocr._detect_language("abc"))


if __name__ == "__main__":
    unittest.main()
