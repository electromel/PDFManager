"""
session.py
==========
Un document ouvert : son contenu en mémoire, son fichier, ce qu'il reste à
enregistrer.

Toute modification passe par `Session.edit` : c'est là que l'état « modifié » est
tenu et que les vues sont prévenues.
"""

from __future__ import annotations

import os
from typing import Callable, Optional

import pymupdf
from PySide6.QtCore import QObject, Signal

from ...core import document, files


class Session(QObject):
    stateChanged = Signal()          # nom du fichier, ou modifications en attente
    pageChanged = Signal(int)        # contenu d'une page
    pagesChanged = Signal()          # nombre, ordre ou rotation des pages
    replaced = Signal()              # les numéros d'objets retenus sont périmés

    def __init__(self, path: str, doc: "pymupdf.Document", password: str = "",
                 parent: Optional[QObject] = None):
        super().__init__(parent)
        self.path = files.canonical(path)
        self.doc = doc
        self.password = password     # pour rouvrir un document protégé
        self.modified = False

    @property
    def title(self) -> str:
        """Nom du fichier, suivi d'un astérisque s'il reste à enregistrer."""
        return os.path.basename(self.path) + "*" * self.modified

    def edit(self, action: Callable, page: Optional[int] = None):
        """Exécute `action(doc)` et renvoie son résultat. Une valeur fausse veut
        dire que rien n'a changé. `page` : la seule page touchée, s'il n'y en a
        qu'une ; les autres ne sont alors pas redessinées."""
        result = action(self.doc)
        if result:
            self._set_modified(True)
            if page is None:
                self.pagesChanged.emit()
            else:
                self.pageChanged.emit(page)
        return result

    def replace(self, data: bytes) -> None:
        """Poursuit avec cette version du document, qui reste à enregistrer."""
        self._adopt(data)
        self._set_modified(True)
        self.pagesChanged.emit()

    # --------------------------------------------------------- fichier --
    def write(self, path: str) -> None:
        """Écrit le document dans ce fichier, qui devient le sien. En cas d'échec,
        les modifications restent à enregistrer."""
        data = document.to_bytes(self.doc)
        self._adopt(data)            # l'écriture renumérote les objets
        files.write_bytes(path, data)
        self.path = files.canonical(path)
        self._set_modified(False)

    def reload(self) -> None:
        """Relit le fichier, qu'un traitement vient de remplacer."""
        with open(self.path, "rb") as f:
            self._adopt(f.read())
        self._set_modified(False)
        self.pagesChanged.emit()

    def relocate(self, path: str) -> None:
        """Le fichier a changé de nom ou de dossier."""
        self.path = files.canonical(path)
        self.stateChanged.emit()

    def close(self) -> None:
        if not self.doc.is_closed:
            self.doc.close()

    def _adopt(self, data: bytes) -> None:
        fresh = document.open_bytes(data, self.password)
        self.doc.close()
        self.doc = fresh
        self.replaced.emit()

    def _set_modified(self, modified: bool) -> None:
        self.modified = modified
        self.stateChanged.emit()
