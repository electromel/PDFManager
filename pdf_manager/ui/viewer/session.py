"""
session.py
==========
Un document ouvert : son contenu en mémoire, son fichier, ce qu'il reste à
enregistrer, de quoi revenir en arrière, et sa copie de secours.

Toute modification passe par `Session.edit` : c'est là que l'état d'avant est gardé
et que les vues sont prévenues.
"""

from __future__ import annotations

import os
from typing import Callable, Optional

import pymupdf
from PySide6.QtCore import QObject, QTimer, Signal

from ...core import document, files, recovery
from ...core.history import History

_DELAY = 3000                    # d'une modification à sa copie de secours, en ms


class Session(QObject):
    stateChanged = Signal()          # nom du fichier, modifications en attente
    pageChanged = Signal(int)        # contenu d'une page
    pagesChanged = Signal()          # nombre, ordre ou rotation des pages
    replaced = Signal()              # les numéros d'objets retenus sont périmés

    def __init__(self, path: str, doc: "pymupdf.Document", password: str = "",
                 backup: Optional[recovery.Backup] = None,
                 parent: Optional[QObject] = None):
        """`backup` : la copie de secours d'où vient `doc`, s'il n'a pas été lu dans le
        fichier. Il reste alors à enregistrer."""
        super().__init__(parent)
        self.path = files.canonical(path)
        self.doc = doc
        self.password = password     # pour rouvrir un document protégé
        self.history = History(saved=backup is None)
        # Ce que contenait le fichier dont part ce travail.
        self._content = backup.content if backup else files.digest(self.path)
        self._backup = backup or recovery.Backup()
        self._timer = QTimer(self, singleShot=True, interval=_DELAY)
        self._timer.timeout.connect(self._back_up)
        self.stateChanged.connect(self._follow)

    @property
    def modified(self) -> bool:
        return self.history.modified

    @property
    def title(self) -> str:
        """Nom du fichier, suivi d'un astérisque s'il reste à enregistrer."""
        return os.path.basename(self.path) + "*" * self.modified

    def edit(self, action: Callable, page: Optional[int] = None):
        """Exécute `action(doc)` et renvoie son résultat. Une valeur fausse veut
        dire que rien n'a changé ; une erreur laisse le document tel qu'il était.
        `page` : la seule page touchée, s'il n'y en a qu'une ; les autres ne sont
        alors pas redessinées."""
        before = document.snapshot(self.doc)
        try:
            result = action(self.doc)
        except Exception:
            self._show(before)
            raise
        if result:
            self.history.record(before, page)
            self._announce(page)
        return result

    def replace(self, data: bytes) -> None:
        """Poursuit avec cette version du document, qui reste à enregistrer."""
        before = document.snapshot(self.doc)
        self._adopt(data)
        self.history.record(before)
        self._announce(None)

    def undo(self) -> Optional[int]:
        """Revient avant la dernière modification. Renvoie la page concernée, s'il
        n'y en a qu'une."""
        return self._show(*self.history.undo(document.snapshot(self.doc)))

    def redo(self) -> Optional[int]:
        """Refait ce qui vient d'être annulé."""
        return self._show(*self.history.redo(document.snapshot(self.doc)))

    def _show(self, data: bytes, page: Optional[int] = None) -> Optional[int]:
        self._adopt(data)
        self._announce(page)
        return page

    def _announce(self, page: Optional[int]) -> None:
        self.stateChanged.emit()
        if page is None:
            self.pagesChanged.emit()
        else:
            self.pageChanged.emit(page)

    # --------------------------------------------------------- fichier --
    def outdated(self) -> bool:
        """Un autre programme a-t-il changé le fichier depuis qu'il a été lu ?"""
        return os.path.exists(self.path) and files.digest(self.path) != self._content

    def write(self, path: str) -> None:
        """Écrit le document dans ce fichier, qui devient le sien. En cas d'échec,
        les modifications restent à enregistrer."""
        data = document.to_bytes(self.doc)
        self._adopt(data)            # l'écriture renumérote les objets
        files.write_bytes(path, data)
        self.path = files.canonical(path)
        self._content = files.digest(self.path)
        self.history.mark_saved()
        self.stateChanged.emit()

    def reload(self) -> None:
        """Relit le fichier, qu'un traitement vient de remplacer."""
        self.history = History()
        self._content = files.digest(self.path)
        with open(self.path, "rb") as f:
            self._show(f.read())

    def relocate(self, path: str) -> None:
        """Le fichier a changé de nom ou de dossier."""
        self.path = files.canonical(path)
        self.stateChanged.emit()

    def close(self) -> None:
        self._timer.stop()
        self._backup.discard()
        if not self.doc.is_closed:
            self.doc.close()

    # ------------------------------------------------- copie de secours --
    def _follow(self) -> None:
        """La copie existe tant qu'il reste quelque chose à enregistrer."""
        if not self.modified:
            self._timer.stop()
            self._backup.discard()
        elif not self._timer.isActive():
            self._timer.start()

    def _back_up(self) -> None:
        if not self._backup.write(self.doc, self.path, self._content):
            self._timer.start()      # la précédente s'écrit encore

    def _adopt(self, data: bytes) -> None:
        fresh = document.open_bytes(data, self.password)
        self.doc.close()
        self.doc = fresh
        self.replaced.emit()
