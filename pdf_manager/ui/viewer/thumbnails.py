"""
thumbnails.py
=============
Pages en vignettes. Cette vue tient la sélection de pages, y compris quand
l'autre est affichée.
"""

from __future__ import annotations

from typing import Iterable, List, Optional

from PySide6.QtCore import QRect, QSize, Qt, QTimer, Signal
from PySide6.QtGui import QColor, QIcon, QMouseEvent, QPainter, QPixmap
from PySide6.QtWidgets import (
    QApplication, QListView, QListWidget, QListWidgetItem,
)

from .. import rendering, theme
from . import page_drag
from .session import Session

THUMB = 230                      # côté d'une vignette à 100 %, en pixels
_BATCH = 6                       # vignettes dessinées d'affilée


class ThumbnailView(QListWidget):
    """Un clic ajoute une page à la sélection ou l'en retire. Glisser les pages
    sélectionnées les déplace ; cliquer entre deux vignettes choisit le point
    d'insertion du collage."""

    pagesDropped = Signal(list, int)         # pages, position de dépôt
    gapClicked = Signal(int)
    menuRequested = Signal(int, object)      # page, position à l'écran

    def __init__(self, session: Session):
        super().__init__()
        self._session = session
        self.zoom = 1.0
        self._to_draw: List[int] = []
        self._drop_point: Optional[int] = None       # pendant un glisser
        self._insert_point: Optional[int] = None     # point de collage
        self._empty_press = None                     # clic hors d'une vignette
        self._added_ctrl = False                     # clic simple, traité en Ctrl+clic
        self.setViewMode(QListView.IconMode)
        self.setResizeMode(QListView.Adjust)
        # Surtout pas `Static` : Qt refuserait alors tout dépôt dans la liste.
        self.setMovement(QListView.Snap)
        self.setSelectionMode(QListWidget.ExtendedSelection)
        self.setSpacing(12)
        self.setDragEnabled(True)
        self.setAcceptDrops(True)
        self.viewport().setAcceptDrops(True)
        self.setDropIndicatorShown(False)            # remplacé par notre barre
        self.setContextMenuPolicy(Qt.CustomContextMenu)
        self.customContextMenuRequested.connect(self._ask_menu)
        self._timer = QTimer(self, singleShot=True, interval=0)
        self._timer.timeout.connect(self._draw_some)
        session.pagesChanged.connect(self.rebuild)
        session.pageChanged.connect(self._draw)
        self.rebuild()

    # ------------------------------------------------------- vignettes --
    def set_zoom(self, zoom: float):
        self.zoom = zoom
        self.rebuild()

    def _size(self) -> int:
        return int(THUMB * self.zoom)

    def rebuild(self):
        """Refait la liste, dessinée ensuite par petits lots : un document de
        plusieurs centaines de pages n'immobilise pas la fenêtre."""
        size = self._size()
        blank = QPixmap(size, size)
        blank.fill(Qt.transparent)
        self.setIconSize(QSize(size, size))
        self.clear()
        for number in range(1, self._session.doc.page_count + 1):
            item = QListWidgetItem(QIcon(blank), f"Page {number}")
            item.setTextAlignment(Qt.AlignHCenter)
            self.addItem(item)
        self._to_draw = list(range(self.count()))
        self._timer.start()

    def _draw_some(self):
        if self._session.doc.is_closed:
            return
        batch, self._to_draw = self._to_draw[:_BATCH], self._to_draw[_BATCH:]
        for index in batch:
            self._draw(index)
        if self._to_draw:
            self._timer.start()

    def _draw(self, index: int):
        pixmap = rendering.thumbnail(self._session.doc[index], self._size())
        if not pixmap.isNull():
            self.item(index).setIcon(QIcon(pixmap))

    # ------------------------------------------------------- sélection --
    def selected(self) -> List[int]:
        return sorted(self.row(item) for item in self.selectedItems())

    def select(self, indices: Iterable[int]):
        self.clearSelection()
        for index in indices:
            self.item(index).setSelected(True)

    def toggle(self, index: int):
        self.item(index).setSelected(not self.item(index).isSelected())

    def _ask_menu(self, position):
        item = self.itemAt(position)
        if item is not None:
            self.menuRequested.emit(self.row(item), self.mapToGlobal(position))

    # ------------------------------------------------ entre deux pages --
    def set_insert_point(self, position: Optional[int]):
        self._insert_point = position
        self.viewport().update()

    def _set_drop_point(self, position: Optional[int]):
        if self._drop_point != position:
            self._drop_point = position
            self.viewport().update()

    def _insertion_at(self, position) -> int:
        """Intervalle entre deux vignettes le plus proche de ce point."""
        item = self.itemAt(position)
        if item is not None:
            middle = self.visualItemRect(item).center().x()
            return self.row(item) + (position.x() >= middle)

        def distance(edge) -> int:
            index, x, y = edge
            return (x - position.x()) ** 2 + (y - position.y()) ** 2
        edges = []
        for row in range(self.count()):
            rect = self.visualItemRect(self.item(row))
            edges += [(row, rect.left(), rect.center().y()),
                      (row + 1, rect.right(), rect.center().y())]
        return min(edges, key=distance)[0]

    def _bar(self, position: int) -> QRect:
        """Barre verticale qui montre une insertion avant cette page."""
        if position < self.count():
            rect = self.visualItemRect(self.item(position))
            left = rect.left() - 9
        else:
            rect = self.visualItemRect(self.item(self.count() - 1))
            left = rect.right() + 4
        return QRect(left, rect.top() + 4, 5, rect.height() - 8)

    def paintEvent(self, event):
        super().paintEvent(event)
        painter = QPainter(self.viewport())
        painter.setPen(Qt.NoPen)
        for position, color in ((self._insert_point, theme.GOLD),
                                (self._drop_point, theme.NAVY)):
            if position is not None:
                bar = self._bar(position)
                painter.setBrush(QColor(color))
                painter.drawRoundedRect(bar, 2, 2)
                for top in (bar.top() - 6, bar.bottom() - 2):
                    painter.drawEllipse(bar.center().x() - 4, top, 9, 9)
        painter.end()

    # --------------------------------------------------------- glisser --
    def startDrag(self, _actions):
        indices = self.selected()
        if not indices:
            return
        try:
            page_drag.start(self, indices, self.item(indices[0]).icon().pixmap(110, 110))
        finally:
            self._set_drop_point(None)
            # Qt a mis la liste en état de glisser avant d'appeler startDrag ;
            # sans remise à zéro, les clics suivants sont perturbés.
            self.setState(QListWidget.State.NoState)

    def dragEnterEvent(self, event):
        if page_drag.pages(event, self):
            event.acceptProposedAction()

    def dragMoveEvent(self, event):
        self._set_drop_point(self._insertion_at(event.position().toPoint()))
        event.acceptProposedAction()

    def dragLeaveEvent(self, event):
        self._set_drop_point(None)

    def dropEvent(self, event):
        self._set_drop_point(None)
        moved = page_drag.pages(event, self)
        position = self._insertion_at(event.position().toPoint())
        if moved:
            event.acceptProposedAction()
            # Une fois le glisser terminé : déplacer refait toute la liste.
            QTimer.singleShot(0, lambda: self.pagesDropped.emit(moved, position))

    # ----------------------------------------------------------- clics --
    @staticmethod
    def _with_ctrl(event) -> QMouseEvent:
        return QMouseEvent(event.type(), event.position(), event.globalPosition(),
                           event.button(), event.buttons(),
                           event.modifiers() | Qt.ControlModifier)

    def mousePressEvent(self, event):
        self._empty_press = None
        if event.button() == Qt.LeftButton:
            position = event.position().toPoint()
            if self.itemAt(position) is None:
                self._empty_press = position
            elif not event.modifiers() & (Qt.ControlModifier | Qt.ShiftModifier):
                # Chaque clic ajoute ou retire une page, sans touche à tenir ;
                # Maj+clic garde la sélection d'une plage.
                self._added_ctrl = True
                event = self._with_ctrl(event)
        super().mousePressEvent(event)

    def mouseReleaseEvent(self, event):
        press, self._empty_press = self._empty_press, None
        if self._added_ctrl and event.button() == Qt.LeftButton:
            self._added_ctrl = False
            event = self._with_ctrl(event)
        super().mouseReleaseEvent(event)
        # Simple clic entre deux vignettes, et non un cadre de sélection.
        position = event.position().toPoint()
        if (press is not None and self.count() and self.itemAt(position) is None
                and (position - press).manhattanLength()
                < QApplication.startDragDistance()):
            self.gapClicked.emit(self._insertion_at(position))
