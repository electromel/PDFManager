"""Reconnaissance de texte : pages à lire, sens de lecture, vrai moteur Tesseract."""

import os
import unittest
from unittest import mock

import pymupdf

from support import FileCase, make_pdf, make_scan

from pdf_manager.core import document, files, languages, ocr, text_layer

CONTRACT = ("Le contrat de bail commercial est valable\n"
            "pendant cinq ans à compter de la signature")


def hocr(*lines, extra="baseline 0 -5; x_size 25; x_descenders 5") -> str:
    """Réponse de Tesseract : une liste de (texte, cadre, confiance) par ligne."""
    spans = []
    for words in lines:
        boxes = [box for _text, box, _sure in words]
        around = [min(b[0] for b in boxes), min(b[1] for b in boxes),
                  max(b[2] for b in boxes), max(b[3] for b in boxes)]
        inside = "".join(
            f"<span class='ocrx_word' title='bbox {' '.join(map(str, box))}; "
            f"x_wconf {sure}'>{text}</span>" for text, box, sure in words)
        spans.append(f"<span class='ocr_line' title=\"bbox {' '.join(map(str, around))}; "
                     f"{extra}\">{inside}</span>")
    return ('<?xml version="1.0"?><html xmlns="http://www.w3.org/1999/xhtml"><body>'
            f"{''.join(spans)}</body></html>")


class ParsingTest(unittest.TestCase):
    """Ce que l'application retient de la réponse de Tesseract."""

    def parse(self, *lines, **options):
        return ocr._parse(hocr(*lines, **options), pymupdf.Matrix(1, 1))

    def test_line(self):
        (line,), quality = self.parse([("Le", (100, 80, 130, 100), 96),
                                       ("contrat", (140, 80, 230, 105), 87)])
        self.assertEqual(line.words, [("Le", 0, 30), ("contrat", 40, 130)])
        self.assertEqual(line.height, 25)
        # Posée au bas des jambages : 105, ligne de base à -5, jambages de 5.
        self.assertEqual(tuple(line.place), (1, 0, 0, -1, 100, 105))
        self.assertAlmostEqual(quality, (96 * 2 + 87 * 7) / 9)

    def test_uncertain_words_are_dropped(self):
        (line,), quality = self.parse([("sûr", (0, 0, 30, 20), 95),
                                       ("douteux", (40, 0, 99, 20), 12)])
        self.assertEqual([word[0] for word in line.words], ["sûr"])
        self.assertLess(quality, 40)

    def test_text_running_up_the_margin(self):
        words = [("Annexe", (77, 949, 101, 1049), 95), ("au", (84, 909, 101, 939), 96)]
        (line,), quality = self.parse(words, extra="textangle 90; x_size 25; "
                                                   "x_descenders 5")
        self.assertEqual(line.words, [("Annexe", 0, 100), ("au", 110, 140)])
        # La ligne part du bas, vers le haut de la page.
        start = pymupdf.Point(0, 0) * line.place
        end = pymupdf.Point(140, 0) * line.place
        self.assertEqual((start.y, end.y, start.x), (1049, 909, end.x))
        self.assertGreater(quality, 90)

    def test_sideways_page(self):
        """Des lignes plus hautes que larges : même bien lue, la page est de côté."""
        lines, quality = self.parse([("Contrat", (77, 100, 101, 200), 96)],
                                    [("de", (107, 100, 127, 120), 96)])
        self.assertEqual([line.words[0][0] for line in lines], ["de"])
        self.assertLess(quality, 30)

    def test_empty_page(self):
        self.assertEqual(self.parse(), ([], 0.0))


class UnreadTest(FileCase):
    """Quelles pages lire ?"""

    def unread(self, prepare=None, make=make_scan):
        with pymupdf.open(make(self.path("a.pdf"))) as doc:
            if prepare:
                prepare(doc[0])
            return ocr._is_unread(doc[0])

    def test_scans(self):
        self.assertTrue(self.unread())
        self.assertTrue(self.unread(lambda page: page.insert_text((400, 40), "Reçu")))
        self.assertTrue(self.unread(lambda page: page.add_freetext_annot(
            (50, 300, 250, 330), "À relire")))

    def test_pages_already_searchable(self):
        self.assertFalse(self.unread(make=lambda path: make_pdf(path, 1)))
        self.assertFalse(self.unread(lambda page: page.insert_text(
            (72, 100), "Le contrat", render_mode=3)))
        image = pymupdf.Pixmap(pymupdf.csGRAY, (0, 0, 40, 40))
        self.assertFalse(self.unread(
            lambda page: page.insert_image((60, 300, 160, 400), pixmap=image),
            make=lambda path: make_pdf(path, 1)))


#: Dossier de Tesseract, qui a d'autres langues que celles livrées.
MODELS = os.path.join(files.app_folder(), "tesseract", "tessdata")


class EngineCase(FileCase):
    def recognise(self, path, progress=None):
        doc = document.open_file(path)
        self.addCleanup(doc.close)
        return doc, ocr.recognise(doc, progress, download=False)


@unittest.skipUnless(ocr.is_available(), "Tesseract absent")
class EngineTest(EngineCase):
    def test_scan_becomes_searchable(self):
        steps = []
        doc, result = self.recognise(
            make_scan(self.path("a.pdf"), [CONTRACT, "Deuxième page du contrat"]),
            lambda *step: steps.append(step))
        self.assertIn("contrat de bail commercial", doc[0].get_text())
        self.assertIn("page du contrat", doc[1].get_text())
        self.assertEqual({**result, "words": 0}, {
            "pages": 2, "words": 0, "language": "français", "missing": ""})
        self.assertEqual(result["words"], len(doc[0].get_text().split())
                         + len(doc[1].get_text().split()))
        self.assertEqual(ocr.remark(result), "")
        self.assertEqual(steps[-1], (1.0, "2 page(s) lue(s) sur 2…"))

    def test_text_is_where_the_image_shows_it(self):
        for rotation in (0, 90):
            with self.subTest(rotation):
                doc, _result = self.recognise(
                    make_scan(self.path("a.pdf"), [CONTRACT], rotation=rotation))
                (word,) = [word for word in doc[0].get_text("words")
                           if word[4] == "commercial"]
                source = pymupdf.open()
                source.new_page().insert_text((72, 100), CONTRACT, fontsize=16)
                (true,) = source[0].search_for("commercial")
                source.close()
                for side, expected in zip(word[:4], true):
                    self.assertAlmostEqual(side, expected, delta=6)

    def test_pages_scanned_the_wrong_way(self):
        """À l'envers ou de côté : le texte est lu, et posé dans son sens."""
        source = pymupdf.open(make_scan(self.path("a.pdf"), [CONTRACT]))
        doc = pymupdf.open()
        for angle in (90, 180, 270):
            side = angle % 180 == 90
            page = doc.new_page(width=842 if side else 595, height=595 if side else 842)
            page.show_pdf_page(page.rect, source, 0, rotate=angle)
        doc.save(self.path("b.pdf"))
        source.close()
        doc.close()
        doc, result = self.recognise(self.path("b.pdf"))
        self.assertEqual(result["language"], "français")
        for page, axis in zip(doc, ((0, -1), (-1, 0), (0, 1))):
            self.assertIn("contrat de bail commercial", page.get_text())
            for line in text_layer.lines(page):
                for along, expected in zip(line.axis, axis):
                    self.assertAlmostEqual(along, expected, delta=0.05)


@unittest.skipUnless(ocr.is_available(), "Tesseract absent")
class SpecialDocumentTest(EngineCase):
    def test_existing_text_is_not_doubled(self):
        doc, result = self.recognise(make_pdf(self.path("a.pdf"), 1, "Le contrat"))
        self.assertEqual(doc[0].get_text().split(), ["Le", "contrat"])
        self.assertIn("déjà cherchable", ocr.remark(result))

    def test_stamped_scan(self):
        """Le tampon ajouté au scan reste lisible une seule fois."""
        path = make_scan(self.path("a.pdf"), [CONTRACT])
        with pymupdf.open(path) as doc:
            doc[0].insert_text((300, 60), "Reçu en novembre", fontsize=14)
            doc[0].add_freetext_annot((50, 300, 250, 330), "À relire")
            doc.save(self.path("b.pdf"))
        doc, result = self.recognise(self.path("b.pdf"))
        text = doc[0].get_text()
        self.assertEqual([text.count(word) for word in ("novembre", "relire", "bail")],
                         [1, 1, 1])
        again = ocr.recognise(doc, download=False)
        self.assertEqual((again["pages"], doc[0].get_text()), (0, text))

    def test_nothing_to_read(self):
        doc, result = self.recognise(make_scan(self.path("a.pdf"), [""]))
        self.assertEqual((result["pages"], result["words"]), (1, 0))
        self.assertIn("aucun texte", ocr.remark(result))
        self.assertEqual(doc[0].get_fonts(), [])

    def test_language_without_its_model(self):
        """Hors connexion, l'allemand est lu avec les modèles présents, et c'est dit."""
        path = make_scan(self.path("a.pdf"), [
            "Der Vertrag ist gültig und wird\njedes Jahr um zwölf Monate verlängert"])
        with mock.patch.object(languages, "_folders", lambda: [
                os.path.join(files.app_folder(), "tessdata")]), \
                mock.patch.dict(os.environ, LOCALAPPDATA=self.dir):
            doc, result = self.recognise(path)
        self.assertIn("Vertrag", doc[0].get_text())
        self.assertEqual((result["language"], result["missing"]), ("allemand",) * 2)
        self.assertIn("document en allemand", ocr.remark(result))

    @unittest.skipUnless(languages.present(MODELS, ["deu", "eng", "fra"]) ==
                         ["deu", "eng", "fra"], "modèle allemand absent")
    def test_another_language(self):
        """Un document en allemand est relu avec le modèle allemand."""
        path = make_scan(self.path("a.pdf"), [
            "Der Vertrag ist gültig und wird\njedes Jahr um zwölf Monate verlängert"] * 4)
        engines = []
        run = ocr._Reader._run

        def spy(reader, image):
            engines.append(reader._command[4])
            return run(reader, image)
        with mock.patch.object(ocr._Reader, "_run", spy), \
                mock.patch.object(languages, "prepare", lambda *_a: MODELS):
            doc, result = self.recognise(path)
        self.assertEqual(engines, ["eng+fra"] * 3 + ["deu+eng"] * 4)
        self.assertEqual((result["language"], result["missing"]), ("allemand", ""))
        for page in doc:
            self.assertEqual(page.get_text().count("Vertrag"), 1)
            self.assertIn("zwölf Monate verlängert", page.get_text())

    def test_huge_page(self):
        doc = pymupdf.open()
        self.addCleanup(doc.close)
        image, to_page = ocr._photograph(doc.new_page(width=14400, height=14400), 0)
        self.assertLess(len(image), 41_000_000)
        corner = pymupdf.Point(6324, 6324) * to_page
        self.assertAlmostEqual(corner.x, 14400, delta=3)

    def test_nothing_is_written_to_the_disk(self):
        """Une page numérisée ne doit pas traîner dans le dossier temporaire."""
        with mock.patch.dict(os.environ, TEMP=self.dir, TMP=self.dir):
            self.recognise(make_scan(self.path("a.pdf")))
        self.assertEqual(self.files(), ["a.pdf"])

    def test_engine_failure_is_reported(self):
        """Un modèle illisible arrête l'OCR, avec la raison donnée par Tesseract."""
        for code in languages.DEFAULT:
            with open(self.path(f"{code}.traineddata"), "wb") as f:
                f.write(b"abime" * 40_000)
        with mock.patch.object(languages, "_folders", lambda: [self.dir]), \
                self.assertRaisesRegex(RuntimeError, "moteur OCR a échoué"):
            self.recognise(make_scan(self.path("a.pdf")))


if __name__ == "__main__":
    unittest.main()
