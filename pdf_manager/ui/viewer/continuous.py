"""
continuous.py
=============
Pages les unes sous les autres, à la largeur voulue.

On sélectionne une page d'un clic, on la déplace en la glissant, et on y trace
quand un outil d'annotation est actif. Les points échangés avec le reste de
l'application sont ceux de la page affichée, en points PDF : seul ce module
connaît les pixels de l'écran.
"""

from __future__ import annotations

from typing import Iterable, List, Optional

import pymupdf
from PySide6.QtCore import QPoint, QPointF, QRect, Qt, QTimer, Signal
from PySide6.QtGui import QColor, QPainter, QPen, QPixmap
from PySide6.QtWidgets import (
    QApplication, QLabel, QScrollArea, QVBoxLayout, QWidget,
)

from .. import rendering, theme
from . import page_drag, previews, tools
from .session import Session

PAGE_WIDTH = 780                 # largeur d'une page à 100 %, en pixels
_FRAME = 14                      # marges et bordure autour d'une page


class InsertGap(QWidget):
    """Ligne entre deux pages : d'un clic, elle devient le point où « Coller »
    insère les pages ; pendant un glisser, elle montre où elles tomberont."""

    clicked = Signal(int)

    def __init__(self, position: int, width: int):
        super().__init__()
        self.position = position             # insertion avant cette page
        self._chosen = self._target = self._hint = self._hover = False
        self.setFixedSize(max(60, width), 18)
        self.setCursor(Qt.PointingHandCursor)
        self.setToolTip(
            "Cliquer : définir le point d'insertion du collage (Ctrl+V). "
            "Déposer une page ici pour la déplacer.")

    def set_chosen(self, chosen: bool):
        """Point d'insertion du collage."""
        self._chosen = chosen
        self.update()

    def set_drop(self, target: bool, hint: bool):
        """Pendant un glisser : cette ligne est la cible, ou un simple repère."""
        if (target, hint) != (self._target, self._hint):
            self._target, self._hint = target, hint
            self.update()

    def enterEvent(self, event):
        self._hover = True
        self.update()
        super().enterEvent(event)

    def leaveEvent(self, event):
        self._hover = False
        self.update()
        super().leaveEvent(event)

    def mousePressEvent(self, event):
        if event.button() == Qt.LeftButton:
            self.clicked.emit(self.position)
        else:
            super().mousePressEvent(event)

    def paintEvent(self, event):
        if self._target:
            color, width, dot = theme.NAVY, 5, 5
        elif self._chosen:
            color, width, dot = theme.GOLD, 3, 3
        elif self._hint:
            color, width, dot = theme.MARK, 1, 2
        elif self._hover:
            color, width, dot = theme.INK_FAINT, 1, 3
        else:
            return
        painter = QPainter(self)
        middle = self.height() // 2
        painter.setPen(QPen(QColor(color), width))
        painter.drawLine(dot + 3, middle, self.width() - dot - 4, middle)
        painter.setPen(Qt.NoPen)
        painter.setBrush(QColor(color))
        for left in (2, self.width() - 2 * dot - 3):
            painter.drawEllipse(left, middle - dot, 2 * dot + 1, 2 * dot + 1)
        painter.end()


class _Column(QWidget):
    """Colonne des pages et des lignes d'insertion, où se déposent les pages."""

    pagesDropped = Signal(list, int)         # pages, position de dépôt

    def __init__(self, view: QWidget):
        super().__init__()
        self._view = view
        self.gaps: List[InsertGap] = []
        self.setAcceptDrops(True)

    def _nearest(self, event) -> InsertGap:
        y = event.position().y()
        return min(self.gaps, key=lambda gap: abs(gap.geometry().center().y() - y))

    def _show_target(self, target: Optional[InsertGap], hint: bool = True):
        for gap in self.gaps:
            gap.set_drop(gap is target, hint)

    def dragEnterEvent(self, event):
        if page_drag.pages(event, self._view):
            self._show_target(None)
            event.acceptProposedAction()

    def dragMoveEvent(self, event):
        self._show_target(self._nearest(event))
        event.acceptProposedAction()

    def dragLeaveEvent(self, event):
        self._show_target(None, hint=False)

    def dropEvent(self, event):
        self._show_target(None, hint=False)
        moved, position = page_drag.pages(event, self._view), self._nearest(event).position
        if moved:
            event.acceptProposedAction()
            # Une fois le glisser terminé : déplacer refait toute la colonne.
            QTimer.singleShot(0, lambda: self.pagesDropped.emit(moved, position))


class PageView(QLabel):
    """Une page : image, repères de sélection et tracé en cours."""

    clicked = Signal(int)
    dragged = Signal(int)                       # glisser de pages à commencer
    strokeStarted = Signal(int, object)         # page, point
    strokeMoved = Signal(int, object, object)   # page, départ, point
    strokeEnded = Signal(int, object)           # page, points
    doubleClicked = Signal(int, object)         # page, point
    menuRequested = Signal(int, object, object)  # page, point, position à l'écran

    def __init__(self, index: int, sheet: "pymupdf.Rect", width: int):
        super().__init__()
        self.index = index
        self.drawn = False
        self.scale = width / max(1.0, sheet.width)      # pixels par point
        self._sheet = sheet
        self._tool: Optional[str] = None
        self._pen: Optional[tools.Pen] = None
        self._stroke: List[QPoint] = []                 # tracé en cours
        self._press: Optional[QPoint] = None            # clic, ou début de glisser
        self._picked = None
        self._selected_text: List["pymupdf.Rect"] = []
        self.setAlignment(Qt.AlignCenter)
        self.setMinimumSize(width + _FRAME, int(sheet.height * self.scale) + _FRAME)
        self.set_selected(False)

    # ------------------------------------------------------- affichage --
    def draw(self, pixmap: QPixmap):
        """Affiche l'image de la page ; une image nulle libère la mémoire."""
        self.drawn = not pixmap.isNull()
        self.setPixmap(pixmap)

    def set_selected(self, selected: bool):
        frame = (theme.spine(theme.GOLD, theme.GOLD_WASH) if selected else
                 f"border:1px solid {theme.BORDER};background:{theme.SURFACE};")
        self.setStyleSheet("margin:6px;" + frame)

    def set_tool(self, tool: Optional[str], pen: Optional[tools.Pen]):
        self._tool, self._pen, self._stroke = tool, pen, []
        self.setCursor(tools.cursor(tool))
        self.update()

    def set_marks(self, picked, selected_text: Iterable):
        """Cadre de l'annotation reprise, et lignes de texte sélectionnées."""
        self._picked, self._selected_text = picked, list(selected_text)
        self.update()

    def paintEvent(self, event):
        super().paintEvent(event)
        moving = len(self._stroke) > 1
        if not (moving or self._picked or self._selected_text):
            return
        painter = QPainter(self)
        painter.setRenderHint(QPainter.Antialiasing)
        previews.paint_selected_text(
            painter, [self.to_screen(rect) for rect in self._selected_text])
        if self._picked:
            # Le cadre suit la souris : il montre où l'annotation va atterrir.
            frame = self.to_screen(self._picked)
            if moving and self._tool == tools.PICK:
                frame.translate(self._stroke[-1] - self._stroke[0])
            previews.paint_frame(painter, frame, handles=not moving)
        if moving and self._tool not in (tools.PICK, tools.TEXT_SELECT):
            previews.paint_stroke(painter, self._tool, self._stroke, self._pen,
                                  self.scale)
        painter.end()

    # ------------------------------------------------------ coordonnées --
    def _corner(self) -> QPointF:
        """Coin haut gauche de la page, centrée dans le cadre."""
        return QPointF((self.width() - self._sheet.width * self.scale) / 2,
                       (self.height() - self._sheet.height * self.scale) / 2)

    def to_page(self, position) -> "pymupdf.Point":
        """Position dans le cadre, en point de la page (rabattu à l'intérieur)."""
        point = (QPointF(position) - self._corner()) / self.scale
        return pymupdf.Point(min(max(point.x(), 0), self._sheet.width),
                             min(max(point.y(), 0), self._sheet.height))

    def to_screen(self, rect) -> QRect:
        """Rectangle de la page, en position dans le cadre."""
        corner = self._corner()
        return QRect(int(rect.x0 * self.scale + corner.x()),
                     int(rect.y0 * self.scale + corner.y()),
                     max(4, int(rect.width * self.scale)),
                     max(4, int(rect.height * self.scale)))

    # ----------------------------------------------------------- souris --
    def mousePressEvent(self, event):
        if event.button() != Qt.LeftButton:
            super().mousePressEvent(event)
        elif self._tool:
            self._stroke = [event.pos()]
            self.strokeStarted.emit(self.index, self.to_page(event.pos()))
        else:
            # Le clic n'est validé qu'au relâchement : au-delà d'un certain
            # déplacement, c'est un glisser de pages.
            self._press = event.pos()

    def mouseMoveEvent(self, event):
        position = event.pos()
        if self._stroke:
            if self._tool not in tools.FREEHAND:
                self._stroke = [self._stroke[0], position]
            elif (position - self._stroke[-1]).manhattanLength() >= 2:
                self._stroke.append(position)
            self.strokeMoved.emit(self.index, self.to_page(self._stroke[0]),
                                  self.to_page(position))
            self.update()
        elif self._press is not None and (
                (position - self._press).manhattanLength()
                >= QApplication.startDragDistance()):
            self._press = None
            self.dragged.emit(self.index)

    def mouseReleaseEvent(self, event):
        if event.button() != Qt.LeftButton:
            super().mouseReleaseEvent(event)
        elif self._stroke:
            stroke, self._stroke = self._stroke, []
            self.update()
            if len(stroke) == 1:
                stroke *= 2                      # simple clic : début = fin
            self.strokeEnded.emit(self.index, [self.to_page(p) for p in stroke])
        elif self._press is not None:
            self._press = None
            self.clicked.emit(self.index)

    def mouseDoubleClickEvent(self, event):
        if event.button() == Qt.LeftButton:
            self.doubleClicked.emit(self.index, self.to_page(event.pos()))

    def contextMenuEvent(self, event):
        self.menuRequested.emit(self.index, self.to_page(event.pos()),
                                event.globalPos())


class ContinuousView(QScrollArea):
    """Toutes les pages d'un document. Seules celles proches de l'écran sont
    dessinées : la mémoire reste bornée, quel que soit leur nombre."""

    pagesDropped = Signal(list, int)
    gapClicked = Signal(int)
    pageClicked = Signal(int)
    strokeStarted = Signal(int, object)
    strokeMoved = Signal(int, object, object)
    strokeEnded = Signal(int, object)
    doubleClicked = Signal(int, object)
    menuRequested = Signal(int, object, object)

    def __init__(self, session: Session):
        super().__init__()
        self._session = session
        self.zoom = 1.0
        self.page_views: List[PageView] = []
        self._selected: List[int] = []
        self._insert_point: Optional[int] = None
        self._tool = None, None                  # outil actif et son trait
        self._marks: dict = {}                   # page -> (cadre, texte sélectionné)
        self._column = _Column(self)
        self._column.pagesDropped.connect(self.pagesDropped)
        self._layout = QVBoxLayout(self._column)
        self._layout.setAlignment(Qt.AlignHCenter | Qt.AlignTop)
        self.setWidget(self._column)
        self.setWidgetResizable(True)
        self.setFocusPolicy(Qt.ClickFocus)       # active les raccourcis de pages
        self._timer = QTimer(self, singleShot=True, interval=15)
        self._timer.timeout.connect(self._draw_visible)
        self.verticalScrollBar().valueChanged.connect(self._schedule)
        session.pagesChanged.connect(self.rebuild)
        session.pageChanged.connect(self._redraw)
        self.rebuild()

    # ------------------------------------------------------------ pages --
    def set_zoom(self, zoom: float):
        self.zoom = zoom
        self.rebuild()

    def _page_width(self) -> int:
        return int(PAGE_WIDTH * self.zoom)

    def rebuild(self):
        """Refait la colonne. Chaque page réserve sa place ; elle n'est dessinée
        qu'en approchant de l'écran."""
        while self._layout.count():
            self._layout.takeAt(0).widget().deleteLater()
        self._column.gaps, self.page_views = [], []
        for page in self._session.doc:
            self._add_gap(page.number)
            self._add_page(page.number, page.rect)
        self._add_gap(len(self.page_views))
        self._schedule()

    def _add_gap(self, position: int):
        gap = InsertGap(position, self._page_width())
        gap.set_chosen(position == self._insert_point)
        gap.clicked.connect(self.gapClicked)
        self._column.gaps.append(gap)
        self._layout.addWidget(gap)

    def _add_page(self, index: int, sheet: "pymupdf.Rect"):
        view = PageView(index, sheet, self._page_width())
        view.set_selected(index in self._selected)
        view.set_tool(*self._tool)
        view.set_marks(*self._marks.get(index, (None, ())))
        view.clicked.connect(self.pageClicked)
        view.dragged.connect(self._drag)
        for name in ("strokeStarted", "strokeMoved", "strokeEnded", "doubleClicked",
                     "menuRequested"):
            getattr(view, name).connect(getattr(self, name))
        self.page_views.append(view)
        self._layout.addWidget(view)

    def _redraw(self, index: int):
        if self.page_views[index].drawn:
            self._draw(self.page_views[index])

    def _draw(self, view: PageView):
        page = self._session.doc[view.index]
        view.draw(QPixmap.fromImage(rendering.render(page, view.scale)))

    def _schedule(self):
        """Demande le dessin des pages visibles, groupé : une fois pour plusieurs
        crans de molette."""
        if not self._timer.isActive():
            self._timer.start()

    def _draw_visible(self):
        if self._session.doc.is_closed:
            return
        self._layout.activate()
        height = max(1, self.viewport().height())
        top = self.verticalScrollBar().value()
        for view in self.page_views:
            near = (view.y() + view.height() >= top - height
                    and view.y() <= top + 2 * height)
            if near and not view.drawn:
                self._draw(view)
            elif view.drawn and not near:
                view.draw(QPixmap())

    def resizeEvent(self, event):
        super().resizeEvent(event)
        self._schedule()

    def showEvent(self, event):
        super().showEvent(event)
        self._schedule()

    # ------------------------------------------- sélection et déplacement --
    def set_selected(self, indices: List[int]):
        self._selected = indices
        for view in self.page_views:
            view.set_selected(view.index in indices)

    def set_insert_point(self, position: Optional[int]):
        self._insert_point = position
        for gap in self._column.gaps:
            gap.set_chosen(gap.position == position)

    def _drag(self, index: int):
        """Emporte la sélection si la page en fait partie, sinon elle seule."""
        picture = self.page_views[index].pixmap()
        if not picture.isNull():
            picture = picture.scaledToWidth(min(160, picture.width()),
                                            Qt.SmoothTransformation)
        page_drag.start(self, self._selected if index in self._selected else [index],
                        picture)

    # ------------------------------------------------------ annotations --
    def set_tool(self, tool: Optional[str], pen: Optional[tools.Pen]):
        self._tool = tool, pen
        for view in self.page_views:
            view.set_tool(tool, pen)

    def set_marks(self, marks: dict):
        """Repères à montrer : pour chaque page concernée, le cadre de l'annotation
        reprise (ou None) et les lignes de texte sélectionnées."""
        for index in self._marks.keys() | marks.keys():
            if index < len(self.page_views):
                self.page_views[index].set_marks(*marks.get(index, (None, ())))
        self._marks = marks
