"""
window.py
=========
Visionneuse d'un document : pages en continu ou en vignettes, barre d'outils,
enregistrement et OCR.

La fenêtre assemble des éléments qui s'ignorent entre eux : le document et son
état (`session`), les deux vues, les annotations (`annotator`) et les opérations
sur les pages (`page_actions`).
"""

from __future__ import annotations

from typing import Optional

from PySide6.QtCore import Qt, Signal
from PySide6.QtGui import QKeySequence, QShortcut
from PySide6.QtWidgets import QMainWindow, QStackedWidget

from ...core import document, files, ocr, recovery
from .. import dialogs, tasks
from .annotator import Annotator
from .continuous import ContinuousView
from .find_bar import FindBar
from .page_actions import PageActions
from .page_box import PageBox
from .session import Session
from .thumbnails import ThumbnailView
from .toolbar import ViewerToolBar
from .tools import ToolSettings

ZOOM_MIN, ZOOM_MAX = 0.25, 5.0
CONTINUOUS, THUMBNAILS = 0, 1

_ONE_PAGE_HINT = (
    "Ctrl+molette : zoom • double-clic sur une annotation : la modifier • clic droit : "
    "menu")
_PAGES_HINT = (
    "Clic : choisir des pages • glisser : les déplacer • clic entre deux pages : où "
    "coller • clic droit : menu • Ctrl+molette : zoom")


class ViewerWindow(QMainWindow):
    fileWritten = Signal(str)                # document enregistré, ou créé à côté

    def __init__(self, path: str, backup: Optional[recovery.Backup] = None):
        """`backup` : le travail non enregistré à reprendre."""
        super().__init__()
        self.session = Session(
            path, *dialogs.open_document(self, path, backup and backup.read()), backup,
            parent=self)
        self._signature_waived = False       # l'utilisateur accepte de l'invalider
        self.settings = ToolSettings(self)
        self.thumbnails = ThumbnailView(self.session)
        self.continuous = ContinuousView(self.session)
        self.page_actions = PageActions(self.session, self.thumbnails, self)
        self.annotator = Annotator(self.session, self.continuous, self.settings)
        self._stack = QStackedWidget()
        self._stack.addWidget(self.continuous)
        self._stack.addWidget(self.thumbnails)
        self.setCentralWidget(self._stack)
        self.toolbar = ViewerToolBar(self)
        self.addToolBar(self.toolbar)
        self.finder = FindBar(self)
        self.addToolBar(Qt.BottomToolBarArea, self.finder)
        self.page_box = PageBox(self.session, self.continuous)
        self.statusBar().addPermanentWidget(self.page_box)
        self._connect()
        self.show_mode(CONTINUOUS)
        self._show_message("")

    def _connect(self):
        actions = self.page_actions
        for view in (self.thumbnails, self.continuous):
            view.pagesDropped.connect(actions.move)
            view.gapClicked.connect(actions.toggle_insert_point)
            view.zoomRequested.connect(
                lambda steps, spot: self._zoom(1.25 ** steps, spot))
            actions.insertPointChanged.connect(view.set_insert_point)
        self.continuous.pageClicked.connect(self.thumbnails.toggle)
        self.thumbnails.itemSelectionChanged.connect(
            lambda: self.continuous.set_selected(self.thumbnails.selected()))
        self.thumbnails.menuRequested.connect(actions.show_menu)
        actions.selectionNeeded.connect(self._offer_thumbnails)
        actions.filesCreated.connect(self._announce_files)
        actions.message.connect(self._show_message)
        self.annotator.toolChanged.connect(self._on_tool_changed)
        self.annotator.message.connect(self._show_message)
        self.finder.dismissed.connect(self.focus_pages)
        self.page_box.dismissed.connect(self.focus_pages)
        self.page_box.chosen.connect(self._go_to_page)
        ask = QShortcut(QKeySequence("Ctrl+G"), self, self.page_box.ask)
        ask.setContext(Qt.WidgetWithChildrenShortcut)

    def _show_message(self, text: str):
        """Barre d'état ; sans message, elle rappelle le mode d'emploi."""
        if not text:
            single = self.session.doc.page_count <= 1
            text = _ONE_PAGE_HINT if single else _PAGES_HINT
        self.statusBar().showMessage(text)

    def _announce_files(self, paths: list):
        for path in paths:
            self.fileWritten.emit(path)

    # --------------------------------------------------------- affichage --
    def show_mode(self, mode: int):
        """Pages en continu, ou en vignettes."""
        self._stack.setCurrentIndex(mode)
        self.toolbar.show_mode(mode)

    def _offer_thumbnails(self):
        """Les vignettes sont le meilleur endroit pour choisir des pages."""
        if self.session.doc.page_count > 1:
            self.show_mode(THUMBNAILS)

    def _on_tool_changed(self, tool):
        if tool:
            self.show_mode(CONTINUOUS)       # on trace sur la page elle-même
        else:
            self._show_message("")

    def zoom_in(self):
        self._zoom(1.25)

    def zoom_out(self):
        self._zoom(0.8)

    def zoom_fit(self):
        """À la largeur de la fenêtre ; les vignettes, à leur taille normale."""
        view = self._stack.currentWidget()
        self._zoom(view.fit_zoom() / view.zoom)

    def _zoom(self, factor: float, spot=None):
        view = self._stack.currentWidget()
        view.set_zoom(max(ZOOM_MIN, min(ZOOM_MAX, view.zoom * factor)), spot)
        self._show_message(f"Zoom : {view.zoom * 100:.0f} %")

    def show_page(self, index: int, zone=None):
        """Affiche cette page en grand, ou cette zone de la page."""
        self.show_mode(CONTINUOUS)
        self.continuous.reveal(index, zone)

    def _go_to_page(self, index: int):
        self.show_page(index)
        self.focus_pages()

    def find(self, query: str = "", page: Optional[int] = None):
        """Ouvre la recherche dans le document. Avec un texte, montre le premier
        passage à partir de cette page."""
        self.show_mode(CONTINUOUS)
        self.finder.open(query, page)

    def focus_pages(self):
        """Clavier sur les pages : défilement et raccourcis agissent aussitôt."""
        self._stack.currentWidget().setFocus()

    def createPopupMenu(self):
        """Pas de menu proposant de masquer la barre d'outils : rien ne permettrait
        de la faire revenir."""

    # ---------------------------------------------- annuler, rétablir --
    def undo(self):
        self._show_change(self.session.undo(), "annulée", "Ctrl+Y la rétablit")

    def redo(self):
        self._show_change(self.session.redo(), "rétablie", "Ctrl+Z l'annule")

    def _show_change(self, page, done: str, tip: str):
        """Montre la page qui vient de changer, si elle n'est pas à l'écran."""
        where = ""
        if page is not None:
            self.continuous.reveal_if_hidden(page)
            where = f" (page {page + 1})"
        self._show_message(f"Modification {done}{where}. {tip}.")

    # ---------------------------------------------- annotation ou pages --
    # Une même touche agit sur l'annotation ou le texte choisi, sinon sur les pages.
    def delete(self):
        if not self.annotator.delete_picked():
            self.page_actions.delete()

    def copy(self):
        if not (self.annotator.selection and self.annotator.copy_text()):
            self.page_actions.copy()

    def select_all(self):
        self.thumbnails.selectAll()

    def print(self):
        self.page_actions.print_document()

    def clear_annotations(self, family: str):
        """Efface une famille d'annotations sur la sélection, ou partout."""
        self.annotator.clear(family, *self.page_actions.targets())

    def keyPressEvent(self, event):
        """Échap lâche d'abord ce qui est sélectionné, puis quitte l'outil, puis ferme
        la recherche."""
        if event.key() != Qt.Key_Escape:
            super().keyPressEvent(event)
        elif self.annotator.release():
            self._show_message("")
        elif self.annotator.tool:
            self.annotator.set_tool(None)
        elif self.finder.isVisible():
            self.finder.dismiss()

    # ------------------------------------------------------- enregistrer --
    def _risks(self):
        """Ce que remplacer le fichier ferait perdre : titre, explication, bouton
        pour passer outre."""
        if self.session.outdated():
            yield ("Fichier modifié ailleurs",
                   "Un autre programme a modifié ce fichier depuis que vous l'avez "
                   "ouvert. L'enregistrer effacerait ces changements.",
                   "Remplacer le fichier")
        if document.is_signed(self.session.doc) and not self._signature_waived:
            yield ("Document signé",
                   "Ce document porte une signature électronique. L'enregistrer avec "
                   "vos modifications la rend invalide.", "Enregistrer quand même")

    def save(self) -> bool:
        """Remplace le fichier. Renvoie False si le travail n'est pas enregistré."""
        if not self.session.modified:
            self._show_message("Aucune modification à enregistrer.")
            return True
        for title, text, accept in self._risks():
            choice = dialogs.choose(self, title, text, "Enregistrer une copie…", accept)
            if choice is None:
                return False
            if choice != accept:
                return self.save_as()
        self._signature_waived = True
        return self._write(self.session.path)

    def save_as(self) -> bool:
        """Enregistre sous un autre nom, que l'onglet suit ensuite."""
        path = dialogs.ask_save_path(
            self, "Enregistrer sous",
            files.free_name(files.with_suffix(self.session.path, "_modifie")))
        return bool(path) and self._write(path)

    def _write(self, path: str) -> bool:
        try:
            self.session.write(path)
        except Exception as error:
            dialogs.fail(
                self, "Enregistrement impossible",
                f"{error}\n\nVos modifications sont conservées dans cette fenêtre : "
                "réessayez, ou enregistrez sous un autre nom.", error)
            return False
        self.fileWritten.emit(self.session.path)
        self._show_message(f"Enregistré : {self.session.path}")
        return True

    # --------------------------------------------------------------- OCR --
    def run_ocr(self):
        """Rend cherchable le document ouvert, modifications comprises."""
        if not ocr.is_available():
            dialogs.warn(self, "OCR indisponible", ocr.MISSING_ENGINE)
            return
        outcome = tasks.run(self, "OCR en cours", "ocr", [{
            "path": self.session.path, "password": self.session.password,
            "data": document.snapshot(self.session.doc)}])
        if self.session.doc.is_closed:
            return                           # l'application se ferme
        if outcome.cancelled:
            self._show_message("OCR annulé : le document n'a pas été modifié.")
            return
        result = outcome.results[0]
        if result["status"] != "done":
            dialogs.fail(self, "Erreur OCR", f"Échec de l'OCR :\n{result['error']}")
            return
        if result["words"]:
            self.session.replace(result["data"])
            language = result["language"] and f" ({result['language']})"
            self._show_message(f"Texte reconnu sur {result['pages']} page(s){language}. "
                               "Enregistrez le document pour le conserver (Ctrl+S).")
        remark = ocr.remark(result)
        if remark:
            dialogs.inform(self, "OCR", remark[0].upper() + remark[1:])

    def closeEvent(self, event):
        self.session.close()
        super().closeEvent(event)
