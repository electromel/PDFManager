"""Opérations sur les PDF : pages, fusion, recherche, annotations, cases."""

import unittest

import fitz

import support
from support import (
    PASSWORD, FileCase, add_field, added_texts, describe, make_encrypted,
    make_pdf, make_rich_pdf, make_scan, page_texts,
)

from pdf_manager import pdf_ops


class PagesTest(FileCase):
    def setUp(self):
        super().setUp()
        self.source = make_pdf(self.path("a.pdf"))

    def test_rotate_then_save(self):
        with fitz.open(self.source) as doc:
            pdf_ops.rotate_doc_pages(doc, [0, 2], 90)
            pdf_ops.rotate_doc_pages(doc, [2], 270)
            pdf_ops.save_compressed(doc, self.path("out.pdf"))
        with fitz.open(self.path("out.pdf")) as doc:
            self.assertEqual([page.rotation for page in doc], [90, 0, 0])

    def test_delete(self):
        with fitz.open(self.source) as doc:
            pdf_ops.delete_doc_pages(doc, [0, 2, 2, 99])
            self.assertEqual([page.get_text()[:6] for page in doc], ["Page 2"])

    def test_copy_paste(self):
        with fitz.open(self.source) as doc:
            data = pdf_ops.copy_pages_to_bytes(doc, [0, 2])
            self.assertEqual(pdf_ops.paste_pages_from_bytes(doc, data, 1), 2)
            self.assertEqual([page.get_text()[:6] for page in doc],
                             ["Page 1", "Page 1", "Page 3", "Page 2", "Page 3"])

    def test_page_count_and_protection(self):
        locked = make_encrypted(self.path("enc.pdf"))
        self.assertTrue(pdf_ops.is_password_protected(locked))
        self.assertFalse(pdf_ops.is_password_protected(self.source))
        self.assertEqual(pdf_ops.page_count(self.source), 3)
        self.assertEqual(pdf_ops.page_count(locked), 0)
        self.assertEqual(pdf_ops.page_count(self.path("absent.pdf")), 0)

    def test_thumbnail(self):
        png = pdf_ops.render_first_page_png(self.source, max_size=100)
        image = fitz.Pixmap(png)
        self.assertEqual(max(image.width, image.height), 100)
        self.assertIsNone(pdf_ops.render_first_page_png(self.path("absent.pdf")))


class MergeTest(FileCase):
    def test_order_and_destination_among_sources(self):
        first = make_pdf(self.path("a.pdf"), 2, "A{n}")
        second = make_pdf(self.path("b.pdf"), 1, "B{n}")
        pdf_ops.merge_files([second, first], first)
        self.assertEqual(page_texts(first), ["B1", "A1", "A2"])
        self.assertEqual(self.files(), ["a.pdf", "b.pdf"])

    @support.known_defect("D4")
    def test_merge_keeps_bookmarks_and_attachments(self):
        first = make_rich_pdf(self.path("a.pdf"))
        second = make_rich_pdf(self.path("b.pdf"))
        pdf_ops.merge_files([first, second], self.path("out.pdf"))
        merged = describe(self.path("out.pdf"))
        self.assertGreaterEqual(merged["signets"], 6)
        self.assertEqual(merged["pièces jointes"], 2)
        self.assertEqual(merged["liens internes"], 2)

    def test_unreadable_source_leaves_nothing(self):
        make_pdf(self.path("a.pdf"))
        with self.assertRaises(Exception):
            pdf_ops.merge_files([self.path("a.pdf"), self.path("absent.pdf")],
                                self.path("out.pdf"))
        self.assertEqual(self.files(), ["a.pdf"])


class SearchTest(FileCase):
    def test_case_is_ignored(self):
        found = pdf_ops.search_in_file(make_pdf(self.path("a.pdf")), "WORLD")
        self.assertEqual(found["pages"], [1, 2, 3])

    def test_scan_has_no_text(self):
        found = pdf_ops.search_in_file(make_scan(self.path("a.pdf")), "contrat")
        self.assertEqual((found["pages"], found["has_text"]), ([], False))

    @support.known_defect("U7")
    def test_words_split_over_two_lines(self):
        with fitz.open() as doc:
            doc.new_page().insert_text((72, 72), "le contrat de bail\ncommercial")
            doc.save(self.path("a.pdf"))
        found = pdf_ops.search_in_file(self.path("a.pdf"), "bail commercial")
        self.assertEqual(found["pages"], [1])

    @support.known_defect("U8")
    def test_protected_document_is_not_called_a_scan(self):
        found = pdf_ops.search_in_file(make_encrypted(self.path("a.pdf")), "x")
        self.assertTrue(found.get("locked"))


class AnnotationTest(FileCase):
    """Annotations sur une page droite et sur une page pivotée : les
    coordonnées reçues sont toujours celles de la page affichée."""

    def setUp(self):
        super().setUp()
        self.doc = fitz.open(make_pdf(self.path("a.pdf"), 4))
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
                info = pdf_ops.add_text_box(self.doc, index, (50, 300), "Bonjour é",
                                            font="tiro", size=18, color=(1, 0, 0),
                                            fill=(1, 1, 1))
                self.assertNear(info["rect"][:2], (50, 300))
                hit = pdf_ops.annot_at(self.doc, index, (60, 310))
                self.assertEqual((hit["text"], hit["font"], hit["size"]),
                                 ("Bonjour é", "tiro", 18))
                self.assertEqual((hit["color"], hit["fill"]), ((1, 0, 0), (1, 1, 1)))
                fresh = pdf_ops.update_text_box(self.doc, index, hit["xref"], "Salut")
                self.assertNear(fresh["rect"][:2], (50, 300))
                self.assertEqual(added_texts(self.doc)[index], "Salut")

    def test_blank_text_is_not_added(self):
        self.assertIsNone(pdf_ops.add_text_box(self.doc, 0, (50, 50), " \n "))

    def test_text_stays_inside_the_page(self):
        info = pdf_ops.add_text_box(self.doc, 0, (590, 840), "Débordement")
        self.assertIn(info["rect"], self.doc[0].rect)

    def test_highlight_text_or_zone(self):
        word = self.doc[0].search_for("hello")[0]
        self.assertEqual(pdf_ops.highlight_zone(self.doc, 0, word), "texte")
        self.assertEqual(pdf_ops.highlight_zone(self.doc, 0, (60, 400, 200, 450)), "zone")
        self.assertEqual(pdf_ops.annot_at(self.doc, 0, word.tl + (5, 5))["family"],
                         "highlight")

    def test_marker_stroke(self):
        pdf_ops.highlight_stroke(self.doc, 1, [(100, 100), (150, 105), (200, 100)])
        self.assertEqual(pdf_ops.annot_at(self.doc, 1, (150, 103))["family"], "highlight")

    def test_every_shape_lands_where_drawn(self):
        for index in range(4):
            for kind in ("ink", "line", "arrow", "rect", "ellipse"):
                with self.subTest(page=index, kind=kind):
                    pdf_ops.add_drawing(self.doc, index, kind, [(200, 300), (260, 340)])
                    info = pdf_ops.annot_at(self.doc, index, (230, 320))
                    self.assertEqual(info["family"], "draw")
                    self.assertNear(info["rect"], (200, 300, 260, 340), delta=14)
                    self.assertTrue(pdf_ops.delete_annot(self.doc, index, info["xref"]))

    def test_move_every_family(self):
        def text(i): pdf_ops.add_text_box(self.doc, i, (200, 300), "Texte à déplacer")
        def ink(i): pdf_ops.add_drawing(self.doc, i, "ink", [(200, 300), (240, 330), (280, 300)])
        def arrow(i): pdf_ops.add_drawing(self.doc, i, "arrow", [(200, 300), (280, 340)])
        def zone(i): pdf_ops.highlight_zone(self.doc, i, (200, 300, 280, 340))
        for index in range(4):
            for create in (text, ink, arrow, zone):
                with self.subTest(page=index, kind=create.__name__):
                    create(index)
                    before = pdf_ops.annot_at(self.doc, index, (230, 312))
                    after = pdf_ops.move_annot(self.doc, index, before["xref"], 40, 60)
                    self.assertEqual(after["family"], before["family"])
                    self.assertNear(after["rect"],
                                    before["rect"] + (40, 60, 40, 60), delta=6)
                    pdf_ops.delete_annot(self.doc, index, after["xref"])

    def test_move_highlighted_words(self):
        word = self.doc[0].search_for("hello")[0]
        pdf_ops.highlight_zone(self.doc, 0, word)
        before = pdf_ops.annot_at(self.doc, 0, word.tl + (5, 5))
        after = pdf_ops.move_annot(self.doc, 0, before["xref"], 0, 100)
        self.assertNear(after["rect"], before["rect"] + (0, 100, 0, 100))

    def test_style_change(self):
        pdf_ops.add_drawing(self.doc, 0, "rect", [(200, 300), (260, 340)],
                            color=(1, 0, 0), width=2, fill=(0, 1, 0))
        xref = pdf_ops.annot_at(self.doc, 0, (230, 320))["xref"]
        style = pdf_ops.annot_style(self.doc, 0, xref)
        self.assertEqual((style["color"], style["fill"], style["width"]),
                         ((1, 0, 0), (0, 1, 0), 2))
        pdf_ops.set_annot_style(self.doc, 0, xref, color=(0, 0, 1), width=4)
        style = pdf_ops.annot_style(self.doc, 0, xref)
        self.assertEqual((style["color"], style["fill"], style["width"]),
                         ((0, 0, 1), (0, 1, 0), 4))
        pdf_ops.set_annot_style(self.doc, 0, xref, fill=None)
        self.assertIsNone(pdf_ops.annot_style(self.doc, 0, xref)["fill"])

    def test_remove_one_family_only(self):
        pdf_ops.highlight_zone(self.doc, 0, (60, 60, 200, 90))
        pdf_ops.add_drawing(self.doc, 0, "rect", [(100, 100), (200, 160)])
        pdf_ops.add_text_box(self.doc, 0, (50, 300), "note")
        self.assertEqual(pdf_ops.remove_annots(self.doc, [0, 1], ("draw",)), 1)
        self.assertEqual(pdf_ops.remove_annots(self.doc, [0, 1], ("draw",)), 0)
        self.assertEqual(pdf_ops.remove_annots(self.doc, [0], ("text", "highlight")), 2)

    def test_foreign_annotations_are_left_alone(self):
        self.doc[0].add_text_annot((100, 100), "note d'un collègue").set_info(
            subject="Révision")
        self.assertIsNone(pdf_ops.annot_at(self.doc, 0, (105, 105)))
        self.assertEqual(pdf_ops.remove_annots(
            self.doc, [0], ("text", "draw", "highlight")), 0)

    def test_unknown_annotation(self):
        self.assertFalse(pdf_ops.delete_annot(self.doc, 0, 99999))
        self.assertIsNone(pdf_ops.move_annot(self.doc, 0, 99999, 5, 5))
        self.assertIsNone(pdf_ops.set_annot_style(self.doc, 0, 99999, width=3))
        self.assertIsNone(pdf_ops.update_text_box(self.doc, 0, 99999, "x"))


class TextSelectionTest(FileCase):
    def setUp(self):
        super().setUp()
        self.doc = fitz.open(make_pdf(self.path("a.pdf")))
        self.addCleanup(self.doc.close)
        self.word = self.doc[0].search_for("hello world")[0]
        self.middle = (self.word.y0 + self.word.y1) / 2

    def test_select_and_highlight(self):
        start = (self.word.x0 + 1, self.middle)
        stop = (self.word.x1 - 1, self.middle + 2)
        found = pdf_ops.select_text(self.doc, 0, start, stop)
        self.assertEqual(found["text"].strip(), "hello world")
        self.assertEqual(len(found["rects"]), 1)
        self.assertEqual(pdf_ops.highlight_selection(self.doc, 0, start, stop), 1)

    @support.known_defect("U18")
    def test_drag_along_one_line_in_any_direction(self):
        left, right = self.word.x0 + 1, self.word.x1 - 1
        for x0, x1 in ((left, right), (right, left)):
            for drift in (-3, 0, 3):
                with self.subTest(x0=x0, drift=drift):
                    found = pdf_ops.select_text(self.doc, 0, (x0, self.middle),
                                                (x1, self.middle + drift))
                    self.assertEqual(found["text"].strip(), "hello world")
                    self.assertEqual(len(found["rects"]), 1)

    def test_scan_has_nothing_to_select(self):
        with fitz.open(make_scan(self.path("scan.pdf"))) as doc:
            self.assertFalse(pdf_ops.has_text_layer(doc, 0))
            self.assertEqual(pdf_ops.select_text(doc, 0, (50, 50), (400, 200)),
                             {"text": "", "rects": []})
            self.assertEqual(pdf_ops.highlight_selection(doc, 0, (50, 50), (400, 200)), 0)


class CheckboxTest(FileCase):
    def test_form_box_toggles_and_is_saved(self):
        with fitz.open() as doc:
            page = doc.new_page()
            add_field(page, "accord", (100, 100, 118, 118), checkbox=True)
            page.set_rotation(90)
            view = fitz.Rect(100, 100, 118, 118) * page.rotation_matrix
            centre = ((view.x0 + view.x1) / 2, (view.y0 + view.y1) / 2)
            box = pdf_ops.checkbox_at(doc, 0, centre)
            self.assertEqual((box["name"], box["checked"]), ("accord", False))
            self.assertIs(pdf_ops.toggle_checkbox(doc, 0, box["xref"]), True)
            self.assertTrue(pdf_ops.checkbox_at(doc, 0, centre)["checked"])
            self.assertIs(pdf_ops.toggle_checkbox(doc, 0, box["xref"]), False)
            self.assertIsNone(pdf_ops.checkbox_at(doc, 0, (5, 5)))
            self.assertEqual(pdf_ops.count_checkboxes(doc, 0), 1)

    def test_drawn_mark(self):
        with fitz.open(make_scan(self.path("a.pdf"))) as doc:
            pdf_ops.add_check_mark(doc, 0, (100, 100, 118, 118))
            self.assertEqual(pdf_ops.annot_at(doc, 0, (109, 110))["family"], "draw")


if __name__ == "__main__":
    unittest.main()
