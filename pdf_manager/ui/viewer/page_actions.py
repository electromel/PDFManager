"""
page_actions.py
===============
Opérations sur les pages : déplacer, pivoter, supprimer, copier, couper, coller,
découper, imprimer.

Elles portent sur les pages sélectionnées ; pour celles qui l'admettent, sur tout
le document s'il n'y en a pas.
"""

from __future__ import annotations

import os
from typing import Callable, List, NamedTuple, Optional, Sequence, Tuple

from PySide6.QtCore import QObject, Signal
from PySide6.QtWidgets import QMessageBox

from ...core import files, pages
from .. import dialogs, printing
from .session import Session
from .thumbnails import ThumbnailView


class Clip(NamedTuple):
    """Pages copiées, en un PDF autonome : leur document peut être modifié ou
    refermé avant le collage."""
    data: bytes
    count: int
    source: str


class PageActions(QObject):
    insertPointChanged = Signal(object)      # position, ou None
    filesCreated = Signal(list)              # par une découpe
    selectionNeeded = Signal()               # aucune page choisie
    message = Signal(str)                    # vide : mode d'emploi

    clipboard: Optional[Clip] = None         # commun à tous les documents ouverts

    def __init__(self, session: Session, view: ThumbnailView, window):
        super().__init__(window)
        self._session, self._view, self._window = session, view, window
        self.insert_point: Optional[int] = None      # où coller
        session.pagesChanged.connect(self._check_insert_point)

    def targets(self) -> Tuple[List[int], str]:
        """Pages sélectionnées, ou toutes ; et leur désignation."""
        chosen = self._view.selected()
        if chosen:
            return chosen, "sélection"
        return list(range(self._session.doc.page_count)), "tout le document"

    # ------------------------------------------------- point d'insertion --
    def toggle_insert_point(self, position: int):
        """Choisit où coller, ou y renonce si c'était déjà cet endroit."""
        if position == self.insert_point:
            self._set_insert_point(None)
            self.message.emit("")
            return
        self._set_insert_point(position)
        count = self._session.doc.page_count
        if position == 0:
            where = "avant la page 1"
        elif position == count:
            where = f"après la page {count}"
        else:
            where = f"entre les pages {position} et {position + 1}"
        self.message.emit(f"Point d'insertion {where} — Ctrl+V (ou l'outil Coller) "
                          "collera les pages copiées à cet endroit.")

    def _set_insert_point(self, position: Optional[int]):
        self.insert_point = position
        self.insertPointChanged.emit(position)

    def _check_insert_point(self):
        if self.insert_point is not None \
                and self.insert_point > self._session.doc.page_count:
            self._set_insert_point(None)

    # --------------------------------------------------------- modifier --
    def _reorganise(self, action: Callable):
        """Change le nombre ou l'ordre des pages : le point d'insertion choisi
        désignerait un autre endroit."""
        result = self._session.edit(action)
        if result:
            self._set_insert_point(None)
        return result

    def move(self, indices: List[int], position: int):
        """Déplace ces pages juste avant `position`."""
        moved = self._reorganise(lambda doc: pages.move(doc, indices, position))
        if moved:
            self._view.select(moved)
            self.message.emit(f"{len(moved)} page(s) déplacée(s).")

    def rotate(self, angle: int):
        chosen = self._view.selected()
        targets, scope = self.targets()
        self._session.edit(lambda doc: pages.rotate(doc, targets, angle))
        self._view.select(chosen)            # pour tourner encore les mêmes
        self.message.emit(f"Rotation {angle}° appliquée ({scope}).")

    def delete(self):
        chosen = self._view.selected()
        if not chosen:
            dialogs.inform(self._window, "Aucune sélection", "Sélectionnez d'abord une "
                           "ou plusieurs pages (mode Vignettes).")
            self.selectionNeeded.emit()
            return
        if not self._can_remove(chosen, "Suppression impossible",
                                "Impossible de supprimer toutes les pages du document."):
            return
        if QMessageBox.question(
                self._window, "Supprimer ?",
                f"Supprimer {len(chosen)} page(s) du document ?",
                QMessageBox.Yes | QMessageBox.No, QMessageBox.No) == QMessageBox.Yes:
            self._reorganise(lambda doc: pages.delete(doc, chosen))
            self.message.emit(f"{len(chosen)} page(s) supprimée(s).")

    def _can_remove(self, chosen: List[int], title: str, text: str) -> bool:
        """Un document garde au moins une page."""
        if len(chosen) < self._session.doc.page_count:
            return True
        dialogs.inform(self._window, title, text)
        return False

    # --------------------------------------------- copier, couper, coller --
    def copy(self):
        chosen = self._view.selected()
        if not chosen and self._session.doc.page_count == 1:
            chosen = [0]
        if not chosen:
            dialogs.inform(self._window, "Copier",
                           "Sélectionnez d'abord une ou plusieurs pages, même non "
                           "contiguës (clic sur chaque page ; Maj+clic : plage).")
        elif self._take(chosen):
            self._announce_clipboard("copiée")

    def cut(self):
        chosen = self._view.selected()
        if not chosen:
            dialogs.inform(self._window, "Couper",
                           "Sélectionnez d'abord une ou plusieurs pages à couper.")
        elif self._can_remove(chosen, "Couper impossible",
                              "Impossible de couper toutes les pages du document.") \
                and self._take(chosen):
            self._reorganise(lambda doc: pages.delete(doc, chosen))
            self._announce_clipboard("coupée")

    def _take(self, chosen: List[int]) -> bool:
        """Met ces pages dans le presse-papiers."""
        try:
            data = pages.copy(self._session.doc, chosen)
        except Exception as error:           # page abîmée
            dialogs.fail(self._window, "Copier", f"Échec de la copie :\n{error}", error)
            return False
        PageActions.clipboard = Clip(data, len(chosen),
                                     os.path.basename(self._session.path))
        return True

    def _announce_clipboard(self, done: str):
        self.message.emit(
            f"{self.clipboard.count} page(s) {done}(s) — collez-les ici ou dans un autre "
            "document ouvert (Ctrl+V ou clic droit).")

    def paste(self, at: Optional[int] = None):
        """Colle avant la page `at`, sinon au point d'insertion, sinon après la
        sélection, sinon à la fin."""
        clip = self.clipboard
        if clip is None:
            dialogs.inform(self._window, "Coller",
                           "Le presse-papiers de pages est vide : copiez ou coupez "
                           "d'abord des pages (Ctrl+C / Ctrl+X).")
            return
        if at is None:
            at = self.insert_point
        if at is None:
            chosen = self._view.selected()
            at = chosen[-1] + 1 if chosen else self._session.doc.page_count
        self._reorganise(lambda doc: pages.paste(doc, clip.data, at))
        self.message.emit(f"{clip.count} page(s) collée(s) en position {at + 1} "
                          f"(depuis {clip.source}).")

    # -------------------------------------------------------- découper --
    def split(self, cut: int):
        """Écrit deux documents à côté de l'original : les pages avant `cut`, puis
        les suivantes."""
        if not 0 < cut < self._session.doc.page_count:
            dialogs.inform(self._window, "Découpe impossible",
                           "La découpe créerait un document vide.")
            return
        outputs = self._ask_part_names()
        if not outputs:
            return
        try:
            parts = pages.split(self._session.doc, cut, self._session.password)
            for path, data in zip(outputs, parts):
                files.write_bytes(path, data)
        except Exception as error:
            dialogs.fail(self._window, "Découpe", f"Échec de la découpe :\n{error}",
                         error)
            return
        self.filesCreated.emit(outputs)
        dialogs.inform(
            self._window, "Découpe terminée",
            "Deux documents ont été créés à côté de l'original :\n\n"
            + "\n".join(os.path.basename(path) for path in outputs))

    def _ask_part_names(self) -> List[str]:
        """Les deux fichiers à écrire. Aucun si l'utilisateur renonce, parce qu'ils
        existent déjà."""
        outputs = [files.with_suffix(self._session.path, suffix)
                   for suffix in ("_partie1", "_partie2")]
        existing = [os.path.basename(path) for path in outputs if os.path.exists(path)]
        if not existing:
            return outputs
        choice = dialogs.choose(
            self._window, "Fichiers existants",
            "Ces fichiers existent déjà :\n\n" + "\n".join(existing),
            "Garder les deux versions", "Remplacer")
        if choice == "Garder les deux versions":
            return [files.free_name(path) for path in outputs]
        return outputs if choice else []

    # -------------------------------------------------------- imprimer --
    # On imprime le document tel qu'il est à l'écran, pas celui du disque.
    def print_document(self):
        """La boîte de Windows propose aussi la sélection, s'il y en a une."""
        self._print([], self._view.selected())

    def print_selection(self):
        self._print(self._view.selected())

    def _print(self, indices: List[int], selection: Sequence[int] = ()):
        if printing.ready(self._window):
            doc = self._session.doc
            self.message.emit(printing.summary(printing.print_pages(
                self._window, printing.pages_of(doc, indices), self._session.title,
                printing.pages_of(doc, selection) if selection else None)))

    def preview(self):
        if printing.ready(self._window):
            printing.preview_pages(self._window, printing.pages_of(self._session.doc),
                                   self._session.title)

    # ------------------------------------------------------- clic droit --
    def show_menu(self, page: int, position):
        """Menu d'une vignette. Hors de la sélection, elle la remplace."""
        if page not in self._view.selected():
            self._view.select([page])
        count = len(self._view.selected())
        what = f"les {count} pages sélectionnées" if count > 1 else "cette page"
        dialogs.popup(self._window, position, [
            ("Pivoter 90° horaire", "rotate-cw", lambda: self.rotate(90)),
            ("Pivoter 90° anti-horaire", "rotate-ccw", lambda: self.rotate(270)),
            None,
            (f"Copier {what}", "copy", self.copy),
            (f"Couper {what}", "scissors", self.cut),
            ("Coller AVANT cette page", "clipboard",
             (lambda: self.paste(page)) if self.clipboard else None),
            ("Coller APRÈS cette page", "clipboard",
             (lambda: self.paste(page + 1)) if self.clipboard else None),
            None,
            (f"Imprimer {what}", "printer", self.print_selection),
            None,
            (f"Supprimer {what}", "trash", self.delete),
            None,
            ("✂  Découper AVANT cette page", "", lambda: self.split(page)),
            ("✂  Découper APRÈS cette page", "", lambda: self.split(page + 1)),
        ])
