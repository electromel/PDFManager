"""
window.py
=========
Fenêtre principale : la liste des documents à gauche, ceux qui sont ouverts à
droite, et les actions sur les fichiers.
"""

from __future__ import annotations

import os
from typing import Callable, List, Optional

from PySide6.QtCore import QFile, QSize, Qt
from PySide6.QtGui import QAction, QKeySequence, QShortcut
from PySide6.QtWidgets import (
    QApplication, QFileDialog, QInputDialog, QLineEdit, QMainWindow, QSplitter,
    QToolBar,
)

from ... import BUILD_DATE, __version__
from ...core import files
from .. import dialogs, icons, tasks
from ..viewer import ViewerWindow
from .batch import Batch
from .dialogs import SearchResultsDialog, show_about
from .gallery import Gallery
from .tabs import ViewerTabs


class LibraryWindow(QMainWindow):
    def __init__(self):
        super().__init__()
        self.setWindowTitle(f"PDF Manager — v{__version__}"
                            + (f" — build du {BUILD_DATE}" if BUILD_DATE else ""))
        self.resize(1280, 800)
        self.setAcceptDrops(True)
        self.gallery = Gallery()
        self.tabs = ViewerTabs()             # caché tant que rien n'est ouvert
        self._splitter = QSplitter(Qt.Horizontal)
        self._splitter.setChildrenCollapsible(False)
        for index, side in enumerate((self.gallery, self.tabs)):
            self._splitter.addWidget(side)
            self._splitter.setStretchFactor(index, 1)
        self.setCentralWidget(self._splitter)
        self.batch = Batch(self, self.tabs)
        self._build_toolbar()
        self._connect()
        self._add_shortcuts()
        self.statusBar().showMessage("Prêt")

    def _connect(self):
        self.gallery.selectionChanged.connect(self._show_selection)
        self.gallery.opened.connect(self.open_document)
        self.gallery.menuRequested.connect(self._show_menu)
        self.tabs.activeChanged.connect(self.gallery.set_active)
        self.tabs.fileWritten.connect(self._show_file)
        self.tabs.emptied.connect(self._return_to_list)
        self.batch.fileWritten.connect(self._show_file)
        self.batch.finished.connect(lambda: self.gallery.select([]))
        self.batch.message.connect(self.statusBar().showMessage)

    def _add_shortcuts(self):
        """Raccourcis de toute la fenêtre. Ceux des pages sont dans la visionneuse."""
        # Sur le document affiché, où que soit le focus.
        QShortcut(QKeySequence.Save, self, self.tabs.save)
        QShortcut(QKeySequence("Ctrl+Shift+S"), self, self.tabs.save_as)
        QShortcut(QKeySequence.Close, self, self.tabs.close_current)
        QShortcut(QKeySequence.NextChild, self, lambda: self.tabs.step(1))
        QShortcut(QKeySequence.PreviousChild, self, lambda: self.tabs.step(-1))
        QShortcut(QKeySequence.HelpContents, self, lambda: show_about(self))
        # Sur le volet où se trouve le focus : la liste, ou le document.
        QShortcut(QKeySequence.Print, self,
                  lambda: self._act(self.print, ViewerWindow.print))
        QShortcut(QKeySequence.SelectAll, self,
                  lambda: self._act(self.gallery.toggle_all, ViewerWindow.select_all))
        # Sur la liste.
        QShortcut(QKeySequence.Open, self, self.add_dialog)
        QShortcut(QKeySequence.Find, self, self._focus_search)
        for key, slot in ((QKeySequence.Delete, self._remove),
                          (QKeySequence("F2"), self._rename_only)):
            shortcut = QShortcut(key, self.gallery)
            # Passé au constructeur, ce réglage serait ignoré par PySide.
            shortcut.setContext(Qt.WidgetWithChildrenShortcut)
            shortcut.activated.connect(lambda slot=slot: slot(self.gallery.targets()))

    def _act(self, on_list: Callable, on_document: Callable):
        panel, focus = self.tabs.currentWidget(), QApplication.focusWidget()
        if panel and focus and self.tabs.isAncestorOf(focus):
            on_document(panel)
        else:
            on_list()

    def _focus_search(self):
        self.search_edit.setFocus()
        self.search_edit.selectAll()

    def createPopupMenu(self):
        """Pas de menu proposant de masquer la barre d'outils : rien ne permettrait
        de la faire revenir."""

    # -------------------------------------------------- barre d'outils --
    def _build_toolbar(self):
        bar = QToolBar("Actions")
        bar.setMovable(False)
        bar.setIconSize(QSize(icons.SIZE, icons.SIZE))
        bar.setToolButtonStyle(Qt.ToolButtonTextBesideIcon)
        self.addToolBar(bar)

        def add(icon: str, name: str, tip: str, slot: Callable, shown=False) -> QAction:
            """Bouton. Son nom n'est écrit que si `shown` ; les lecteurs d'écran
            l'annoncent toujours."""
            action = QAction(icons.icon(icon), name, self)
            action.setToolTip(tip)
            action.triggered.connect(lambda: slot())     # sans l'état « coché »
            bar.addAction(action)
            bar.widgetForAction(action).setToolButtonStyle(
                Qt.ToolButtonTextBesideIcon if shown else Qt.ToolButtonIconOnly)
            return action

        add("file-plus", "Ajouter", "Ajouter des PDF  (Ctrl+O)", self.add_dialog)
        bar.addSeparator()
        add("merge", "Fusion", "Fusionner la sélection", self.merge, shown=True)
        add("ocr", "OCR", "OCR sur la sélection", self.recognise, shown=True)
        add("optimize", "Optimiser",
            "Contrôler, réparer, nettoyer et compresser la sélection", self.optimise,
            shown=True)
        add("printer", "Imprimer", "Imprimer la sélection  (Ctrl+P)", self.print)
        add("eye", "Ouvrir", "Ouvrir le document sélectionné dans le volet de droite",
            self.open_selected, shown=True)
        bar.addSeparator()
        self.select_all_action = add(
            "check", "Tout sélectionner", "Tout sélectionner / désélectionner  (Ctrl+A)",
            self.gallery.toggle_all, shown=True)
        add("trash", "Retirer", "Retirer de la liste ou mettre à la corbeille  (Suppr)",
            self.remove)
        bar.addSeparator()
        self.search_edit = QLineEdit()
        self.search_edit.setPlaceholderText("Rechercher dans les documents…")
        self.search_edit.setToolTip("Dans la sélection, ou dans toute la liste si rien "
                                    "n'est sélectionné  (Ctrl+F)")
        self.search_edit.setMaximumWidth(240)
        self.search_edit.returnPressed.connect(self.search)
        bar.addWidget(self.search_edit)
        add("search", "Rechercher", "Rechercher", self.search)
        bar.addSeparator()
        add("info", "À propos", "Version, confidentialité et journal  (F1)",
            lambda: show_about(self))

    def _show_selection(self):
        self.select_all_action.setText(
            "Tout désélectionner" if self.gallery.all_selected() else "Tout sélectionner")
        self.statusBar().showMessage(f"{len(self.gallery.selection)} sélectionné(s)")

    # --------------------------------------------- ajouter des documents --
    def add_dialog(self):
        paths, _filter = QFileDialog.getOpenFileNames(
            self, "Ajouter des PDF", "", "Fichiers PDF (*.pdf)")
        self.add_paths(paths)

    def add_paths(self, paths: List[str]):
        """Ajoute des PDF à la liste ; tout autre fichier est ignoré."""
        added = self.gallery.add(
            files.canonical(path) for path in paths
            if path.lower().endswith(".pdf") and os.path.isfile(path))
        if added:
            self.statusBar().showMessage(f"{added} document(s) ajouté(s)")

    def dragEnterEvent(self, event):
        if any(url.toLocalFile().lower().endswith(".pdf")
               for url in event.mimeData().urls()):
            event.acceptProposedAction()

    def dropEvent(self, event):
        self.add_paths([url.toLocalFile() for url in event.mimeData().urls()])

    def _show_file(self, path: str):
        """Un fichier vient d'être écrit : sa vignette suit, ou il entre dans la
        liste."""
        if self.gallery.refresh(files.canonical(path)):
            self.statusBar().showMessage(
                f"Vignette mise à jour : {os.path.basename(path)}")
        else:
            self.add_paths([path])

    # ----------------------------------------------------------- ouvrir --
    def open_files(self, paths: List[str]):
        """Ouvre des documents demandés de l'extérieur : ligne de commande,
        « Ouvrir avec » de Windows. Ils entrent aussi dans la liste."""
        self.add_paths(paths)
        listed = self.gallery.paths()
        for path in map(files.canonical, paths):
            if path in listed:
                self.open_document(path)

    def open_document(self, path: str, page: Optional[int] = None):
        """Affiche un document, à cette page s'il y en a une demandée."""
        if not self.tabs.open(path):
            return
        if self.tabs.isHidden():
            self.tabs.show()
            # La visionneuse prend les deux tiers : sa barre d'outils est fournie.
            width = self._splitter.width()
            self._splitter.setSizes([width // 3, width - width // 3])
        panel = self.tabs.currentWidget()
        if page is not None:
            panel.show_page(page)
        panel.focus_pages()

    def open_selected(self):
        if len(self.gallery.selection) == 1:
            self.open_document(self.gallery.selection[0])
        else:
            dialogs.inform(self, "Ouvrir",
                           "Sélectionnez UN seul document (badge « 1 ») pour l'ouvrir, "
                           "ou double-cliquez sur sa vignette.")

    def _return_to_list(self, path: str):
        """Dernier onglet fermé : son document est sélectionné dans la liste."""
        if path in self.gallery.paths():
            self.gallery.select([path])
            self.gallery.reveal(path)
        self.gallery.setFocus()

    # ---------------------------------------------- agir sur la sélection --
    def _with_selection(self, title: str, action: Callable[[List[str]], None],
                        need: str = "Sélectionnez d'abord un ou plusieurs documents.",
                        count: int = 1):
        """Exécute `action(chemins)`, ou explique qu'il faut une sélection."""
        if len(self.gallery.selection) >= count:
            action(list(self.gallery.selection))
        else:
            dialogs.inform(self, title, need)

    def recognise(self):
        self._with_selection("OCR", self.batch.recognise)

    def optimise(self):
        self._with_selection("Optimiser", self.batch.optimise)

    def print(self):
        self._with_selection(
            "Imprimer", self.batch.print,
            "Sélectionnez d'abord un ou plusieurs documents à imprimer.")

    def merge(self):
        self._with_selection(
            "Fusion", lambda paths: self._recycle(self.batch.merge(paths)),
            "Sélectionnez au moins DEUX documents (dans l'ordre voulu) à fusionner.", 2)

    def remove(self):
        self._with_selection("Aucune sélection", self._remove)

    def search(self):
        """Cherche dans la sélection, ou dans toute la liste."""
        query = self.search_edit.text().strip()
        paths = self.gallery.selection or self.gallery.paths()
        results = self.batch.search(paths, query) if query and paths else None
        if results is not None:
            dialog = SearchResultsDialog(results, query, self)
            dialog.opened.connect(self.open_document)
            dialog.show()

    def _show_menu(self, path: str, position):
        """Menu d'un document. S'il fait partie de la sélection, les traitements
        portent sur elle."""
        chosen = list(self.gallery.selection)
        if path not in chosen:
            chosen = [path]
        several = f" ({len(chosen)} documents)" if len(chosen) > 1 else ""
        dialogs.popup(self, position, [
            ("Ouvrir", "eye", lambda: self.open_document(path)),
            ("Renommer…", "edit", lambda: self._rename(path)),
            None,
            (f"OCR…{several}", "ocr", lambda: self.batch.recognise(chosen)),
            (f"Optimiser…{several}", "optimize", lambda: self.batch.optimise(chosen)),
            (f"Imprimer…{several}", "printer", lambda: self.batch.print(chosen)),
            (f"Fusionner…{several}", "merge", self.merge if several else None),
            None,
            (f"Supprimer…{several}", "trash", lambda: self._remove(chosen))])

    # ------------------------------------------ retirer, jeter, renommer --
    def _remove(self, paths: List[str]):
        if not paths:
            return
        names = "\n".join(os.path.basename(path) for path in paths[:10])
        if len(paths) > 10:
            names += f"\n… et {len(paths) - 10} autres"
        choice = dialogs.choose(
            self, "Retirer des documents", f"{names}\n\nQue souhaitez-vous faire ?",
            "Retirer de la liste", "Mettre à la corbeille")
        if choice == "Retirer de la liste":
            for path in paths:
                if self.tabs.close_path(path):       # sinon : travail à garder
                    self.gallery.remove(path)
        elif choice == "Mettre à la corbeille":
            self._recycle(paths)

    def _recycle(self, paths: List[str]):
        """Met des fichiers à la corbeille de Windows. Un fichier qui n'a pas pu y
        aller reste dans la liste."""
        stuck = []
        for path in paths:
            if not self.tabs.close_path(path):
                continue
            if QFile.moveToTrash(path) or not os.path.exists(path):
                self.gallery.remove(path)
            else:
                stuck.append(os.path.basename(path))
        if stuck:
            dialogs.warn(
                self, "Suppression incomplète",
                "Ces fichiers n'ont pas pu être mis à la corbeille (ouverts dans un "
                "autre programme, ou sur un disque sans corbeille). Ils restent en "
                "place :\n\n" + "\n".join(stuck))

    def _rename_only(self, paths: List[str]):
        if len(paths) == 1:
            self._rename(paths[0])

    def _rename(self, path: str):
        name = os.path.basename(path)
        stem, extension = os.path.splitext(name)
        new_name, accepted = QInputDialog.getText(
            self, "Renommer", "Nouveau nom du fichier :", text=stem)
        new_name = new_name.strip()
        if not accepted or not new_name:
            return
        if not new_name.lower().endswith(".pdf"):
            new_name += extension
        if new_name == name:
            return
        problem = files.name_problem(new_name)
        new_path = os.path.join(os.path.dirname(path), new_name)
        # Un simple changement de casse désigne le même fichier pour Windows.
        if not problem and os.path.exists(new_path) \
                and os.path.normcase(new_path) != os.path.normcase(path):
            problem = "Un fichier de ce nom existe déjà."
        if problem:
            dialogs.warn(self, "Renommer", problem)
            return
        try:
            os.rename(path, new_path)
        except OSError as error:
            dialogs.fail(self, "Renommer",
                         f"« {name} » n'a pas pu être renommé. Il est peut-être ouvert "
                         "dans un autre programme.", error)
            return
        panel = self.tabs.find(path)
        if panel:                            # l'onglet suit, travail compris
            panel.session.relocate(new_path)
        self.gallery.rename(path, new_path)
        self.statusBar().showMessage(f"Renommé : {new_name}")

    # ----------------------------------------------------------- quitter --
    def closeEvent(self, event):
        """Ne ferme pas l'application sur des modifications non enregistrées."""
        if not self.tabs.may_close_all():
            event.ignore()
            return
        tasks.cancel_all()
        self.gallery.stop_loading()
        for panel in self.tabs.panels():
            panel.close()
        super().closeEvent(event)
