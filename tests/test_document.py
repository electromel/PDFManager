"""Écriture sûre des fichiers, ouverture et enregistrement d'un document."""

import os
import unittest
from unittest import mock

import fitz

import support
from support import FileCase, describe, make_encrypted, make_pdf, make_restricted, make_rich_pdf

from pdf_manager import document, files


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
        with fitz.open(path) as saved:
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
        self.assertFalse(saved.permissions & fitz.PDF_PERM_PRINT)

    def test_unreadable_content(self):
        for content in (b"", b"pas un pdf"):
            with self.subTest(content), self.assertRaises(Exception):
                document.open_bytes(content)


if __name__ == "__main__":
    unittest.main()
