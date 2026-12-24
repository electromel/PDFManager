"""Contrôle, réparation, nettoyage et compression."""

import os
import unittest
from unittest import mock

import pymupdf

from support import (
    PASSWORD, FileCase, describe, make_damaged, make_encrypted, make_pdf,
    make_restricted, make_rich_pdf, make_scan, make_signed, page_texts,
)

from pdf_manager.core import document, files, inspection, optimize

DEFAULT_CLEAN = {key: default for key, _label, _hint, default in optimize.CLEAN_OPTIONS}
ALL_CLEAN = dict.fromkeys(DEFAULT_CLEAN, True)


class InspectTest(FileCase):
    def test_healthy_document(self):
        report = inspection.inspect_file(make_rich_pdf(self.path("a.pdf")), deep=True)
        self.assertTrue(report["readable"])
        self.assertEqual(report["page_count"], 3)
        self.assertEqual(report["text_pages"], 3)
        self.assertEqual((report["links"], report["fields"]), (2, 2))
        self.assertEqual(report["embedded_files"], 1)
        self.assertEqual(report["broken_pages"], [])
        self.assertFalse(inspection.needs_repair(report))

    def test_scan_is_reported_as_unsearchable(self):
        report = inspection.inspect_file(make_scan(self.path("a.pdf")))
        self.assertEqual((report["text_pages"], report["images"]), (0, 1))
        self.assertTrue(any("OCR" in issue for issue in report["issues"]))

    def test_unreadable_and_protected(self):
        with open(self.path("bad.pdf"), "wb") as f:
            f.write(b"%PDF-1.4 garbage")
        self.assertFalse(inspection.inspect_file(self.path("bad.pdf"))["readable"])
        report = inspection.inspect_file(make_encrypted(self.path("a.pdf")))
        self.assertTrue(report["locked"])
        limited = inspection.inspect_file(make_restricted(self.path("b.pdf")))
        self.assertFalse(limited["locked"])

    def test_signature_is_reported(self):
        report = inspection.inspect_file(make_signed(self.path("a.pdf")))
        self.assertTrue(report["signed"])
        self.assertTrue(any("signature" in issue for issue in report["issues"]))


class OptimizeTest(FileCase):
    def test_in_place(self):
        path = make_pdf(self.path("a.pdf"))
        result = optimize.optimize_file(path, compress="max",
                                        clean=DEFAULT_CLEAN)
        self.assertIn(result["status"], ("done", "unchanged"))
        self.assertEqual(len(page_texts(path)), 3)
        self.assertEqual(self.files(), ["a.pdf"])

    def test_copy_keeps_original(self):
        path = make_pdf(self.path("a.pdf"))
        with open(path, "rb") as f:
            before = f.read()
        out = files.with_suffix(path, optimize.COPY_SUFFIX)
        result = optimize.optimize_file(path, out, compress="strong")
        with open(path, "rb") as f:
            self.assertEqual(f.read(), before)
        self.assertEqual(result["out_path"], out)
        self.assertTrue(os.path.isfile(out))

    def test_every_level_keeps_the_text(self):
        source = make_rich_pdf(self.path("a.pdf"))
        for level in optimize.COMPRESS_LABELS:
            with self.subTest(level):
                out = self.path(f"{level}.pdf")
                result = optimize.optimize_file(source, out, compress=level)
                self.assertEqual(result["status"], "done")
                self.assertEqual(page_texts(out), page_texts(source))
                self.assertEqual(describe(out), describe(source))

    def test_images_are_downsampled(self):
        source = make_scan(self.path("a.pdf"), dpi=300)
        out = self.path("b.pdf")
        result = optimize.optimize_file(source, out, compress="max")
        self.assertLess(result["size_after"], result["size_before"] / 2)
        self.assertTrue(any("image recompressée" in a for a in result["actions"]))

    def test_default_cleaning_keeps_useful_content(self):
        source, out = make_rich_pdf(self.path("a.pdf")), self.path("b.pdf")
        optimize.optimize_file(source, out, clean=DEFAULT_CLEAN)
        after = describe(out)
        for key in ("signets", "liens internes", "liens web", "champs",
                    "pièces jointes", "étiquettes"):
            self.assertEqual(after[key], describe(source)[key], key)
        self.assertFalse(after["titre"])

    def test_full_cleaning(self):
        source, out = make_rich_pdf(self.path("a.pdf")), self.path("b.pdf")
        result = optimize.optimize_file(source, out, clean=ALL_CLEAN)
        after = describe(out)
        self.assertEqual((after["liens web"], after["pièces jointes"]), (0, 0))
        self.assertTrue(any("fichier joint" in line for line in result["cleaned"]))
        self.assertEqual(optimize.improvement_count(result), len(result["actions"]))

    def test_damaged_document_is_repaired(self):
        path = make_damaged(self.path("a.pdf"))
        result = optimize.optimize_file(path)
        self.assertTrue(result["repaired"])
        self.assertFalse(inspection.inspect_file(path)["repaired"])
        self.assertEqual(len(page_texts(path)), 2)

    def test_a_page_that_no_longer_exists_is_dropped(self):
        """Le reste est gardé : signets, champs, protection."""
        path = make_rich_pdf(self.path("a.pdf"))
        with document.open_file(path) as doc:
            doc.update_object(doc.page_xref(1), "null")
            doc.save(path)
        result = optimize.optimize_file(path, compress="max")
        self.assertEqual((result["status"], result["dropped_pages"]), ("done", [2]))
        self.assertIn("1 page(s) irrécupérable(s)", result["actions"][0])
        self.assertEqual([text[:10] for text in page_texts(path)],
                         ["Chapitre 1", "Chapitre 3"])
        after = describe(path)
        self.assertEqual((after["pièces jointes"], after["titre"]), (1, "Contrat 2026"))
        with pymupdf.open(path) as doc:
            self.assertIn([1, "Chapitre 3", 2], doc.get_toc())

    def test_scripts_are_removed_wherever_they_are(self):
        script = "<</S/JavaScript/JS(app.alert(1))>>"
        for key, value in (("OpenAction", script), ("AA", f"<</WC{script}>>"),
                           ("Names", f"<</JavaScript<</Names[(a){script}]>>>>")):
            for separate in (False, True):   # valeur tenue par un objet à part
                with self.subTest(key, separate=separate):
                    path = make_pdf(self.path("a.pdf"))
                    with document.open_file(path) as doc:
                        content = value
                        if separate:
                            xref = doc.get_new_xref()
                            doc.update_object(xref, value)
                            content = f"{xref} 0 R"
                        doc.xref_set_key(doc.pdf_catalog(), key, content)
                        doc.save(path)
                    self.assertTrue(inspection.inspect_file(path)["javascript"])
                    result = optimize.optimize_file(path, clean=DEFAULT_CLEAN)
                    self.assertIn("Code JavaScript retiré", result["cleaned"])
                    self.assertFalse(inspection.inspect_file(path)["javascript"])

    def test_cleaning_keeps_the_page_shown_first(self):
        path = make_pdf(self.path("a.pdf"))
        with document.open_file(path) as doc:
            doc.xref_set_key(doc.pdf_catalog(), "OpenAction", "[2 /Fit]")
            doc.save(path)
        optimize.optimize_file(path, clean=DEFAULT_CLEAN)
        with pymupdf.open(path) as doc:
            self.assertEqual(doc.xref_get_key(doc.pdf_catalog(), "OpenAction"),
                             ("array", "[2/Fit]"))

    def test_restrictions_survive(self):
        for level in optimize.COMPRESS_LABELS:
            with self.subTest(level):
                source = make_restricted(self.path("a.pdf"))
                out = self.path(f"{level}.pdf")
                optimize.optimize_file(source, out, compress=level,
                                       clean=DEFAULT_CLEAN)
                with pymupdf.open(out) as doc:
                    self.assertTrue(doc.metadata["encryption"])
                    self.assertFalse(doc.permissions & pymupdf.PDF_PERM_PRINT)

    def test_protected_document_is_refused_untouched(self):
        path = make_encrypted(self.path("a.pdf"))
        size = os.path.getsize(path)
        result = optimize.optimize_file(path)
        self.assertEqual((result["status"], result["stopped_at"]), ("failed", "check"))
        self.assertEqual(os.path.getsize(path), size)

    def test_protected_document_with_its_password(self):
        path = make_encrypted(self.path("a.pdf"), pages=8)
        result = optimize.optimize_file(path, password=PASSWORD, compress="max")
        self.assertEqual(result["status"], "done", result["error"])
        self.assertTrue(describe(path)["mot de passe"])
        with document.open_file(path, PASSWORD) as doc:
            self.assertIn("confidentiel", doc[0].get_text())

    def test_locked_file_is_reported_untouched(self):
        path = make_pdf(self.path("a.pdf"))
        with open(path, "rb"), mock.patch("time.sleep"):
            result = optimize.optimize_file(path, clean=DEFAULT_CLEAN)
        self.assertEqual((result["status"], result["stopped_at"]), ("failed", "write"))
        self.assertEqual(self.files(), ["a.pdf"])

    def test_nothing_to_gain_keeps_the_original(self):
        path = make_pdf(self.path("a.pdf"))
        optimize.optimize_file(path)
        with open(path, "rb") as f:
            before = f.read()
        result = optimize.optimize_file(path)
        self.assertEqual(result["status"], "unchanged")
        with open(path, "rb") as f:
            self.assertEqual(f.read(), before)

    def test_a_few_bytes_are_no_gain(self):
        """D'une écriture à l'autre, la taille varie d'elle-même de quelques octets."""
        path = make_pdf(self.path("a.pdf"))
        optimize.optimize_file(path)
        with open(path, "rb") as f:
            before = f.read()
        shorter = lambda *args, **kwargs: before[:-10]
        with mock.patch.object(pymupdf.Document, "tobytes", shorter):
            result = optimize.optimize_file(path)
        self.assertEqual(result["status"], "unchanged")

    def test_bigger_result_is_not_kept(self):
        path = make_pdf(self.path("a.pdf"), pages=30)
        with pymupdf.open(path) as doc:
            doc.set_metadata({"title": "x"})
            doc.save(self.path("b.pdf"), garbage=4, deflate=True, clean=True,
                     use_objstms=1, compression_effort=100)
        result = optimize.optimize_file(self.path("b.pdf"), compress="light",
                                        clean=DEFAULT_CLEAN)
        self.assertLessEqual(result["size_after"], result["size_before"])

    def test_unrepaired_damage_is_not_called_healthy(self):
        path = make_damaged(self.path("a.pdf"))
        result = optimize.optimize_file(path, repair=False, compress="none")
        self.assertFalse(any(note.startswith("Rien à réparer")
                             for note in result["notes"]))

    def test_cancelled_result(self):
        path = make_pdf(self.path("a.pdf"))
        result = optimize.cancelled_result(path)
        self.assertEqual(result["status"], "cancelled")
        self.assertIn("aucune", optimize.steps_headline(result))
        result = optimize.failed_result(path, "arrêt")
        self.assertEqual((result["status"], result["notes"][0]), ("failed", "arrêt"))


class TextTest(unittest.TestCase):
    def test_human_size(self):
        self.assertEqual([optimize.human_size(n) for n in (0, 1023, 1536, 5 * 1024 ** 2)],
                         ["0 o", "1023 o", "1,5 Ko", "5,0 Mo"])

    def test_page_list(self):
        self.assertEqual(inspection.page_list([3, 7]), "3, 7")
        self.assertEqual(inspection.page_list(range(1, 11)), "1, 2, 3, 4, 5, 6, 7, 8… (+2)")

    def test_gain(self):
        self.assertEqual(optimize.gain_percent({"size_before": 200, "size_after": 150}), 25)
        self.assertEqual(optimize.gain_percent({"size_before": 0, "size_after": 10}), 0)


if __name__ == "__main__":
    unittest.main()
