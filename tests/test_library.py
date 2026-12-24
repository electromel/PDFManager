"""Bibliothèque : liste, sélection, fichiers, recherche, fusion, lots, onglets."""

import os
import threading
import unittest
from unittest import mock

import fitz

import support
from support import (
    QtCase, added_texts, make_encrypted, make_pdf, make_scan, page_texts,
)

from PySide6.QtCore import QMimeData, QPointF, Qt, QUrl
from PySide6.QtGui import QCloseEvent, QDropEvent
from PySide6.QtTest import QTest

from pdf_manager import ocr, optimize, pdf_ops, printing

REMOVE = "Retirer le(s) document(s)"
UNSAVED = "Modifications non enregistrées"


class LibraryCase(QtCase):
    def setUp(self):
        super().setUp()
        self.a = make_pdf(self.path("a.pdf"), 1, "Alpha {n} contrat")
        self.b = make_pdf(self.path("b.pdf"), 2, "Bravo {n}")

    def open_library(self, *paths):
        self.window = self.library(*(paths or (self.a, self.b)))
        return self.window

    def names(self) -> list:
        """Vignettes affichées, dans l'ordre de l'écran."""
        flow = self.window.flow
        return [flow.itemAt(i).widget().name_label.text() for i in range(flow.count())]

    def badges(self) -> dict:
        return {os.path.basename(path): card.badge.text()
                for path, card in self.window._cards.items()
                if not card.badge.isHidden()}

    def choose(self, *paths):
        self.window.clear_selection()
        for path in paths:
            self.window.toggle_selection(path)

    def edit(self, path):
        """Ouvre un document et y pose un texte, sans l'enregistrer."""
        panel = self.viewer(path, self.window)
        pdf_ops.add_text_box(panel.doc, 0, (50, 300), "TRAVAIL")
        panel._mark_dirty()
        return panel

    def drop(self, *paths):
        data = QMimeData()
        data.setUrls([QUrl.fromLocalFile(path) for path in paths])
        event = QDropEvent(QPointF(10, 10), Qt.CopyAction, data, Qt.LeftButton,
                           Qt.NoModifier)
        self.window.dropEvent(event)
        self.settle()


class ListTest(LibraryCase):
    def test_sorted_without_duplicates(self):
        c = make_pdf(self.path("C.pdf"))
        self.open_library(c, self.b, self.a)
        self.window.add_paths([self.a.replace("\\", "/"), self.path("absent.pdf"),
                               __file__, ""])
        self.assertEqual(self.names(), ["a.pdf", "b.pdf", "C.pdf"])

    def test_drag_and_drop(self):
        self.open_library(self.a)
        self.drop(self.b)
        self.assertEqual(self.names(), ["a.pdf", "b.pdf"])

    def test_thumbnails(self):
        locked = make_encrypted(self.path("c.pdf"))
        with open(self.path("d.pdf"), "wb") as f:
            f.write(b"pas un pdf")
        window = self.open_library(self.a, self.b, locked, self.path("d.pdf"))
        self.wait_until(lambda: not window._thumb_queue)
        card = window._cards[self.b]
        self.assertFalse(card.thumb.pixmap().isNull())
        self.assertEqual(card.pages_label.text(), "2 page(s)")
        self.assertIn("Protégé", window._cards[locked].thumb.text())
        self.assertIn("illisible", window._cards[self.path("d.pdf")].thumb.text())

    def test_numbered_selection(self):
        window = self.open_library()
        for path in (self.b, self.a):
            QTest.mouseClick(window._cards[path], Qt.LeftButton)
        self.assertEqual(self.badges(), {"b.pdf": "1", "a.pdf": "2"})
        QTest.mouseClick(window._cards[self.b], Qt.LeftButton)
        self.assertEqual(self.badges(), {"a.pdf": "1"})

    def test_select_all_twice(self):
        window = self.open_library()
        window.act_select_all.trigger()
        self.assertEqual(self.badges(), {"a.pdf": "1", "b.pdf": "2"})
        window.act_select_all.trigger()
        self.assertEqual(self.badges(), {})

    def test_actions_need_a_selection(self):
        window = self.open_library()
        for action, title in ((window.ocr_selection, "OCR"),
                              (window.optimize_selection, "Optimiser"),
                              (window.print_selection, "Imprimer"),
                              (window.merge_selection, "Fusion"),
                              (window.remove_selected, "Aucune sélection")):
            with self.subTest(title):
                action()
                self.assertEqual(self.dialogs.last()[:2], ("information", title))


class FileActionsTest(LibraryCase):
    def test_remove_from_list_only(self):
        self.open_library()
        self.choose(self.a)
        self.dialogs.answers[REMOVE] = "Retirer de la liste"
        self.window.remove_selected()
        self.assertEqual(self.names(), ["b.pdf"])
        self.assertTrue(os.path.isfile(self.a))

    def test_delete_from_disk(self):
        self.open_library()
        self.viewer(self.a, self.window)
        self.dialogs.answers = {REMOVE: "Supprimer aussi du disque",
                                "Confirmer la suppression": "Non"}
        self.window._remove_paths([self.a])
        self.assertTrue(os.path.isfile(self.a))
        self.dialogs.answers["Confirmer la suppression"] = "Oui"
        self.window._remove_paths([self.a])
        self.assertFalse(os.path.exists(self.a))
        self.assertEqual((self.names(), self.window.tabs.count()), (["b.pdf"], 0))

    def test_locked_file_is_reported(self):
        self.open_library()
        self.dialogs.answers = {REMOVE: "Supprimer aussi du disque",
                                "Confirmer la suppression": "Oui"}
        with open(self.a, "rb"):
            self.window._remove_paths([self.a])
        self.assertEqual(self.dialogs.last()[1], "Suppression incomplète")
        self.assertTrue(os.path.isfile(self.a))

    @support.known_defect("D11")
    def test_deleted_file_goes_to_the_recycle_bin(self):
        from PySide6.QtCore import QFile
        self.open_library()
        self.dialogs.answers = {REMOVE: "Supprimer aussi du disque",
                                "Confirmer la suppression": "Oui"}
        with mock.patch.object(QFile, "moveToTrash", return_value=True) as trash:
            self.window._remove_paths([self.a])
        trash.assert_called_once_with(self.a)

    def rename(self, name):
        self.dialogs.inputs = [name]
        self.dialogs.menu = "Renommer"
        self.window._card_context_menu(self.a, None)

    def test_rename(self):
        self.open_library()
        self.choose(self.a)
        self.rename("zèbre")
        self.assertEqual(self.files(), ["b.pdf", "zèbre.pdf"])
        self.assertEqual(self.names(), ["b.pdf", "zèbre.pdf"])
        self.assertEqual(self.badges(), {"zèbre.pdf": "1"})

    def test_rename_refusals(self):
        self.open_library()
        self.rename("b")
        self.assertEqual(self.dialogs.last()[:2], ("warning", "Renommer"))
        for name in ("", "a", None):
            self.rename(name)
        with open(self.a, "rb"):
            self.rename("c")
        self.assertEqual(self.dialogs.last()[:2], ("critical", "Renommer"))
        self.assertEqual(self.files(), ["a.pdf", "b.pdf"])

    @support.known_defect("D15")
    def test_rename_case_only(self):
        self.open_library()
        self.rename("A")
        self.assertEqual(self.files(), ["A.pdf", "b.pdf"])

    @support.known_defect("D15")
    def test_rename_does_not_move_the_file(self):
        os.mkdir(self.path("sous"))
        self.open_library()
        self.rename("sous/nom")
        self.assertIn("a.pdf", self.files())


class SearchTest(LibraryCase):
    def search(self, query):
        shown = []
        self.dialogs.forms["SearchResultsDialog"] = lambda dialog: shown.extend(
            dialog.list.item(i).text() for i in range(dialog.list.count()))
        self.window.search_edit.setText(query)
        self.window.search_selection()
        return shown

    def test_results(self):
        scan = make_scan(self.path("c.pdf"))
        self.open_library(self.a, self.b, scan)
        self.choose(self.a, self.b, scan)
        found = self.search("CONTRAT")
        self.assertIn("pages : 1", found[0])
        self.assertIn("aucune correspondance", found[1])
        self.assertIn("lancez l'OCR", found[2])

    def test_needs_a_query_and_a_selection(self):
        self.open_library()
        self.assertEqual(self.search("  "), [])
        self.assertEqual(self.dialogs.log, [])
        self.search("contrat")
        self.assertEqual(self.dialogs.last()[1], "Aucune sélection")

    def test_double_click_opens_the_document(self):
        self.open_library()
        self.choose(self.a)
        self.dialogs.forms["SearchResultsDialog"] = lambda dialog: dialog._open(
            dialog.list.item(0))
        self.window.search_edit.setText("contrat")
        self.window.search_selection()
        self.assertEqual(self.window.tabs.tabText(0), "a.pdf")


class MergeTest(LibraryCase):
    def merge(self, delete_sources="Non"):
        self.choose(self.b, self.a)
        self.dialogs.save_path = self.path("fusion")
        self.dialogs.answers["Supprimer les sources ?"] = delete_sources
        self.window.merge_selection()

    def test_selection_order_is_kept(self):
        self.open_library()
        self.merge()
        self.assertEqual([text[:5] for text in page_texts(self.path("fusion.pdf"))],
                         ["Bravo", "Bravo", "Alpha"])
        self.assertEqual(self.names(), ["a.pdf", "b.pdf", "fusion.pdf"])

    def test_sources_can_be_deleted(self):
        self.open_library()
        self.viewer(self.a, self.window)
        self.merge("Oui")
        self.assertEqual(self.files(), ["fusion.pdf"])
        self.assertEqual(self.names(), ["fusion.pdf"])

    def test_cancelled(self):
        self.open_library()
        self.choose(self.a, self.b)
        self.window.merge_selection()                 # aucun nom choisi
        self.assertEqual(self.files(), ["a.pdf", "b.pdf"])

    @support.known_defect("D4")
    def test_unsaved_changes_are_not_silently_ignored(self):
        self.open_library()
        self.edit(self.a)
        self.dialogs.answers[UNSAVED] = "Non"
        self.merge()
        self.assertIn(UNSAVED, self.dialogs.titles())


def fake_ocr(in_path, out_path, zoom=2.5, progress=None, cancelled=None):
    with fitz.open(in_path) as doc:
        if doc.needs_pass:
            raise ValueError("document closed or encrypted")
        if cancelled and cancelled():
            raise ocr.OcrCancelled()
        progress(1, doc.page_count, "OCR page 1")
        doc[0].insert_text((72, 500), "TEXTE RECONNU")
        doc.save(out_path)
    return "fra"


class BatchTest(LibraryCase):
    """Traitements en arrière-plan sur plusieurs documents."""

    def run_ocr(self, *paths, replace="Oui", engine=fake_ocr):
        self.dialogs.answers["OCR"] = replace
        self.choose(*paths)
        with mock.patch.object(ocr, "ocr_document", engine):
            self.window.ocr_selection()
            self.wait_until(lambda: not self.window._ocr_worker.isRunning())
            self.settle()

    def assertRecognised(self, path):
        self.assertIn("TEXTE RECONNU", page_texts(path)[0])

    def test_ocr_replaces(self):
        self.open_library()
        self.run_ocr(self.a, self.b)
        self.assertRecognised(self.a)
        self.assertRecognised(self.b)
        self.assertEqual(self.dialogs.last()[1], "OCR terminé")
        self.assertEqual(self.files(), ["a.pdf", "b.pdf"])

    def test_ocr_copies(self):
        self.open_library()
        self.run_ocr(self.a, replace="Non")
        self.assertRecognised(self.path("a_ocr.pdf"))
        self.assertNotIn("RECONNU", page_texts(self.a)[0])
        self.assertIn("a_ocr.pdf", self.names())

    def test_ocr_cancelled_between_documents(self):
        self.open_library()
        started = threading.Event()

        def engine(in_path, out_path, **options):
            if in_path == self.b:
                started.set()
                while not options["cancelled"]():
                    pass
            return fake_ocr(in_path, out_path, **options)
        self.dialogs.answers["OCR"] = "Oui"
        self.choose(self.a, self.b)
        with mock.patch.object(ocr, "ocr_document", engine):
            self.window.ocr_selection()
            self.wait_until(started.is_set)
            self.window._ocr_progress.canceled.emit()
            self.wait_until(lambda: not self.window._ocr_worker.isRunning())
            self.settle()
        self.assertRecognised(self.a)
        self.assertNotIn("RECONNU", page_texts(self.b)[0])
        self.assertEqual(self.dialogs.last()[1], "OCR interrompu")
        self.assertEqual(self.files(), ["a.pdf", "b.pdf"])

    @support.known_defect("D9")
    def test_one_bad_document_does_not_stop_the_batch(self):
        locked = make_encrypted(self.path("aa.pdf"))
        self.open_library(self.a, locked, self.b)
        self.run_ocr(self.a, locked, self.b)
        self.assertRecognised(self.a)
        self.assertRecognised(self.b)
        self.assertIn("aa.pdf", self.dialogs.last()[2])

    @support.known_defect("D10")
    def test_ocr_of_an_edited_document_asks_first(self):
        self.open_library()
        self.edit(self.a)
        self.dialogs.answers[UNSAVED] = "Annuler"
        self.run_ocr(self.a)
        self.assertIn(UNSAVED, self.dialogs.titles())

    @support.known_defect("D10")
    def test_open_tab_shows_the_new_version(self):
        self.open_library()
        self.viewer(self.a, self.window)
        self.run_ocr(self.a)
        self.assertIn("TEXTE RECONNU",
                      self.window.tabs.widget(0).doc[0].get_text())

    def run_optimize(self, *paths, **boxes):
        def form(dialog):
            for name, checked in boxes.items():
                getattr(dialog, name).setChecked(checked)
        self.dialogs.forms["OptimizeDialog"] = form
        self.choose(*paths)
        self.window.optimize_selection()
        worker = getattr(self.window, "_opt_worker", None)
        if worker is not None:
            self.wait_until(lambda: not worker.isRunning())
            self.settle()

    def test_optimize_with_report(self):
        reports = []
        self.dialogs.forms["OptimizeReportDialog"] = lambda dialog: reports.append(
            dialog.windowTitle())
        self.open_library()
        self.run_optimize(self.a, self.b)
        self.assertEqual(len(reports), 1)
        self.assertIn("/2 document(s)", self.window.statusBar().currentMessage())
        self.assertEqual(self.files(), ["a.pdf", "b.pdf"])

    def test_optimize_keeps_unsaved_work(self):
        self.open_library()
        panel = self.edit(self.a)
        self.dialogs.answers[UNSAVED] = "Annuler"
        with mock.patch.object(optimize, "optimize_file") as engine:
            self.run_optimize(self.a)
        engine.assert_not_called()
        self.assertEqual(added_texts(panel.doc), ["TRAVAIL"])

    def test_optimize_cancelled_dialog(self):
        self.open_library()
        self.dialogs.forms["OptimizeDialog"] = lambda dialog: 0
        self.choose(self.a)
        self.window.optimize_selection()
        self.assertIsNone(getattr(self.window, "_opt_worker", None))


class PrintTest(LibraryCase):
    def print(self, answer=None, failed=()):
        self.dialogs.answers.pop(UNSAVED, None)
        if answer:
            self.dialogs.answers[UNSAVED] = answer
        jobs = []

        def engine(_parent, paths, **_options):
            jobs.append([os.path.basename(path) for path in paths])
            return 3, list(failed)
        with mock.patch.object(printing, "printers_available", lambda: True), \
                mock.patch.object(printing, "print_files", engine):
            self.window.print_selection()
        return jobs

    def test_selection_in_order(self):
        self.open_library()
        self.choose(self.b, self.a)
        self.assertEqual(self.print(), [["b.pdf", "a.pdf"]])
        self.assertIn("3 page(s)", self.window.statusBar().currentMessage())
        self.print(failed=["b.pdf"])
        self.assertEqual(self.dialogs.last()[1], "Documents ignorés")

    def test_unsaved_document_is_announced(self):
        self.open_library()
        self.edit(self.a)
        self.choose(self.a)
        self.assertEqual(self.print("Non"), [])
        self.assertEqual(self.print("Oui"), [["a.pdf"]])

    def test_no_printer(self):
        self.open_library()
        self.choose(self.a)
        with mock.patch.object(printing, "printers_available", lambda: False):
            self.window.print_selection()
        self.assertEqual(self.dialogs.last()[1], "Aucune imprimante")


class TabsTest(LibraryCase):
    def test_one_tab_per_document(self):
        window = self.open_library()
        QTest.mouseDClick(window._cards[self.a], Qt.LeftButton)
        window.open_viewer(self.b)
        window.open_viewer(self.a.replace("\\", "/"))
        self.assertEqual(window.tabs.count(), 2)
        self.assertEqual(window.tabs.currentIndex(), 0)
        self.assertTrue(window._cards[self.a]._active)

    def test_closing_an_edited_tab(self):
        window = self.open_library()
        self.edit(self.a)
        self.dialogs.answers[UNSAVED] = "Annuler"
        self.assertFalse(window._close_tab(0))
        self.dialogs.answers[UNSAVED] = "Enregistrer…"
        self.dialogs.answers["Enregistrer"] = "Oui"
        self.assertTrue(window._close_tab(0))
        with fitz.open(self.a) as doc:
            self.assertEqual(added_texts(doc), ["TRAVAIL"])
        self.assertEqual(window.tabs.count(), 0)
        self.assertEqual(self.badges(), {"a.pdf": "1"})

    def test_context_menu(self):
        window = self.open_library()
        window.open_viewer(self.a)
        window.open_viewer(self.b)
        spot = window.tabs.tabBar().tabRect(0).center()
        self.dialogs.menu = "Fermer le fichier courant"
        window._tab_context_menu(spot)
        self.assertEqual([window.tabs.tabText(0), window.tabs.count()], ["b.pdf", 1])
        window.open_viewer(self.a)
        self.dialogs.menu = "Fermer tous"
        window._tab_context_menu(spot)
        self.assertEqual(window.tabs.count(), 0)

    def test_quitting_with_unsaved_work(self):
        window = self.open_library()
        self.edit(self.a)
        self.dialogs.answers[UNSAVED] = "Annuler"
        event = QCloseEvent()
        window.closeEvent(event)
        self.assertFalse(event.isAccepted())
        self.dialogs.answers[UNSAVED] = "Ne pas enregistrer"
        event = QCloseEvent()
        window.closeEvent(event)
        self.assertTrue(event.isAccepted())

    def test_quitting_during_a_batch(self):
        window = self.open_library()
        started = threading.Event()

        def engine(_in, _out, cancelled=None, **_options):
            started.set()
            while not cancelled():
                pass
            raise ocr.OcrCancelled()
        self.dialogs.answers["OCR"] = "Oui"
        self.choose(self.a)
        with mock.patch.object(ocr, "ocr_document", engine):
            window.ocr_selection()
            self.wait_until(started.is_set)
            window.close()
        self.assertFalse(window._ocr_worker.isRunning())
        self.assertEqual(self.files(), ["a.pdf", "b.pdf"])


if __name__ == "__main__":
    unittest.main()
