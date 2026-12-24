"""
page_box.py
===========
Numéro de la page affichée ; en saisir un autre y mène.
"""

from __future__ import annotations

from PySide6.QtCore import Qt, Signal
from PySide6.QtWidgets import QAbstractSpinBox, QSpinBox

from .continuous import ContinuousView
from .session import Session


class PageBox(QSpinBox):
    chosen = Signal(int)                     # page saisie, validée par Entrée
    dismissed = Signal()                     # saisie abandonnée

    def __init__(self, session: Session, view: ContinuousView):
        super().__init__(prefix="Page ", minimum=1)
        self._session, self._view = session, view
        self.setButtonSymbols(QAbstractSpinBox.NoButtons)
        self.setAlignment(Qt.AlignCenter)
        self.setAccessibleName("Page affichée")
        self.setToolTip("Aller à une page : son numéro, puis Entrée  (Ctrl+G)")
        session.pagesChanged.connect(self._refresh)
        view.pageShown.connect(self._refresh)
        self._refresh()

    def _refresh(self):
        """Page affichée et nombre de pages, sans gêner une saisie en cours."""
        count = self._session.doc.page_count
        self.setMaximum(count)
        self.setSuffix(f" sur {count}")
        if not self.hasFocus():
            self.setValue(self._view.current_page + 1)

    def ask(self):
        self.setFocus()
        self.selectAll()

    def keyPressEvent(self, event):
        super().keyPressEvent(event)
        if event.key() in (Qt.Key_Return, Qt.Key_Enter):
            self.chosen.emit(self.value() - 1)
        elif event.key() == Qt.Key_Escape:
            self.dismissed.emit()

    def focusOutEvent(self, event):
        super().focusOutEvent(event)
        self._refresh()

    def wheelEvent(self, event):
        """La molette fait défiler les pages, pas leur numéro."""
        event.ignore()
