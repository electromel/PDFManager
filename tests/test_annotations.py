"""Annotations, texte des pages, cases à cocher."""

import unittest

import pymupdf

import support
from support import (
    FileCase, add_field, added_texts, make_encrypted, make_pdf, make_scan,
)

from pdf_manager.core import annotations, forms, text_layer


class SearchTest(FileCase):
    def test_case_is_ignored(self):
        found = text_layer.search_file(make_pdf(self.path("a.pdf")), "WORLD")
        self.assertEqual(found["pages"], [1, 2, 3])

    def test_scan_has_no_text(self):
        found = text_layer.search_file(make_scan(self.path("a.pdf")), "contrat")
        self.assertEqual((found["pages"], found["has_text"]), ([], False))

    @support.known_defect("U7")
    def test_words_split_over_two_lines(self):
        with pymupdf.open() as doc:
            doc.new_page().insert_text((72, 72), "le contrat de bail\ncommercial")
            doc.save(self.path("a.pdf"))
        found = text_layer.search_file(self.path("a.pdf"), "bail commercial")
        self.assertEqual(found["pages"], [1])

    @support.known_defect("U8")
    def test_protected_document_is_not_called_a_scan(self):
        found = text_layer.search_file(make_encrypted(self.path("a.pdf")), "x")
        self.assertTrue(found.get("locked"))


class AnnotationTest(FileCase):
    """Annotations sur une page droite et sur une page pivotée : les
    coordonnées reçues sont toujours celles de la page affichée."""

    def setUp(self):
        super().setUp()
        self.doc = pymupdf.open(make_pdf(self.path("a.pdf"), 4))
        for index, rotation in enumerate((0, 90, 180, 270)):
            self.doc[index].set_rotation(rotation)
        self.addCleanup(self.doc.close)

    def assertNear(self, rect, expected, delta=3.0):
        for value, wanted in zip(rect, expected):
            self.assertAlmostEqual(value, wanted, delta=delta,
                                   msg=f"{rect} au lieu de {expected}")

    def test_text_roundtrip(self):
        for index in range(4):
            with self.subTest(page=index):
                info = annotations.add_text_box(self.doc, index, (50, 300), "Bonjour é",
                                            font="tiro", size=18, color=(1, 0, 0),
                                            fill=(1, 1, 1))
                self.assertNear(info["rect"][:2], (50, 300))
                hit = annotations.annot_at(self.doc, index, (60, 310))
                self.assertEqual((hit["text"], hit["font"], hit["size"]),
                                 ("Bonjour é", "tiro", 18))
                self.assertEqual((hit["color"], hit["fill"]), ((1, 0, 0), (1, 1, 1)))
                fresh = annotations.update_text_box(self.doc, index, hit["xref"], "Salut")
                self.assertNear(fresh["rect"][:2], (50, 300))
                self.assertEqual(added_texts(self.doc)[index], "Salut")

    def test_blank_text_is_not_added(self):
        self.assertIsNone(annotations.add_text_box(self.doc, 0, (50, 50), " \n "))

    def test_text_stays_inside_the_page(self):
        info = annotations.add_text_box(self.doc, 0, (590, 840), "Débordement")
        self.assertIn(info["rect"], self.doc[0].rect)

    def test_highlight_text_or_zone(self):
        word = self.doc[0].search_for("hello")[0]
        self.assertEqual(annotations.highlight_zone(self.doc, 0, word), "texte")
        self.assertEqual(annotations.highlight_zone(self.doc, 0, (60, 400, 200, 450)), "zone")
        self.assertEqual(annotations.annot_at(self.doc, 0, word.tl + (5, 5))["family"],
                         "highlight")

    def test_marker_stroke(self):
        annotations.highlight_stroke(self.doc, 1, [(100, 100), (150, 105), (200, 100)])
        self.assertEqual(annotations.annot_at(self.doc, 1, (150, 103))["family"], "highlight")

    def test_every_shape_lands_where_drawn(self):
        for index in range(4):
            for kind in ("ink", "line", "arrow", "rect", "ellipse"):
                with self.subTest(page=index, kind=kind):
                    annotations.add_drawing(self.doc, index, kind, [(200, 300), (260, 340)])
                    info = annotations.annot_at(self.doc, index, (230, 320))
                    self.assertEqual(info["family"], "draw")
                    self.assertNear(info["rect"], (200, 300, 260, 340), delta=14)
                    self.assertTrue(annotations.delete_annot(self.doc, index, info["xref"]))

    def test_move_every_family(self):
        def text(i): annotations.add_text_box(self.doc, i, (200, 300), "Texte à déplacer")
        def ink(i): annotations.add_drawing(self.doc, i, "ink", [(200, 300), (240, 330), (280, 300)])
        def arrow(i): annotations.add_drawing(self.doc, i, "arrow", [(200, 300), (280, 340)])
        def zone(i): annotations.highlight_zone(self.doc, i, (200, 300, 280, 340))
        for index in range(4):
            for create in (text, ink, arrow, zone):
                with self.subTest(page=index, kind=create.__name__):
                    create(index)
                    before = annotations.annot_at(self.doc, index, (230, 312))
                    after = annotations.move_annot(self.doc, index, before["xref"], 40, 60)
                    self.assertEqual(after["family"], before["family"])
                    self.assertNear(after["rect"],
                                    before["rect"] + (40, 60, 40, 60), delta=6)
                    annotations.delete_annot(self.doc, index, after["xref"])

    def test_move_highlighted_words(self):
        word = self.doc[0].search_for("hello")[0]
        annotations.highlight_zone(self.doc, 0, word)
        before = annotations.annot_at(self.doc, 0, word.tl + (5, 5))
        after = annotations.move_annot(self.doc, 0, before["xref"], 0, 100)
        self.assertNear(after["rect"], before["rect"] + (0, 100, 0, 100))

    def test_style_change(self):
        annotations.add_drawing(self.doc, 0, "rect", [(200, 300), (260, 340)],
                            color=(1, 0, 0), width=2, fill=(0, 1, 0))
        xref = annotations.annot_at(self.doc, 0, (230, 320))["xref"]
        style = annotations.annot_style(self.doc, 0, xref)
        self.assertEqual((style["color"], style["fill"], style["width"]),
                         ((1, 0, 0), (0, 1, 0), 2))
        annotations.set_annot_style(self.doc, 0, xref, color=(0, 0, 1), width=4)
        style = annotations.annot_style(self.doc, 0, xref)
        self.assertEqual((style["color"], style["fill"], style["width"]),
                         ((0, 0, 1), (0, 1, 0), 4))
        annotations.set_annot_style(self.doc, 0, xref, fill=None)
        self.assertIsNone(annotations.annot_style(self.doc, 0, xref)["fill"])

    def test_remove_one_family_only(self):
        annotations.highlight_zone(self.doc, 0, (60, 60, 200, 90))
        annotations.add_drawing(self.doc, 0, "rect", [(100, 100), (200, 160)])
        annotations.add_text_box(self.doc, 0, (50, 300), "note")
        self.assertEqual(annotations.remove_annots(self.doc, [0, 1], ("draw",)), 1)
        self.assertEqual(annotations.remove_annots(self.doc, [0, 1], ("draw",)), 0)
        self.assertEqual(annotations.remove_annots(self.doc, [0], ("text", "highlight")), 2)

    def test_foreign_annotations_are_left_alone(self):
        self.doc[0].add_text_annot((100, 100), "note d'un collègue").set_info(
            subject="Révision")
        self.assertIsNone(annotations.annot_at(self.doc, 0, (105, 105)))
        self.assertEqual(annotations.remove_annots(
            self.doc, [0], ("text", "draw", "highlight")), 0)

    def test_unknown_annotation(self):
        self.assertFalse(annotations.delete_annot(self.doc, 0, 99999))
        self.assertIsNone(annotations.move_annot(self.doc, 0, 99999, 5, 5))
        self.assertIsNone(annotations.annot_style(self.doc, 0, 99999))
        self.assertFalse(annotations.set_annot_style(self.doc, 0, 99999, width=3))
        self.assertIsNone(annotations.update_text_box(self.doc, 0, 99999, "x"))


class TextSelectionTest(FileCase):
    def setUp(self):
        super().setUp()
        self.doc = pymupdf.open(make_pdf(self.path("a.pdf")))
        self.addCleanup(self.doc.close)
        self.word = self.doc[0].search_for("hello world")[0]
        self.middle = (self.word.y0 + self.word.y1) / 2

    def test_select_and_highlight(self):
        start = (self.word.x0 + 1, self.middle)
        stop = (self.word.x1 - 1, self.middle + 2)
        found = text_layer.select(self.doc, 0, start, stop)
        self.assertEqual(found["text"].strip(), "hello world")
        self.assertEqual(len(found["rects"]), 1)
        self.assertEqual(annotations.highlight_selection(self.doc, 0, start, stop), 1)

    @support.known_defect("U18")
    def test_drag_along_one_line_in_any_direction(self):
        left, right = self.word.x0 + 1, self.word.x1 - 1
        for x0, x1 in ((left, right), (right, left)):
            for drift in (-3, 0, 3):
                with self.subTest(x0=x0, drift=drift):
                    found = text_layer.select(self.doc, 0, (x0, self.middle),
                                                (x1, self.middle + drift))
                    self.assertEqual(found["text"].strip(), "hello world")
                    self.assertEqual(len(found["rects"]), 1)

    def test_scan_has_nothing_to_select(self):
        with pymupdf.open(make_scan(self.path("scan.pdf"))) as doc:
            self.assertFalse(text_layer.exists(doc, 0))
            self.assertEqual(text_layer.select(doc, 0, (50, 50), (400, 200)),
                             {"text": "", "rects": []})
            self.assertEqual(annotations.highlight_selection(doc, 0, (50, 50), (400, 200)), 0)


class CheckboxTest(FileCase):
    def test_form_box_toggles_and_is_saved(self):
        with pymupdf.open() as doc:
            page = doc.new_page()
            add_field(page, "accord", (100, 100, 118, 118), checkbox=True)
            page.set_rotation(90)
            view = pymupdf.Rect(100, 100, 118, 118) * page.rotation_matrix
            centre = ((view.x0 + view.x1) / 2, (view.y0 + view.y1) / 2)
            box = forms.checkbox_at(doc, 0, centre)
            self.assertEqual((box["name"], box["checked"]), ("accord", False))
            for checked in (True, False):
                self.assertTrue(forms.set_checkbox(doc, 0, box["xref"], checked))
                self.assertIs(forms.checkbox_at(doc, 0, centre)["checked"], checked)
            self.assertIsNone(forms.checkbox_at(doc, 0, (5, 5)))
            self.assertEqual(forms.count_checkboxes(doc, 0), 1)

    def test_drawn_mark(self):
        with pymupdf.open(make_scan(self.path("a.pdf"))) as doc:
            annotations.add_check_mark(doc, 0, (100, 100, 118, 118))
            self.assertEqual(annotations.annot_at(doc, 0, (109, 110))["family"], "draw")


if __name__ == "__main__":
    unittest.main()
