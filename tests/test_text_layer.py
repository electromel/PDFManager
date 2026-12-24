"""Texte des pages : sélection à la souris, surlignage, recherche."""

import unittest

import pymupdf

from support import FileCase, make_encrypted, make_pdf, make_scan

from pdf_manager.core import annotations, document, text_layer


class SelectionTest(FileCase):
    """Un titre court, un paragraphe de trois lignes, et une colonne à droite."""

    def setUp(self):
        super().setUp()
        self.doc = pymupdf.open()
        self.addCleanup(self.doc.close)
        page = self.doc.new_page()
        page.insert_text((72, 80), "Titre", fontsize=14)
        for number, text in enumerate(("Le bailleur remet au locataire",
                                       "les locaux décrits ci-dessous", "sans délai.")):
            page.insert_text((72, 120 + 14 * number), text, fontsize=11)
        page.insert_text((330, 120), "Colonne de droite", fontsize=11)

    def select(self, start, stop, rotation=0):
        """Sélectionne entre deux points donnés sur la page droite."""
        page = self.doc[0]
        page.set_rotation(rotation)
        view = [pymupdf.Point(point) * page.rotation_matrix for point in (start, stop)]
        return text_layer.select(text_layer.lines(page), *view)

    def test_along_one_line_in_any_direction(self):
        for start, stop in (((71, 116), (400, 116)), ((400, 116), (71, 116))):
            for drift in (-3, 0, 3):
                for rotation in (0, 90, 180, 270):
                    with self.subTest(start=start, drift=drift, rotation=rotation):
                        found = self.select(start, (stop[0], stop[1] + drift), rotation)
                        self.assertIn("Le bailleur remet au locataire", found["text"])

    def test_part_of_a_word(self):
        page = self.doc[0]
        word = page.search_for("bailleur")[0]
        middle = (word.y0 + word.y1) / 2
        found = self.select((word.x0 - 1, middle), (word.x1 + 1, middle))
        self.assertEqual(found["text"].strip(), "bailleur")
        self.assertAlmostEqual(found["rects"][0].x0, word.x0, delta=4)

    def test_several_lines(self):
        for start, stop in (((71, 116), (300, 144)), ((300, 144), (71, 116))):
            found = self.select(start, stop)
            self.assertEqual(found["text"].splitlines()[-1], "sans délai.")
            self.assertEqual(len(found["rects"]), len(found["text"].splitlines()))

    def test_past_the_end_of_a_title(self):
        """Le geste finit loin à droite du titre, plus près du paragraphe."""
        self.assertEqual(self.select((70, 76), (300, 78))["text"], "Titre")

    def test_columns(self):
        self.assertEqual(self.select((325, 116), (500, 118))["text"], "Colonne de droite")

    def test_empty_area(self):
        self.assertEqual(self.select((100, 500), (300, 600)), {"text": "", "rects": []})
        self.assertEqual(self.select((71, 116), (71.2, 116))["text"], "")

    def test_scan_has_nothing_to_select(self):
        with pymupdf.open(make_scan(self.path("scan.pdf"))) as doc:
            self.assertEqual(text_layer.lines(doc[0]), [])
            self.assertEqual(text_layer.select([], (50, 50), (400, 200)),
                             {"text": "", "rects": []})

    def test_highlight(self):
        for rotation in (0, 90):
            found = self.select((71, 116), (300, 130), rotation)
            count = annotations.highlight_lines(self.doc, 0, found["rects"])
            self.assertEqual(count, 2)
            drawn = [annot.rect * self.doc[0].rotation_matrix
                     for annot in self.doc[0].annots()][-1]
            for rect in found["rects"]:
                self.assertTrue(drawn.contains(rect), f"{drawn} et {rect}")
        self.assertEqual(annotations.highlight_lines(self.doc, 0, []), 0)


class SearchTest(FileCase):
    def search(self, path, query):
        with document.open_file(path) as doc:
            return text_layer.search(doc, query)

    def test_pages_and_extract(self):
        steps = []
        with document.open_file(make_pdf(self.path("a.pdf"))) as doc:
            found = text_layer.search(doc, "WORLD", lambda *step: steps.append(step))
        self.assertEqual([hit["page"] for hit in found["hits"]], [0, 1, 2])
        self.assertEqual(found["hits"][0]["extract"], "Page 1 hello world")
        self.assertEqual(steps[1], (1 / 3, "Page 2 sur 3…"))

    def test_documents_without_a_match(self):
        self.assertEqual(self.search(make_pdf(self.path("a.pdf")), "absent"),
                         {"hits": [], "has_text": True})
        self.assertEqual(self.search(make_scan(self.path("b.pdf")), "contrat"),
                         {"hits": [], "has_text": False})
        with self.assertRaises(document.PasswordError):
            self.search(make_encrypted(self.path("c.pdf")), "x")

    def page(self, *lines):
        """Page contenant ces lignes de texte."""
        doc = pymupdf.open()
        self.addCleanup(doc.close)
        page = doc.new_page()
        for number, line in enumerate(lines):
            top = 72 + 20 * number
            page.insert_htmlbox((72, top, 560, top + 20), line)
        return page

    def test_same_text_written_differently(self):
        page = self.page("Le contrat de bail", "commercial, signé à l’étude,",
                         "prévoit une indem-", "nité hors d’œuvre – voir l’article 12-b")
        for query in ("bail commercial", "BAIL  commercial", "signe a l'etude",
                      "indemnité hors", "indem-nité", "hors d'oeuvre voir",
                      "article 12-B", "mercial, s"):
            with self.subTest(query):
                self.assertEqual(len(text_layer.locate(page, query)), 1)
        for query in ("bail résidentiel", "", " - "):
            with self.subTest(query):
                self.assertEqual(text_layer.locate(page, query), [])

    def test_zones(self):
        """Une zone par ligne, sur la page telle qu'elle s'affiche ; un mot coupé en
        a une de chaque côté de la coupure."""
        page = self.page("Le contrat de bail", "commercial prévoit une indem-",
                         "nité hors du bail")
        for rotation in (0, 90, 180, 270):
            page.set_rotation(rotation)
            for query, words in (("bail commercial", ("bail", "commercial")),
                                 ("une indemnité", ("une indem-", "nité"))):
                with self.subTest(query, rotation=rotation):
                    [zones] = text_layer.locate(page, query)
                    drawn = [page.search_for(word)[0] * page.rotation_matrix
                             for word in words]
                    self.assertEqual(len(zones), 2)
                    for zone, expected in zip(zones, drawn):
                        self.assertLess(abs(zone.x0 - expected.x0)
                                        + abs(zone.y1 - expected.y1), 8)
        self.assertEqual(len(text_layer.locate(page, "bail")), 2)

    def test_page_without_text(self):
        with pymupdf.open(make_scan(self.path("scan.pdf"))) as doc:
            self.assertIsNone(text_layer.locate(doc[0], "contrat"))

    def test_extract(self):
        words = [f"mot{n}" for n in range(40)] + ["mot20"]
        page = self.page(*(" ".join(words[n:n + 8]) for n in range(0, 48, 8)))
        [hit] = text_layer.search(page.parent, "mot20 mot21")["hits"]
        self.assertEqual(hit["count"], 1)
        self.assertTrue(hit["extract"].startswith("… mot14 "), hit["extract"])
        self.assertTrue(hit["extract"].endswith(" mot30 …"), hit["extract"])
        [hit] = text_layer.search(page.parent, "mot20")["hits"]
        self.assertEqual(hit["count"], 2)


if __name__ == "__main__":
    unittest.main()
