"""Bibliothèque : liste, sélection, fichiers, recherche, fusion, lots, onglets."""

import os
import threading
import unittest
from unittest import mock

import pymupdf

from support import (
    PASSWORD, QtCase, added_texts, describe, make_encrypted, make_pdf,
    make_rich_pdf, make_scan, make_signed, page_texts,
)

from PySide6.QtCore import QMimeData, QPoint, QPointF, Qt, QUrl
from PySide6.QtGui import QCloseEvent, QDesktopServices, QDropEvent
from PySide6.QtTest import QTest
from PySide6.QtWidgets import QDialog, QToolButton, QTreeWidget

from pdf_manager import __version__
from pdf_manager.core import annotations, document, files, instance, log
from pdf_manager.ui import printing
from pdf_manager.ui.library import Inbox, LibraryWindow
from pdf_manager.ui.library.dialogs import SearchResultsDialog
from pdf_manager.ui.viewer import ViewerWindow

REMOVE = "Retirer des documents"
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
        flow = self.window.gallery._flow
        return [flow.itemAt(i).widget().name_label.text() for i in range(flow.count())]

    def card(self, path):
        return self.window.gallery._cards[path]

    def badges(self) -> dict:
        return {os.path.basename(path): card.badge.text()
                for path, card in self.window.gallery._cards.items()
                if not card.badge.isHidden()}

    def choose(self, *paths):
        self.window.gallery.select(paths)

    def edit(self, path):
        """Ouvre un document et y pose un texte, sans l'enregistrer."""
        panel = self.viewer(path, self.window)
        panel.session.edit(
            lambda doc: annotations.add_text_box(doc, 0, (50, 300), "TRAVAIL"), page=0)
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

    def test_documents_without_text(self):
        """Ceux qui sont à passer à l'OCR se voient dans la liste."""
        self.open_library(make_scan(self.path("scan.pdf"), ("un", "deux")), self.a)
        self.wait_until(lambda: not self.window.gallery._to_load)
        self.assertEqual([self.card(self.path(name)).pages_label.text()
                          for name in ("scan.pdf", "a.pdf")],
                         ["2 page(s) · sans texte", "1 page(s)"])

    def test_thumbnails(self):
        locked = make_encrypted(self.path("c.pdf"))
        with open(self.path("d.pdf"), "wb") as f:
            f.write(b"pas un pdf")
        window = self.open_library(self.a, self.b, locked, self.path("d.pdf"))
        self.wait_until(lambda: not window.gallery._to_load)
        self.assertFalse(self.card(self.b).thumb.pixmap().isNull())
        self.assertEqual(self.card(self.b).pages_label.text(), "2 page(s)")
        self.assertIn("Protégé", self.card(locked).thumb.text())
        self.assertIn("illisible", self.card(self.path("d.pdf")).thumb.text())

    def test_numbered_selection(self):
        self.open_library()
        for path in (self.b, self.a):
            QTest.mouseClick(self.card(path), Qt.LeftButton)
        self.assertEqual(self.badges(), {"b.pdf": "1", "a.pdf": "2"})
        QTest.mouseClick(self.card(self.b), Qt.LeftButton)
        self.assertEqual(self.badges(), {"a.pdf": "1"})

    def test_select_all_twice(self):
        window = self.open_library()
        window.select_all_action.trigger()
        self.assertEqual(self.badges(), {"a.pdf": "1", "b.pdf": "2"})
        window.select_all_action.trigger()
        self.assertEqual(self.badges(), {})

    def test_actions_need_a_selection(self):
        window = self.open_library()
        for action, title in ((window.recognise, "OCR"), (window.optimise, "Optimiser"),
                              (window.print, "Imprimer"), (window.merge, "Fusion"),
                              (window.open_selected, "Ouvrir"),
                              (window.remove, "Aucune sélection")):
            with self.subTest(title):
                action()
                self.assertEqual(self.dialogs.last()[:2], ("information", title))

    def test_documents_opened_from_outside(self):
        """« Ouvrir avec » : seuls les PDF qui existent, un onglet chacun."""
        window = self.open_library(self.a)
        window.open_files([self.b, self.path("absent.pdf"), __file__])
        self.assertEqual(self.names(), ["a.pdf", "b.pdf"])
        self.assertEqual([window.tabs.tabText(0), window.tabs.count()], ["b.pdf", 1])


class FileActionsTest(LibraryCase):
    def test_remove_from_list_only(self):
        self.open_library()
        self.choose(self.a)
        self.dialogs.answers[REMOVE] = "Retirer de la liste"
        self.window.remove()
        self.assertEqual(self.names(), ["b.pdf"])
        self.assertTrue(os.path.isfile(self.a))

    def test_recycle_bin(self):
        self.open_library()
        self.viewer(self.a, self.window)
        self.dialogs.answers[REMOVE] = "Annuler"
        self.window.file_actions.remove([self.a])
        self.assertTrue(os.path.isfile(self.a))
        self.dialogs.answers[REMOVE] = "Mettre à la corbeille"
        self.window.file_actions.remove([self.a])
        self.assertEqual(self.recycled, ["a.pdf"])
        self.assertEqual((self.names(), self.window.tabs.count()), (["b.pdf"], 0))

    def test_unsaved_work_is_not_recycled(self):
        self.open_library()
        self.edit(self.a)
        self.dialogs.answers = {REMOVE: "Mettre à la corbeille", UNSAVED: "Annuler"}
        self.window.file_actions.remove([self.a, self.b])
        self.assertEqual(self.recycled, ["b.pdf"])
        self.assertEqual((self.names(), self.window.tabs.count()), (["a.pdf"], 1))

    def test_locked_file_stays_in_the_list(self):
        self.open_library()
        self.dialogs.answers[REMOVE] = "Mettre à la corbeille"
        with open(self.a, "rb"):
            self.window.file_actions.remove([self.a, self.b])
        self.assertEqual(self.dialogs.last()[1], "Suppression incomplète")
        self.assertIn("a.pdf", self.dialogs.last()[2])
        self.assertEqual((self.names(), self.files()), (["a.pdf"], ["a.pdf"]))

    def rename(self, name):
        self.dialogs.inputs = [name]
        self.dialogs.menu = "Renommer"
        self.window.gallery.menuRequested.emit(self.a, None)

    def test_rename(self):
        self.open_library()
        self.choose(self.a)
        self.rename("zèbre")
        self.assertEqual(self.files(), ["b.pdf", "zèbre.pdf"])
        self.assertEqual(self.names(), ["b.pdf", "zèbre.pdf"])
        self.assertEqual(self.badges(), {"zèbre.pdf": "1"})

    def test_rename_refusals(self):
        self.open_library()
        for name in ("b", "sous/nom", "a:b", "aux"):
            with self.subTest(name):
                self.rename(name)
                self.assertEqual(self.dialogs.last()[:2], ("warning", "Renommer"))
        for name in ("", "a", None):
            self.rename(name)
        with open(self.a, "rb"), self.assertLogs("pdf_manager", "ERROR"):
            self.rename("c")
        self.assertEqual(self.dialogs.last()[:2], ("critical", "Renommer"))
        self.assertEqual(self.files(), ["a.pdf", "b.pdf"])

    def test_rename_case_only(self):
        self.open_library()
        self.rename("A")
        self.assertEqual(self.files(), ["A.pdf", "b.pdf"])
        self.assertEqual(self.names(), ["A.pdf", "b.pdf"])

    def test_rename_an_open_document_keeps_the_work(self):
        self.open_library()
        panel = self.edit(self.a)
        self.rename("c")
        self.assertEqual(self.window.tabs.tabText(0), "c.pdf*")
        self.assertEqual(self.window.tabs.tabToolTip(0), self.path("c.pdf"))
        self.window.open_document(self.path("c.pdf"))
        self.assertEqual(self.window.tabs.count(), 1)
        self.assertTrue(panel.save())
        self.assertEqual(self.files(), ["b.pdf", "c.pdf"])


class KeyboardTest(LibraryCase):
    """Tout se fait sans la souris, et chaque raccourci agit sur le volet où l'on
    travaille."""

    def setUp(self):
        super().setUp()
        self.open_library()
        self.window.activateWindow()
        self.window.gallery.setFocus()

    def test_walk_select_and_open(self):
        for key in (Qt.Key_Right, Qt.Key_Space, Qt.Key_End, Qt.Key_Space):
            self.press(key)
        self.assertEqual(self.badges(), {"a.pdf": "1", "b.pdf": "2"})
        for key in (Qt.Key_Left, Qt.Key_Space, Qt.Key_Down, Qt.Key_Up, Qt.Key_Home):
            self.press(key)
        self.assertEqual(self.badges(), {"b.pdf": "1"})
        self.assertEqual(self.window.gallery.focused(), self.a)
        self.press(Qt.Key_Return)
        self.assertEqual(self.window.tabs.tabText(0), "a.pdf")

    def test_rename_and_remove(self):
        self.press(Qt.Key_F2)                # rien n'est visé : sans effet
        self.press(Qt.Key_Delete)
        self.press(Qt.Key_Right)
        self.dialogs.inputs = ["c"]
        self.press(Qt.Key_F2)
        self.assertEqual(self.names(), ["b.pdf", "c.pdf"])
        self.choose(self.b)
        self.dialogs.answers[REMOVE] = "Retirer de la liste"
        self.press(Qt.Key_Delete)
        self.assertEqual(self.names(), ["c.pdf"])

    def test_same_keys_in_the_list_and_in_the_document(self):
        panel = self.viewer(self.b, self.window)
        with mock.patch.object(ViewerWindow, "print") as document_print, \
                mock.patch.object(LibraryWindow, "print") as list_print:
            for key in (Qt.Key_A, Qt.Key_P):
                self.press(key, Qt.ControlModifier)
            self.assertEqual((panel.thumbnails.selected(), self.badges()), ([0, 1], {}))
            self.assertEqual((document_print.call_count, list_print.call_count), (1, 0))
            self.window.gallery.setFocus()
            for key in (Qt.Key_A, Qt.Key_P):
                self.press(key, Qt.ControlModifier)
            self.assertEqual(self.badges(), {"a.pdf": "1", "b.pdf": "2"})
            self.assertEqual((document_print.call_count, list_print.call_count), (1, 1))

    def test_tabs(self):
        for path in (self.a, self.b):
            self.viewer(path, self.window)
        self.window.tabs.setCurrentIndex(0)
        self.assertTrue(self.window.tabs.widget(0).isAncestorOf(self.app.focusWidget()))
        for start in (self.app.focusWidget(), self.window.gallery):
            start.setFocus()
            for shown in (1, 0):
                self.press(Qt.Key_Tab, Qt.ControlModifier)
                self.assertEqual(self.window.tabs.currentIndex(), shown)
        self.press(Qt.Key_Backtab, Qt.ControlModifier | Qt.ShiftModifier)
        self.assertEqual(self.window.tabs.currentIndex(), 1)
        for left in (1, 0):
            self.press(Qt.Key_W, Qt.ControlModifier)
            self.assertEqual(self.window.tabs.count(), left)
        self.assertIs(self.app.focusWidget(), self.window.gallery)
        self.press(Qt.Key_F, Qt.ControlModifier)
        self.assertIs(self.app.focusWidget(), self.window.search_edit)

    def test_about(self):
        """F1 : version, licences et accès au journal."""
        self.dialogs.answers["À propos"] = "Fermer"
        self.press(Qt.Key_F1)
        text = self.dialogs.last()[2]
        for part in (__version__, pymupdf.VersionBind, "AGPL", "restent sur cet ordinateur"):
            self.assertIn(part, text)
        self.dialogs.answers["À propos"] = "Ouvrir le journal"
        opened = []
        for works in (True, False):
            with mock.patch.object(QDesktopServices, "openUrl", staticmethod(
                    lambda url: opened.append(url.toLocalFile()) or works)):
                self.press(Qt.Key_F1)
        self.assertEqual([files.canonical(path) for path in opened], [log.path()] * 2)
        self.assertEqual(self.dialogs.titles("warning"), ["Journal"])

    def test_screen_readers(self):
        """Chaque bouton et chaque document portent un nom."""
        self.viewer(self.a, self.window)
        for button in self.window.findChildren(QToolButton):
            if button.objectName() != "qt_toolbar_ext_button" and button.isVisible():
                self.assertTrue(button.text() or button.accessibleName(),
                                button.toolTip())
        self.choose(self.b)
        self.wait_until(lambda: not self.window.gallery._to_load)
        self.assertEqual(self.card(self.b).accessibleName(),
                         "b.pdf, 2 page(s), sélectionné, numéro 1")


class SearchTest(LibraryCase):
    def search(self, query):
        """Cherche un texte. Renvoie la fenêtre des résultats."""
        self.window.search_edit.setText(query)
        self.window.search()
        return (self.window.findChildren(SearchResultsDialog) or [None])[-1]

    def rows(self, query) -> list:
        """Pour chaque document : son titre, puis ses pages."""
        tree = self.search(query).tree
        items = [tree.topLevelItem(i) for i in range(tree.topLevelItemCount())]
        return [[item.text(0), *(item.child(i).text(0) for i in range(item.childCount()))]
                for item in items]

    def test_results(self):
        self.open_library(self.a, self.b, make_scan(self.path("c.pdf")),
                          make_encrypted(self.path("d.pdf")))
        self.assertEqual(self.rows("CONTRAT"), [
            ["a.pdf  —  1 page(s)", "Page 1 :  Alpha 1 contrat"],
            ["b.pdf  —  aucune correspondance"],
            ["c.pdf  —  pas de texte (document scanné ? lancez l'OCR)"],
            ["d.pdf  —  protégé par un mot de passe : ouvrez-le pour y chercher"]])

    def test_only_in_the_selection(self):
        self.open_library()
        self.choose(self.b)
        self.assertEqual(self.rows("bravo"), [
            ["b.pdf  —  2 page(s)", "Page 1 :  Bravo 1", "Page 2 :  Bravo 2"]])

    def test_open_document_as_it_is_displayed(self):
        locked = make_encrypted(self.path("c.pdf"))
        self.open_library(self.a, locked)
        self.edit(self.a).page_actions.paste()
        self.dialogs.inputs = [PASSWORD]
        self.viewer(locked, self.window)
        self.assertEqual([row[0] for row in self.rows("travail")],
                         ["a.pdf  —  1 page(s)", "c.pdf  —  aucune correspondance"])

    def test_needs_a_query(self):
        self.open_library()
        self.assertIsNone(self.search("  "))
        self.assertEqual(self.dialogs.log, [])

    def test_go_from_page_to_page(self):
        self.open_library()
        dialog = self.search("bravo")
        found = dialog.tree.topLevelItem(1)
        for page in (1, 0):
            dialog.tree.itemActivated.emit(found.child(page), 0)
            self.settle()
            panel = self.window.tabs.currentWidget()
            self.assertEqual(panel.session.path, self.b)
            self.assertEqual(panel.finder.edit.text(), "bravo")
            self.assertEqual(panel.finder.status.text(), f"{page + 1} sur 2")
            self.assertEqual(panel.continuous.current_page, page)
        self.assertTrue(dialog.isVisible())

    def test_cancelled(self):
        slow = make_pdf(self.path("bloque.pdf"))
        self.open_library(slow)
        self.during_task(lambda box: box.canceled.emit())
        self.assertIsNone(self.search("page"))


class MergeTest(LibraryCase):
    DONE = "Fusion terminée"

    def merge(self, *paths, sources="Les garder"):
        self.choose(*(paths or (self.b, self.a)))
        self.dialogs.save_path = self.path("fusion")
        self.dialogs.answers[self.DONE] = sources
        self.window.merge()

    def test_selection_order_is_kept(self):
        self.open_library()
        self.merge()
        self.assertEqual([text[:5] for text in page_texts(self.path("fusion.pdf"))],
                         ["Bravo", "Bravo", "Alpha"])
        self.assertEqual(self.names(), ["a.pdf", "b.pdf", "fusion.pdf"])

    def test_sources_can_be_recycled(self):
        self.open_library()
        self.viewer(self.a, self.window)
        self.merge(sources="Les mettre à la corbeille")
        self.assertEqual(self.recycled, ["b.pdf", "a.pdf"])
        self.assertEqual(self.names(), ["fusion.pdf"])

    def test_bookmarks_and_attachments_are_kept(self):
        first = make_rich_pdf(self.path("c.pdf"))
        self.open_library(first, self.a)
        self.merge(first, self.a)
        merged = describe(self.path("fusion.pdf"))
        self.assertEqual((merged["signets"], merged["pièces jointes"]), (5, 1))

    def test_destination_among_the_sources(self):
        self.open_library()
        self.choose(self.a, self.b)
        self.dialogs.save_path = self.a
        self.dialogs.answers[self.DONE] = "Les mettre à la corbeille"
        self.window.merge()
        self.assertEqual(self.recycled, ["b.pdf"])
        self.assertEqual(len(page_texts(self.a)), 3)

    def test_cancelled(self):
        self.open_library()
        self.choose(self.a, self.b)
        self.window.merge()                 # aucun nom choisi
        self.during_task(lambda box: box.canceled.emit())
        self.dialogs.save_path = self.path("bloque.pdf")
        self.window.merge()
        self.assertEqual(self.files(), ["a.pdf", "b.pdf"])

    def test_unsaved_changes(self):
        for answer, present in (("Annuler", None), ("Continuer sans elles", False),
                                ("Enregistrer et continuer", True)):
            with self.subTest(answer):
                self.open_library()
                self.edit(self.a)
                self.dialogs.answers[UNSAVED] = answer
                self.merge()
                merged = self.path("fusion.pdf")
                self.assertEqual(os.path.exists(merged), present is not None)
                if present is not None:
                    with pymupdf.open(merged) as doc:
                        self.assertEqual(added_texts(doc) == ["TRAVAIL"], present)
                    os.remove(merged)

    def test_protected_source(self):
        locked = make_encrypted(self.path("c.pdf"))
        self.open_library(self.a, locked)
        self.merge(self.a, locked)                    # mot de passe non donné
        self.assertIn("c.pdf", self.dialogs.last()[2])
        self.assertFalse(os.path.exists(self.path("fusion.pdf")))
        self.dialogs.inputs = ["faux", PASSWORD]
        self.merge(self.a, locked)
        self.assertIn("confidentiel", page_texts(self.path("fusion.pdf"))[1])
        self.assertIn("mot de passe", self.dialogs.last()[2])

    def test_failure(self):
        self.open_library()
        self.choose(self.a, self.b)
        self.dialogs.save_path = self.path("echec.pdf")
        with self.assertLogs("pdf_manager", "ERROR"):
            self.window.merge()
        self.assertEqual(self.dialogs.last()[:2], ("critical", "Fusion"))


class BatchTest(LibraryCase):
    """Traitements de plusieurs documents, dans un processus séparé."""

    REPLACE, COPY = "Remplacer les originaux", "Créer des copies"

    def run_ocr(self, *paths, answer=REPLACE):
        self.dialogs.answers["OCR"] = answer
        self.choose(*paths)
        self.window.recognise()

    def assertRecognised(self, path, expected=True):
        self.assertEqual("TEXTE RECONNU" in page_texts(path)[0], expected)

    def test_ocr_replaces(self):
        self.open_library()
        self.run_ocr(self.a, self.b)
        self.assertRecognised(self.a)
        self.assertRecognised(self.b)
        self.assertEqual(self.dialogs.last(), (
            "information", "OCR terminé", "2 document(s) cherchable(s) sur 2."))
        self.assertEqual(self.files(), ["a.pdf", "b.pdf"])

    def test_documents_already_searchable(self):
        for name in ("fait 1.pdf", "fait 2.pdf", "vide.pdf"):
            make_pdf(self.path(name))
        paths = [self.a] + [self.path(n) for n in ("fait 1.pdf", "fait 2.pdf", "vide.pdf")]
        self.open_library(*paths)
        self.run_ocr(*paths, answer=self.COPY)
        text = self.dialogs.last()[2]
        self.assertIn("3 document(s) cherchable(s) sur 4, dont 2 qui l'étai(en)t déjà.", text)
        self.assertIn("« vide.pdf » : aucun texte reconnu", text)
        self.assertEqual([name for name in self.files() if "_ocr" in name], ["a_ocr.pdf"])

    def test_ocr_copies(self):
        self.open_library()
        self.run_ocr(self.a, answer=self.COPY)
        self.run_ocr(self.a, answer=self.COPY)         # la première copie reste
        for name in ("a_ocr.pdf", "a_ocr (2).pdf"):
            self.assertRecognised(self.path(name))
            self.assertIn(name, self.names())
        self.assertRecognised(self.a, False)

    def test_ocr_cancelled(self):
        stuck = make_pdf(self.path("bloque.pdf"))
        self.open_library(self.a, stuck, self.b)
        self.during_task(lambda box: box.canceled.emit())
        self.run_ocr(self.a, stuck, self.b)
        self.assertRecognised(self.a)
        self.assertRecognised(self.b, False)
        self.assertEqual(self.dialogs.last()[1], "OCR interrompu")
        self.assertEqual(self.files(), ["a.pdf", "b.pdf", "bloque.pdf"])

    def test_one_bad_document_does_not_stop_the_batch(self):
        locked = make_encrypted(self.path("aa.pdf"))
        self.open_library(self.a, locked, self.b)
        self.run_ocr(self.a, locked, self.b)
        self.assertRecognised(self.a)
        self.assertRecognised(self.b)
        kind, _title, text = self.dialogs.last()
        self.assertEqual(kind, "warning")
        self.assertIn("2 document(s) cherchable(s) sur 3", text)
        self.assertIn("« aa.pdf » : Mot de passe", text)

    def test_ocr_of_a_protected_document(self):
        locked = make_encrypted(self.path("c.pdf"))
        self.open_library(locked)
        self.dialogs.inputs = [PASSWORD]
        self.run_ocr(locked)
        self.assertTrue(describe(locked)["mot de passe"])
        with document.open_file(locked, PASSWORD) as doc:
            self.assertIn("TEXTE RECONNU", doc[0].get_text())

    def test_ocr_of_a_locked_file(self):
        self.open_library()
        with open(self.a, "rb"):
            self.run_ocr(self.a)
        self.assertRecognised(self.path("a_ocr.pdf"))
        self.assertRecognised(self.a, False)
        self.assertIn("« a_ocr.pdf »", self.dialogs.last()[2])
        self.assertIn("a_ocr.pdf", self.names())

    def test_work_in_progress_is_saved_first(self):
        self.open_library()
        panel = self.edit(self.a)
        self.dialogs.answers[UNSAVED] = "Annuler"
        self.run_ocr(self.a)
        self.assertRecognised(self.a, False)
        self.assertEqual(added_texts(panel.session.doc), ["TRAVAIL"])
        self.dialogs.answers[UNSAVED] = "Enregistrer et continuer"
        self.run_ocr(self.a)
        with pymupdf.open(self.a) as doc:
            self.assertEqual(added_texts(doc), ["TRAVAIL"])
        # L'onglet reste ouvert et montre la nouvelle version.
        self.assertIn("TEXTE RECONNU", panel.session.doc[0].get_text())
        self.assertFalse(panel.session.modified)

    def test_signed_documents(self):
        signed = make_signed(self.path("c.pdf"))
        self.open_library(self.a, signed)
        for answer, first, second in (
                ("Annuler", False, False), ("Les laisser intacts", True, False),
                ("Les traiter quand même", True, True)):
            with self.subTest(answer):
                self.dialogs.answers["Documents signés"] = answer
                self.run_ocr(self.a, signed)
                self.assertRecognised(self.a, first)
                self.assertRecognised(signed, second)

    def run_optimize(self, *paths, **boxes):
        """Lance l'optimisation et renvoie les lignes du rapport."""
        def form(dialog):
            for name, checked in boxes.items():
                getattr(dialog, name).setChecked(checked)
        shown = []
        self.dialogs.forms.update(
            OptimizeDialog=form,
            OptimizeReportDialog=lambda dialog: shown.extend(
                self.lines(dialog.findChild(QTreeWidget).invisibleRootItem())))
        self.choose(*paths)
        self.window.optimise()
        return shown

    def lines(self, item):
        for index in range(item.childCount()):
            yield item.child(index).text(0).strip()
            yield from self.lines(item.child(index))

    def test_optimize_with_report(self):
        self.open_library()
        self.viewer(self.a, self.window)
        shown = self.run_optimize(self.a, self.b)
        self.assertEqual([line for line in shown if line.endswith(".pdf")],
                         ["✓  a.pdf", "✓  b.pdf"])
        self.assertIn("2/2 document(s)", self.window.statusBar().currentMessage())
        self.assertEqual(self.files(), ["a.pdf", "b.pdf"])
        self.assertEqual(self.window.tabs.count(), 1)   # l'onglet reste ouvert

    def test_optimize_copies(self):
        self.open_library()
        self.run_optimize(self.a, copy_radio=True)
        self.assertEqual(self.files(), ["a.pdf", "a_optimise.pdf", "b.pdf"])

    def test_optimize_reports_crash_and_cancel(self):
        crash, stuck = make_pdf(self.path("plante.pdf")), make_pdf(self.path("bloque.pdf"))
        self.open_library(crash, stuck, self.b)
        self.during_task(lambda box: box.canceled.emit())
        with self.assertLogs("pdf_manager", "ERROR"):
            shown = self.run_optimize(crash, stuck, self.b)
        self.assertEqual([line for line in shown if line.endswith(".pdf")],
                         ["✕  plante.pdf", "⊘  bloque.pdf", "⊘  b.pdf"])
        self.assertIn("Le traitement s'est arrêté de façon inattendue sur ce document.",
                      shown)

    def test_optimize_keeps_unsaved_work(self):
        self.open_library()
        panel = self.edit(self.a)
        with open(self.a, "rb") as f:
            before = f.read()
        self.dialogs.answers[UNSAVED] = "Annuler"
        self.assertEqual(self.run_optimize(self.a), [])
        with open(self.a, "rb") as f:
            self.assertEqual(f.read(), before)
        self.assertEqual(added_texts(panel.session.doc), ["TRAVAIL"])

    def test_optimize_cancelled_dialog(self):
        self.open_library()
        self.dialogs.forms["OptimizeDialog"] = lambda dialog: 0
        self.choose(self.a)
        self.window.optimise()
        self.assertEqual(self.dialogs.titles("dialog"), ["Optimiser les PDF"])


class PrintTest(LibraryCase):
    def print(self, answer=None, failed=()):
        self.dialogs.answers.pop(UNSAVED, None)
        if answer:
            self.dialogs.answers[UNSAVED] = answer
        jobs = []

        def engine(_parent, items, **_options):
            jobs.append([os.path.basename(item["path"]) for item in items])
            return 3, list(failed)
        with mock.patch.object(printing, "printers_available", lambda: True), \
                mock.patch.object(printing, "print_files", engine):
            self.window.print()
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
        self.assertEqual(self.print("Annuler"), [])
        self.assertEqual(self.print("Continuer sans elles"), [["a.pdf"]])

    def test_no_printer(self):
        self.open_library()
        self.choose(self.a)
        with mock.patch.object(printing, "printers_available", lambda: False):
            self.window.print()
        self.assertEqual(self.dialogs.last()[1], "Aucune imprimante")


class NextTimeTest(LibraryCase):
    """Ce qu'une fenêtre laisse à la suivante."""

    def setUp(self):
        super().setUp()
        patcher = mock.patch.dict(os.environ, LOCALAPPDATA=self.path("poste"))
        patcher.start()
        self.addCleanup(patcher.stop)

    def reopen(self):
        """Ferme la fenêtre, puis relance l'application."""
        self.window.close()
        self.window = self.library()
        self.window.restore_place()
        self.settle()

    def compose(self, *paths):
        self.dialogs.open_paths = paths
        self.window.add_dialog()

    def offer(self):
        """Bouton proposant de reprendre la liste, s'il est visible."""
        button = self.window.gallery._last_list
        return button if button.isVisible() else None

    def test_last_list(self):
        self.window = self.library()
        self.assertIsNone(self.offer())
        self.compose(self.a, self.b)
        self.reopen()
        self.assertEqual(self.names(), [])
        self.assertEqual(self.offer().text(), "Reprendre la dernière liste (2 documents)")
        self.offer().click()
        self.assertEqual(self.names(), ["a.pdf", "b.pdf"])
        self.assertIsNone(self.offer())
        self.reopen()                        # reprise, elle reste la dernière
        self.assertIn("2 documents", self.offer().text())

    def test_documents_opened_in_passing(self):
        """Ouvrir un document depuis l'explorateur ne remplace pas une liste."""
        self.window = self.library()
        self.drop(self.a, self.b)
        self.reopen()
        self.viewer(self.a, self.window)
        self.reopen()
        self.assertIn("2 documents", self.offer().text())

    def test_missing_documents(self):
        self.window = self.library()
        self.compose(self.a, self.b)
        self.reopen()
        os.remove(self.a)
        self.offer().click()
        self.assertEqual(self.names(), ["b.pdf"])
        self.assertIn("1 document(s) introuvable(s)",
                      self.window.statusBar().currentMessage())
        self.reopen()
        self.assertIn("(1 document)", self.offer().text())
        os.remove(self.b)
        self.offer().click()
        self.assertEqual((self.names(), self.offer()), ([], None))

    def test_window(self):
        self.window = self.library()
        self.window.setGeometry(40, 50, 700, 500)
        self.reopen()
        self.assertEqual(self.window.geometry().getRect(), (40, 50, 700, 500))

    def test_width_of_the_list(self):
        """Une colonne au départ, puis la largeur choisie."""
        self.window = self.library()
        self.viewer(self.a, self.window)
        gallery = self.window.gallery
        self.assertEqual(gallery.width(), gallery.column_width())
        card = self.card(self.a)
        self.assertGreaterEqual(gallery.viewport().width(), card.x() + card.width())
        handle = self.window._splitter.handle(1)
        QTest.mousePress(handle, Qt.LeftButton, pos=QPoint(1, 50))
        QTest.mouseMove(handle, QPoint(101, 50))
        QTest.mouseRelease(handle, Qt.LeftButton, pos=QPoint(101, 50))
        wider = gallery.width()
        self.assertGreater(wider, gallery.column_width() + 90)
        self.window.tabs.close_current()
        self.viewer(self.a, self.window)
        self.assertEqual(gallery.width(), wider)
        self.reopen()
        self.viewer(self.a, self.window)
        self.assertEqual(self.window.gallery.width(), wider)


class InboxTest(LibraryCase):
    """Documents ouverts depuis l'explorateur, l'application étant déjà lancée."""

    def setUp(self):
        super().setUp()
        self.window = self.library()
        # Comme au démarrage : sans ce verrou, la remise prendrait la place de la
        # fenêtre et effacerait sa propre demande, la croyant abandonnée.
        self.assertTrue(instance.claim())
        self.addCleanup(instance.release)
        Inbox(self.window)

    def hand_over(self, *paths) -> threading.Thread:
        launch = threading.Thread(target=instance.hand_over, args=(list(paths),))
        launch.start()
        self.addCleanup(launch.join)
        return launch

    def test_opened_here(self):
        self.window.showMinimized()
        launch = self.hand_over(self.a, self.b)
        self.wait_until(lambda: self.window.tabs.count() == 2, seconds=5)
        self.wait_until(lambda: not launch.is_alive(), seconds=5)
        self.assertFalse(self.window.isMinimized())
        self.assertEqual(self.names(), ["a.pdf", "b.pdf"])

    def test_after_the_current_dialog(self):
        """La demande est prise tout de suite, et exécutée après la réponse."""
        dialog = QDialog(self.window)
        dialog.setModal(True)
        dialog.show()
        launch = self.hand_over(self.a)
        self.wait_until(lambda: not launch.is_alive(), seconds=5)
        self.settle(400)
        self.assertEqual(self.window.tabs.count(), 0)
        dialog.close()
        self.wait_until(lambda: self.window.tabs.count() == 1, seconds=5)


class TabsTest(LibraryCase):
    def test_one_tab_per_document(self):
        window = self.open_library()
        QTest.mouseDClick(self.card(self.a), Qt.LeftButton)
        window.open_document(self.b)
        window.open_document(self.a.replace("\\", "/"))
        self.assertEqual(window.tabs.count(), 2)
        self.assertEqual(window.tabs.currentIndex(), 0)
        self.assertTrue(self.card(self.a)._active)

    def test_closing_an_edited_tab(self):
        window = self.open_library()
        panel = self.edit(self.a)
        self.dialogs.answers[UNSAVED] = "Annuler"
        self.assertFalse(window.tabs.close_panel(panel))
        self.dialogs.answers[UNSAVED] = "Enregistrer"
        self.assertTrue(window.tabs.close_panel(panel))
        with pymupdf.open(self.a) as doc:
            self.assertEqual(added_texts(doc), ["TRAVAIL"])
        self.assertEqual(window.tabs.count(), 0)
        self.assertEqual(self.badges(), {"a.pdf": "1"})

    def test_context_menu(self):
        window = self.open_library()
        window.open_document(self.a)
        window.open_document(self.b)
        spot = window.tabs.tabBar().tabRect(0).center()
        self.dialogs.menu = "Fermer le fichier courant"
        window.tabs.tabBar().customContextMenuRequested.emit(spot)
        self.assertEqual([window.tabs.tabText(0), window.tabs.count()], ["b.pdf", 1])
        window.open_document(self.a)
        self.dialogs.menu = "Fermer tous"
        window.tabs.tabBar().customContextMenuRequested.emit(spot)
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
        stuck = make_pdf(self.path("bloque.pdf"))
        window = self.open_library(stuck)
        self.during_task(lambda _box: window.close())
        self.dialogs.answers["OCR"] = BatchTest.REPLACE
        self.choose(stuck)
        window.recognise()
        self.assertFalse(window.isVisible())
        self.assertEqual(self.files(), ["a.pdf", "b.pdf", "bloque.pdf"])


if __name__ == "__main__":
    unittest.main()
