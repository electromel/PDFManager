"""Couche de texte invisible : alphabets, place des mots, structure des pages."""

import unittest

import pymupdf

from support import FileCase, make_scan

from pdf_manager.core import document, text_layer
from pdf_manager.core.ocr_layer import Layer, Line


def line(text, left=60, bottom=100, width=200, height=12, slope=0.0) -> Line:
    """Une ligne en coordonnées de la page affichée, mots répartis sur `width`."""
    step, words, at = width / len(text), [], 0
    for word in text.split(" "):
        words.append((word, at * step, (at + len(word)) * step))
        at += len(word) + 1
    return Line(words, height, pymupdf.Matrix(1, slope, slope, -1, left, bottom))


class LayerTest(FileCase):
    def page(self, *lines, prepare=None):
        """Page numérisée où ces lignes ont été ajoutées, puis enregistrée."""
        doc = pymupdf.open(make_scan(self.path("a.pdf")))
        if prepare:
            prepare(doc, doc[0])
        Layer(doc).add(doc[0], lines)
        back = document.open_bytes(document.to_bytes(doc))
        doc.close()
        self.addCleanup(back.close)
        return back[0]

    def shown(self, page):
        """Mots et emplacements, tels que la page s'affiche."""
        words = pymupdf.TextPage(page.get_displaylist().get_textpage(0)).extractWORDS()
        return {word[4]: pymupdf.Rect(word[:4]) for word in words}

    def assertPlaced(self, box, expected, delta=0.6):
        for side, value in zip(box, expected):
            self.assertAlmostEqual(side, value, delta=delta)

    def test_every_alphabet(self):
        texts = ["café naïve à été", "l’œuvre coûte 12 € – cœur", "Привет мир",
                 "Ελληνικά", "Zażółć gęślą", "你好", "Tiếng Việt"]
        page = self.page(*(line(text, bottom=100 + 30 * i)
                           for i, text in enumerate(texts)))
        self.assertEqual(page.get_text().splitlines(), texts)
        self.assertEqual(text_layer.find(page.get_text(), "coeur")[0], 1)

    def test_right_to_left(self):
        """Le premier mot lu est à droite de la ligne."""
        words = [("العقد", 100, 150), ("صالح", 50, 90)]
        page = self.page(Line(words, 12, pymupdf.Matrix(1, 0, 0, -1, 60, 100)))
        self.assertEqual(page.get_text().strip(), "العقد صالح")
        self.assertPlaced(self.shown(page)["العقد"], (160, 88, 210, 100))

    def test_words_cover_their_image(self):
        page = self.page(line("Texte plutôt long", width=170))
        words = self.shown(page)
        self.assertPlaced(words["Texte"], (60, 88, 110, 100))
        self.assertPlaced(words["plutôt"], (120, 88, 180, 100))
        self.assertPlaced(words["long"], (190, 88, 230, 100))

    def test_invisible(self):
        before = pymupdf.open(make_scan(self.path("b.pdf")))
        self.addCleanup(before.close)
        page = self.page(line("Texte invisible"))
        self.assertEqual(page.get_pixmap().samples, before[0].get_pixmap().samples)

    def test_crooked_line(self):
        """La couche suit une page numérisée de travers."""
        page = self.page(line("début fin", width=400, slope=0.05))
        words = self.shown(page)
        self.assertAlmostEqual(words["fin"].y1 - words["début"].y1, 0.05 * 266, delta=8)
        self.assertEqual(page.get_text().strip(), "début fin")

    def test_turned_and_cropped_pages(self):
        for crop in (None, (30, 20, 560, 700)):
            for rotation in (0, 90, 180, 270):
                with self.subTest(crop=crop, rotation=rotation):
                    def prepare(_doc, page):
                        if crop:
                            page.set_cropbox(crop)
                        page.set_rotation(rotation)
                    page = self.page(line("Bonjour", width=70), prepare=prepare)
                    self.assertEqual(page.rotation, rotation)
                    self.assertPlaced(self.shown(page)["Bonjour"], (60, 88, 130, 100))

    def test_contents_left_in_a_mess(self):
        """Un contenu qui laisse une échelle derrière lui ne déplace pas le texte."""
        def prepare(doc, page):
            content = page.get_contents()[0]
            doc.update_stream(content, doc.xref_stream(content) + b"\nq 3 0 0 3 9 9 cm\n")
        page = self.page(line("Bonjour", width=70), prepare=prepare)
        self.assertPlaced(self.shown(page)["Bonjour"], (60, 88, 130, 100))

    def test_inherited_resources(self):
        """Des ressources communes à plusieurs pages restent trouvées."""
        def prepare(doc, page):
            parent = int(doc.xref_get_key(page.xref, "Parent")[1].split()[0])
            doc.xref_set_key(parent, "Resources",
                             doc.xref_get_key(page.xref, "Resources")[1])
            doc.xref_set_key(page.xref, "Resources", "null")
        page = self.page(line("Bonjour"), prepare=prepare)
        self.assertEqual(page.get_text().strip(), "Bonjour")
        self.assertEqual(len(page.get_images()), 1)
        self.assertGreater(len(set(page.get_pixmap(dpi=30).samples)), 2)

    def test_resources_in_their_own_objects(self):
        def prepare(doc, page):
            page.insert_text((60, 300), "Tampon")
            for owner, key in ((page.xref, "Resources"), (None, "Font")):
                owner = owner or int(doc.xref_get_key(page.xref, "Resources")[1].split()[0])
                kind, value = doc.xref_get_key(owner, key)
                if kind == "dict":
                    apart = doc.get_new_xref()
                    doc.update_object(apart, value)
                    doc.xref_set_key(owner, key, f"{apart} 0 R")
        page = self.page(line("Bonjour"), prepare=prepare)
        self.assertEqual(page.get_text().split(), ["Tampon", "Bonjour"])

    def test_one_font_for_the_whole_document(self):
        doc = pymupdf.open()
        self.addCleanup(doc.close)
        layer = Layer(doc)
        for number in range(3):
            layer.add(doc.new_page(), [line(f"Page {number}")])
        self.assertEqual([page.get_text().strip() for page in doc],
                         ["Page 0", "Page 1", "Page 2"])
        self.assertEqual(len({font[0] for page in doc for font in page.get_fonts()}), 1)


if __name__ == "__main__":
    unittest.main()
