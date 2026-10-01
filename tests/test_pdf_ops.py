"""Tests des opérations PDF (sans interface). Lancer : python -m unittest discover tests"""

import gc
import os
import sys
import tempfile
import unittest

import fitz

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from pdf_manager import optimize, pdf_ops  # noqa: E402


def make_pdf(path, pages=3, rotate_second=False):
    doc = fitz.open()
    for i in range(pages):
        page = doc.new_page()
        page.insert_text((72, 72), f"Hello page {i} world", fontsize=14)
        if rotate_second and i == 1:
            page.set_rotation(90)
    doc.save(path)
    doc.close()


class PdfOpsTest(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.dir = self.tmp.name
        self.src = os.path.join(self.dir, "a.pdf")
        make_pdf(self.src, rotate_second=True)

    def tearDown(self):
        gc.collect()      # les annotations retirées retiennent le fichier (cf. release_document)
        self.tmp.cleanup()

    def test_merge_into_one_of_the_sources(self):
        other = os.path.join(self.dir, "b.pdf")
        make_pdf(other, pages=2)
        pdf_ops.merge_files([self.src, other], self.src)
        with fitz.open(self.src) as doc:
            self.assertEqual(doc.page_count, 5)
        self.assertEqual([f for f in os.listdir(self.dir) if "tmp" in f], [])

    def test_text_annotation_roundtrip_on_rotated_page(self):
        with fitz.open(self.src) as doc:
            info = pdf_ops.add_text_box(doc, 1, (50, 300), "Bonjour é")
            self.assertEqual(info["text"], "Bonjour é")
            hit = pdf_ops.annot_at(doc, 1, (60, 310))
            self.assertEqual(hit["xref"], info["xref"])
            moved = pdf_ops.move_annot(doc, 1, info["xref"], 10, 20)
            self.assertIsNotNone(moved)
            self.assertEqual(pdf_ops.remove_texts(doc, [1]), 1)

    def test_remove_by_family(self):
        with fitz.open(self.src) as doc:
            pdf_ops.highlight_zone(doc, 0, (60, 60, 200, 90))
            pdf_ops.add_drawing(doc, 0, "rect", [(100, 100), (200, 160)])
            self.assertEqual(pdf_ops.remove_drawings(doc, [0]), 1)
            self.assertEqual(pdf_ops.remove_highlights(doc, [0]), 1)

    def test_copy_paste_pages(self):
        with fitz.open(self.src) as doc:
            data = pdf_ops.copy_pages_to_bytes(doc, [0, 2])
            self.assertEqual(pdf_ops.paste_pages_from_bytes(doc, data, 1), 2)
            self.assertEqual(doc.page_count, 5)

    def test_search(self):
        found = pdf_ops.search_in_file(self.src, "WORLD")
        self.assertEqual(found["pages"], [1, 2, 3])

    def test_password_detection(self):
        enc = os.path.join(self.dir, "enc.pdf")
        with fitz.open(self.src) as doc:
            doc.save(enc, encryption=fitz.PDF_ENCRYPT_AES_256,
                     user_pw="x", owner_pw="y")
        self.assertTrue(pdf_ops.is_password_protected(enc))
        self.assertFalse(pdf_ops.is_password_protected(self.src))
        self.assertEqual(pdf_ops.page_count(enc), 0)


class OptimizeTest(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.src = os.path.join(self.tmp.name, "a.pdf")
        make_pdf(self.src)

    def tearDown(self):
        gc.collect()      # les annotations retirées retiennent le fichier (cf. release_document)
        self.tmp.cleanup()

    def test_in_place(self):
        result = optimize.optimize_file(self.src, compress="max",
                                        clean=optimize.DEFAULT_CLEAN)
        self.assertIn(result["status"], ("done", "unchanged"))
        self.assertEqual(pdf_ops.page_count(self.src), 3)

    def test_copy_keeps_original(self):
        out = optimize.copy_path_for(self.src)
        before = os.path.getsize(self.src)
        optimize.optimize_file(self.src, out, compress="strong")
        self.assertEqual(os.path.getsize(self.src), before)
        self.assertTrue(os.path.isfile(out))

    def test_unreadable_file(self):
        bad = os.path.join(self.tmp.name, "bad.pdf")
        with open(bad, "wb") as f:
            f.write(b"%PDF-1.4 garbage")
        self.assertEqual(optimize.optimize_file(bad)["status"], "failed")


if __name__ == "__main__":
    unittest.main()
