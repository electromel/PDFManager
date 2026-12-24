"""Impression, vérifiée sur une « imprimante » qui écrit un PDF."""

import unittest
from unittest import mock

import pymupdf

import support
from support import PASSWORD, QtCase, make_encrypted, make_pdf

from PySide6.QtCore import QMarginsF
from PySide6.QtGui import QPageLayout, QPageSize
from PySide6.QtPrintSupport import QPrintDialog, QPrinter, QPrintPreviewDialog

from pdf_manager.ui import printing

MM = 72 / 25.4


class PrintingTest(QtCase):
    def printer(self, margin=0.0, orientation=QPageLayout.Portrait):
        printer = QPrinter(QPrinter.HighResolution)
        printer.setOutputFormat(QPrinter.PdfFormat)
        printer.setOutputFileName(self.path("out.pdf"))
        printer.setPageLayout(QPageLayout(
            QPageSize(QPageSize.A4), orientation,
            QMarginsF(margin, margin, margin, margin), QPageLayout.Millimeter))
        return printer

    def a4(self, name="a.pdf", pages=1, landscape=False):
        width, height = (842, 595) if landscape else (595, 842)
        doc = pymupdf.open()
        for _ in range(pages):
            page = doc.new_page(width=width, height=height)
            page.draw_rect(page.rect + (3, 3, -3, -3), color=(1, 0, 0), width=4)
        doc.save(self.path(name))
        self.addCleanup(doc.close)
        return doc

    def printed(self):
        """Emplacement de l'image sur chaque feuille imprimée."""
        with pymupdf.open(self.path("out.pdf")) as out:
            return [(page.rect, pymupdf.Rect(page.get_image_info()[0]["bbox"]))
                    for page in out]

    def test_pages_fill_the_sheet_in_order(self):
        doc = self.a4(pages=3)
        self.assertEqual(printing._paint(self.printer(), printing.pages_of(doc)), 3)
        for sheet, image in self.printed():
            self.assertAlmostEqual(image.width, sheet.width, delta=3)

    def test_landscape_page_is_turned(self):
        printing._paint(self.printer(), printing.pages_of(self.a4(landscape=True)))
        _sheet, image = self.printed()[0]
        self.assertGreater(image.height, image.width)

    @support.known_defect("U2")
    def test_image_is_centred_whatever_the_margins(self):
        for margin in (4.2, 10, 15):
            with self.subTest(margin=margin):
                printing._paint(self.printer(margin), printing.pages_of(self.a4()))
                sheet, image = self.printed()[0]
                self.assertAlmostEqual(image.x0, sheet.x1 - image.x1, delta=2)
                self.assertAlmostEqual(image.y0, sheet.y1 - image.y1, delta=2)
                self.assertGreaterEqual(image.x0, margin * MM - 2)

    def test_cancel_stops_the_job(self):
        pages = printing.pages_of(self.a4(pages=3))
        done = printing._paint(self.printer(), pages,
                               progress=lambda index, _total: index < 1)
        self.assertEqual(done, 1)

    def test_print_dialog_choices(self):
        doc = self.a4(pages=3)
        with mock.patch.object(QPrintDialog, "exec", lambda _dialog: 0):
            self.assertEqual(printing.print_pages(None, printing.pages_of(doc)), 0)

        printer = self.printer()
        pages = printing.pages_of(doc)
        printer.setPrintRange(QPrinter.PageRange)
        printer.setFromTo(2, 3)
        self.assertEqual(printing._chosen_pages(printer, pages, None), pages[1:3])
        printer.setPrintRange(QPrinter.Selection)
        self.assertEqual(printing._chosen_pages(printer, pages, pages[:1]), pages[:1])
        printer.setPrintRange(QPrinter.AllPages)
        self.assertEqual(printing._chosen_pages(printer, pages, pages[:1]), pages)

    def test_preview_opens(self):
        shown = []
        with mock.patch.object(QPrintPreviewDialog, "exec",
                               lambda dialog: shown.append(dialog.windowTitle())):
            printing.preview_pages(None, printing.pages_of(self.a4()), "a.pdf")
        self.assertIn("a.pdf", shown[0])

    def test_files_in_one_job(self):
        locked = make_encrypted(self.path("b.pdf"))
        items = [{"path": make_pdf(self.path("a.pdf"), 2), "password": ""},
                 {"path": locked, "password": PASSWORD},
                 {"path": locked, "password": None},
                 {"path": self.path("absent.pdf"), "password": ""}]
        with mock.patch.object(printing, "print_pages",
                               lambda _parent, pages, **_options: len(pages)):
            printed, failed = printing.print_files(None, items)
        self.assertEqual((printed, failed), (3, ["b.pdf", "absent.pdf"]))

    def test_resolution_is_bounded(self):
        self.assertEqual(printing._dpi_for(pymupdf.Rect(0, 0, 595, 842), 400), 400)
        self.assertLess(printing._dpi_for(pymupdf.Rect(0, 0, 2384, 3370), 400), 400)


if __name__ == "__main__":
    unittest.main()
