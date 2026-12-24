"""Écriture sûre des fichiers, ouverture et enregistrement d'un document."""

import os
import unittest
from unittest import mock

import pymupdf

import support
from support import (
    FileCase, added_texts, describe, make_encrypted, make_pdf, make_restricted,
    make_rich_pdf,
)

from pdf_manager.core import annotations, document, files


class FilesTest(FileCase):
    def test_write_replaces_whole_file(self):
        target = self.path("a.pdf")
        files.write_bytes(target, b"ancien contenu")
        files.write_bytes(target, b"neuf")
        with open(target, "rb") as f:
            self.assertEqual(f.read(), b"neuf")
        self.assertEqual(self.files(), ["a.pdf"])

    def test_locked_target_stays_intact(self):
        target = self.path("a.pdf")
        files.write_bytes(target, b"ancien")
        with open(target, "rb") as holder, mock.patch("time.sleep"):
            with self.assertRaises(files.FileLocked) as caught:
                files.write_bytes(target, b"neuf")
            self.assertEqual(holder.read(), b"ancien")
        self.assertIn("a.pdf", str(caught.exception))
        self.assertEqual(self.files(), ["a.pdf"])

    def test_brief_lock_is_waited_for(self):
        target = self.path("a.pdf")
        files.write_bytes(target, b"ancien")
        holder = open(target, "rb")
        with mock.patch("time.sleep", side_effect=lambda _s: holder.close()):
            files.write_bytes(target, b"neuf")
        self.assertEqual(os.path.getsize(target), 4)

    def test_leftovers_of_an_interrupted_write(self):
        target = self.path("a [1].pdf")
        files.write_bytes(target, b"contenu")
        files.temporary_beside(target)
        files.temporary_beside(self.path("autre.pdf"))
        files.sweep(target)
        self.assertEqual([name[:7] for name in self.files()], ["a [1].p", "~autre."])

    def test_copies_never_overwrite(self):
        copy = files.with_suffix(self.path("a.b.pdf"), "_ocr")
        self.assertEqual(copy, self.path("a.b_ocr.pdf"))
        self.assertEqual(files.free_name(copy), copy)
        for number in (2, 3):
            files.write_bytes(files.free_name(copy), b"x")
            self.assertEqual(files.free_name(copy), self.path(f"a.b_ocr ({number}).pdf"))

    def test_names_windows_refuses(self):
        for name in ("a/b.pdf", "a\\b.pdf", "c:a.pdf", "a?.pdf", "CON.pdf", "lpt1.pdf",
                     " a.pdf", "a.pdf.", "a\tb.pdf"):
            with self.subTest(name):
                self.assertTrue(files.name_problem(name))
        for name in ("Contrat (2) – été.pdf", "console.pdf", "a.b.pdf"):
            with self.subTest(name):
                self.assertIsNone(files.name_problem(name))

    def test_failed_write_leaves_nothing_behind(self):
        with self.assertRaises(OSError):
            files.write_bytes(os.path.join(self.dir, "absent", "a.pdf"), b"x")
        with self.assertRaises(TypeError):
            files.write_bytes(self.path("a.pdf"), "du texte")
        self.assertEqual(self.files(), [])


class DocumentTest(FileCase):
    def test_open_does_not_lock_the_file(self):
        path = make_pdf(self.path("a.pdf"))
        doc = document.open_file(path)
        os.replace(path, self.path("b.pdf"))
        self.assertEqual(doc.page_count, 3)

    def test_password(self):
        path = make_encrypted(self.path("a.pdf"))
        with self.assertRaises(document.PasswordError):
            document.open_file(path)
        with self.assertRaises(document.PasswordError):
            document.open_file(path, "faux")
        self.assertIn("confidentiel",
                      document.open_file(path, support.PASSWORD)[0].get_text())

    def test_save_keeps_everything(self):
        path = make_rich_pdf(self.path("a.pdf"))
        before = describe(path)
        doc = document.open_file(path)
        doc[1].set_rotation(90)
        files.write_bytes(path, document.to_bytes(doc))
        self.assertEqual(describe(path), before)
        with pymupdf.open(path) as saved:
            self.assertEqual([page.rotation for page in saved], [0, 90, 0])

    def test_save_keeps_password_and_restrictions(self):
        locked = make_encrypted(self.path("a.pdf"))
        doc = document.open_file(locked, support.PASSWORD)
        again = document.to_bytes(doc)
        with self.assertRaises(document.PasswordError):
            document.open_bytes(again)
        self.assertEqual(document.open_bytes(again, support.PASSWORD).page_count, 1)

        limited = document.open_file(make_restricted(self.path("b.pdf")))
        saved = document.open_bytes(document.to_bytes(limited))
        self.assertTrue(saved.metadata["encryption"])
        self.assertFalse(saved.permissions & pymupdf.PDF_PERM_PRINT)

    def test_damaged_document_is_still_saved(self):
        """La compaction refuse certains documents que MuPDF sait pourtant
        ouvrir : le travail doit être enregistré quand même."""
        doc = document.open_file(make_rich_pdf(self.path("a.pdf")))
        doc.update_object(doc[1].xref, "null")
        damaged = document.open_bytes(document.snapshot(doc))
        with self.assertRaises(Exception):
            damaged.tobytes(**document.SAVE_OPTIONS)
        annotations.add_text_box(damaged, 0, (50, 300), "TRAVAIL")
        saved = document.open_bytes(document.to_bytes(damaged))
        self.assertEqual(added_texts(saved), ["TRAVAIL"])
        self.assertEqual(len(saved.get_toc()), 3)

    def test_unreadable_content(self):
        for content in (b"", b"pas un pdf"):
            with self.subTest(content), self.assertRaises(Exception):
                document.open_bytes(content)


if __name__ == "__main__":
    unittest.main()
