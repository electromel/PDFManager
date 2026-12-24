"""
find_bar.py
===========
Recherche dans le document ouvert : les passages sont surlignés, et l'on va de l'un
à l'autre.

Les pages sont lues par petits groupes, entre deux évènements : un long document
n'immobilise pas la fenêtre, et les passages apparaissent au fil de la lecture.
"""

from __future__ import annotations

import time
from typing import Callable, List, Optional, Tuple

from PySide6.QtCore import QSize, Qt, QTimer, Signal
from PySide6.QtGui import QAction, QKeySequence, QShortcut
from PySide6.QtWidgets import QLabel, QLineEdit, QToolBar

from ...core import text_layer
from .. import icons

_TYPING = 200                    # attente après la dernière lettre saisie, en ms
_SLICE = 0.03                    # durée d'une lecture d'affilée, en secondes

_Place = Tuple[int, int]         # endroit d'un passage : page, rang dans la page


class FindBar(QToolBar):
    dismissed = Signal()

    def __init__(self, viewer):
        super().__init__()
        self._viewer = viewer
        self._session, self._view = viewer.session, viewer.continuous
        self._found: List[Optional[list]] = []       # passages des pages déjà lues
        self._current: Optional[_Place] = None
        self._start: _Place = (0, 0)                 # le premier montré est là ou après
        self._follow = True                          # et l'on défile jusqu'à lui
        self.setObjectName("FindBar")
        self.setMovable(False)
        self.setIconSize(QSize(icons.SIZE, icons.SIZE))
        self.edit = QLineEdit(placeholderText="Rechercher dans ce document…")
        self.edit.setFixedWidth(280)
        self.edit.textChanged.connect(lambda: self._restart(delay=_TYPING))
        self.edit.returnPressed.connect(lambda: self.step(1))
        back = QShortcut(QKeySequence("Shift+Return"), self.edit, lambda: self.step(-1))
        back.setContext(Qt.WidgetShortcut)
        self.status = QLabel()
        self.addWidget(self.edit)
        self._add("up", "Passage précédent", "Maj+F3", lambda: self.step(-1),
                  QKeySequence.FindPrevious)
        self._add("down", "Passage suivant", "F3", lambda: self.step(1),
                  QKeySequence.FindNext)
        self._add("close", "Fermer la recherche", "Échap", self.dismiss)
        self.addWidget(self.status)
        self._timer = QTimer(self, singleShot=True)
        self._timer.timeout.connect(self._read)
        self._session.pagesChanged.connect(
            lambda: self._restart(self._current, follow=False))
        self._session.pageChanged.connect(self._read_again)
        self.hide()

    def _add(self, icon: str, name: str, key: str, slot: Callable, *keys):
        """Bouton. Ses raccourcis valent aussi quand le focus est sur les pages."""
        action = QAction(icons.icon(icon), name, self._viewer)
        action.setToolTip(f"{name}  ({key})")
        action.triggered.connect(lambda: slot())
        action.setShortcuts([QKeySequence(key) for key in keys])
        action.setShortcutContext(Qt.WidgetWithChildrenShortcut)
        self._viewer.addAction(action)
        self.addAction(action)

    # ------------------------------------------------- ouvrir et fermer --
    def open(self, query: str = "", page: Optional[int] = None):
        """Montre la barre. Avec un texte, le cherche à partir de cette page ; sinon,
        attend qu'on le saisisse."""
        self.show()
        if query:
            self.edit.setText(query)
        else:
            self.edit.setFocus()
            self.edit.selectAll()
        self._restart(None if page is None else (page, 0))

    def dismiss(self):
        self.hide()
        self._timer.stop()
        self._found, self._current = [], None
        self._view.set_found({})
        self.dismissed.emit()

    def keyPressEvent(self, event):
        if event.key() == Qt.Key_Escape:
            self.dismiss()
        else:
            super().keyPressEvent(event)

    # ------------------------------------------------- lire le document --
    def _restart(self, start: Optional[_Place] = None, follow: bool = True,
                 delay: int = 0):
        """Reprend la recherche, à partir de cet endroit ou du haut de la vue."""
        if self.isVisible():
            self._found, self._current = [], None
            self._start = start or (self._view.page_at(0), 0)
            self._follow = follow
            self._timer.start(delay)

    def _is_over(self) -> bool:
        return (not self.edit.text().strip()
                or len(self._found) == self._session.doc.page_count)

    def _read(self):
        """Lit quelques pages de plus, une au moins, puis rend la main."""
        doc, query = self._session.doc, self.edit.text()
        if doc.is_closed:
            return
        end = time.monotonic() + _SLICE
        while not self._is_over():
            self._found.append(text_layer.locate(doc[len(self._found)], query))
            if time.monotonic() >= end:
                break
        if self._current is None:
            self._current = self._first_from(self._start)
            if self._current and self._follow:
                self._go()
        self._show_state()
        if not self._is_over():
            self._timer.start(0)

    def _read_again(self, page: int):
        """Cette page a changé ; le passage courant reste le même."""
        if page < len(self._found):
            self._found[page] = text_layer.locate(self._session.doc[page],
                                                  self.edit.text())
            self._current = self._current and self._first_from(self._current)
            self._show_state()

    # ------------------------------------------- d'un passage à l'autre --
    def _places(self) -> List[_Place]:
        """Passages trouvés jusqu'ici, dans l'ordre."""
        return [(page, rank) for page, passages in enumerate(self._found)
                for rank in range(len(passages or ()))]

    def _first_from(self, start: _Place) -> Optional[_Place]:
        """Premier passage à partir de cet endroit ; s'il n'y en a pas, le premier du
        document."""
        places = self._places()
        if places and places[-1] < start:
            return places[0] if self._is_over() else None
        return next((place for place in places if place >= start), None)

    def step(self, by: int):
        """Passe au passage suivant ou précédent, en boucle."""
        if self.isHidden():
            self.open()
        elif self._current:
            places = self._places()
            self._current = places[(places.index(self._current) + by) % len(places)]
            self._go()
            self._show_state()

    def _go(self):
        page, rank = self._current
        self._viewer.show_page(page, self._found[page][rank][0])

    def _show_state(self):
        """Surligne les passages, et dit où l'on en est."""
        marks = {page: (None, passages) for page, passages in enumerate(self._found)
                 if passages}
        if self._current:
            page, rank = self._current
            marks[page] = self._found[page][rank], self._found[page]
        self._view.set_found(marks)
        self.status.setText(self._summary())

    def _summary(self) -> str:
        if self._current:
            places = self._places()
            return (f"{places.index(self._current) + 1} sur {len(places)}"
                    + "…" * (not self._is_over()))
        if not self.edit.text().strip():
            return ""
        if not self._is_over():
            return "Recherche…"
        if any(passages is not None for passages in self._found):
            return "Aucun résultat"
        return "Ce document n'a pas de texte : lancez d'abord l'OCR."
