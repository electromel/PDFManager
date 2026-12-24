"""
gallery.py
==========
Documents de la liste, en vignettes triées par nom, et leur sélection.

La sélection est numérotée : c'est l'ordre dans lequel les documents seront
fusionnés ou imprimés.
"""

from __future__ import annotations

import os
from typing import Dict, Iterable, List, Optional

import pymupdf
from PySide6.QtCore import QEvent, Qt, QTimer, Signal
from PySide6.QtGui import QPixmap
from PySide6.QtWidgets import (
    QFrame, QLabel, QPushButton, QScrollArea, QSizePolicy, QVBoxLayout, QWidget,
)

from ...core import ocr
from ...core.log import logger
from .. import rendering, theme
from ..flowlayout import FlowLayout

THUMB = 260                      # plus grand côté de la première page, en pixels
CARD = 300                       # largeur d'une carte


class PdfCard(QFrame):
    """Un document : première page, nom, nombre de pages."""

    clicked = Signal(str)
    doubleClicked = Signal(str)
    menuRequested = Signal(str, object)      # chemin, position à l'écran

    def __init__(self, path: str):
        super().__init__()
        self._number: Optional[int] = None   # rang dans la sélection
        self._active = False                 # affiché dans l'onglet courant
        self.setObjectName("PdfCard")
        self.setFocusPolicy(Qt.ClickFocus)   # au clavier : par les flèches
        self.setFixedWidth(CARD)
        self.setSizePolicy(QSizePolicy.Fixed, QSizePolicy.Fixed)
        self.thumb = QLabel("…")
        self.thumb.setFixedHeight(THUMB + 16)
        self.thumb.setStyleSheet(f"background:{theme.THUMB};border-radius:0;"
                                 f"border:1px solid {theme.BORDER};")
        self.name_label = QLabel()
        self.name_label.setWordWrap(True)
        self.name_label.setFixedHeight(46)
        self.pages_label = QLabel()
        self.pages_label.setStyleSheet(f"color:{theme.INK_FAINT};font-size:10px;"
                                       "font-family:Consolas,monospace;")
        column = QVBoxLayout(self)
        column.setContentsMargins(12, 12, 12, 12)
        column.setSpacing(8)
        for label in (self.thumb, self.name_label, self.pages_label):
            label.setAlignment(Qt.AlignCenter)
            column.addWidget(label)
        self.name_label.setAlignment(Qt.AlignHCenter | Qt.AlignTop)
        self.badge = QLabel(self.thumb)
        self.badge.setAlignment(Qt.AlignCenter)
        self.badge.setGeometry(12, 12, 36, 36)
        self.badge.setStyleSheet(
            f"background:{theme.GOLD};color:{theme.INK};border-radius:18px;"
            f"font-weight:bold;border:2px solid {theme.SURFACE};")
        self.set_path(path)
        self.set_number(None)

    def set_path(self, path: str):
        self.path = path
        self.name_label.setText(os.path.basename(path))
        self._describe()

    def set_number(self, number: Optional[int]):
        self._number = number
        self.badge.setVisible(number is not None)
        self.badge.setText(str(number or ""))
        self._apply_style()
        self._describe()

    def _describe(self):
        """Ce qu'annonce un lecteur d'écran."""
        self.setAccessibleName(", ".join(filter(None, (
            self.name_label.text(), self.pages_label.text(),
            self._number and f"sélectionné, numéro {self._number}"))))

    def set_active(self, active: bool):
        if self._active != active:
            self._active = active
            self._apply_style()

    def _apply_style(self):
        if self._number is not None or self._active:
            wash = theme.GOLD_PALE if self._number is None else theme.GOLD_WASH
            style = "#PdfCard{%s}" % theme.spine(theme.GOLD, wash)
        else:
            style = "#PdfCard{%s}#PdfCard:hover{%s}" % (
                theme.spine("transparent", theme.SURFACE),
                theme.spine(theme.NAVY, theme.SURFACE, theme.BORDER_STRONG))
        self.setStyleSheet(style + "#PdfCard:focus{%s}" % "".join(
            f"border-{side}-color:{theme.NAVY};" for side in ("top", "right", "bottom")))

    def load(self):
        """Lit le fichier : vignette et nombre de pages."""
        picture, notice, pages = QPixmap(), "PDF illisible", "0 page(s)"
        try:
            with pymupdf.open(self.path) as doc:
                if doc.needs_pass:
                    notice, pages = "🔒 Protégé par mot de passe", "protégé"
                else:
                    pages = f"{doc.page_count} page(s)"
                    picture = rendering.thumbnail(doc[0], THUMB,
                                                  self.devicePixelRatioF())
                    pages += " · sans texte" * ocr.lacks_text(doc)
        except Exception as error:           # l'utilisateur lit « illisible »
            logger.info("%s illisible : %s", self.path, error)
        self.thumb.setPixmap(picture)
        if picture.isNull():
            self.thumb.setText(notice)
        self.pages_label.setText(pages)
        self._describe()

    # ----------------------------------------------------------- souris --
    def mousePressEvent(self, event):
        if event.button() == Qt.LeftButton:
            self.clicked.emit(self.path)
        super().mousePressEvent(event)

    def mouseDoubleClickEvent(self, event):
        if event.button() == Qt.LeftButton:
            self.doubleClicked.emit(self.path)
        super().mouseDoubleClickEvent(event)

    def contextMenuEvent(self, event):
        self.menuRequested.emit(self.path, event.globalPos())


class Gallery(QScrollArea):
    selectionChanged = Signal()
    opened = Signal(str)                     # double-clic sur un document
    menuRequested = Signal(str, object)      # chemin, position à l'écran
    lastListWanted = Signal()

    def __init__(self):
        super().__init__()
        self.selection: List[str] = []       # dans l'ordre des numéros
        self._cards: Dict[str, PdfCard] = {}         # dans l'ordre d'affichage
        self._to_load: List[PdfCard] = []
        content = QWidget()
        self._flow = FlowLayout(content)
        self.setWidgetResizable(True)
        self.setWidget(content)
        self.setAccessibleName("Documents")
        self._welcome = QWidget(content)     # tant que la liste est vide
        column = QVBoxLayout(self._welcome)
        column.setSpacing(18)
        column.setAlignment(Qt.AlignCenter)
        hint = QLabel("Glissez-déposez des fichiers PDF ici\n"
                      "ou ajoutez-les avec Ctrl+O")
        hint.setAlignment(Qt.AlignCenter)
        hint.setStyleSheet(f"color:{theme.INK_FAINT};")
        self._last_list = QPushButton()
        self._last_list.clicked.connect(self.lastListWanted)
        column.addWidget(hint)
        column.addWidget(self._last_list, alignment=Qt.AlignCenter)
        self.offer(0)
        self._timer = QTimer(self, singleShot=True, interval=0)
        self._timer.timeout.connect(self._load_next)

    def paths(self) -> List[str]:
        return list(self._cards)

    def offer(self, count: int):
        """Propose, tant que la liste est vide, de reprendre la précédente, si elle
        contenait des documents."""
        self._last_list.setText(f"Reprendre la dernière liste ({count} document"
                                + "s" * (count > 1) + ")")
        self._last_list.setVisible(count > 0)

    def column_width(self) -> int:
        """Largeur à laquelle une colonne de documents tient tout juste."""
        margins = self._flow.contentsMargins()
        return (margins.left() + CARD + margins.right() + 2 * self.frameWidth()
                + self.verticalScrollBar().sizeHint().width())

    # -------------------------------------------------------- documents --
    def add(self, paths: Iterable[str]) -> int:
        """Ajoute des documents ; ceux qui y sont déjà sont ignorés. Renvoie le
        nombre d'ajouts."""
        added = [path for path in dict.fromkeys(paths) if path not in self._cards]
        for path in added:
            card = self._cards[path] = PdfCard(path)
            card.clicked.connect(self.toggle)
            card.doubleClicked.connect(self.opened)
            card.menuRequested.connect(self.menuRequested)
            self._to_load.append(card)
        self._arrange()
        self._timer.start()
        return len(added)

    def remove(self, path: str):
        """Retire un document de la liste, sans toucher au fichier."""
        card = self._cards.pop(path)
        self._flow.removeWidget(card)
        card.deleteLater()
        if card in self._to_load:
            self._to_load.remove(card)
        self._welcome.setVisible(not self._cards)
        self.select(kept for kept in self.selection if kept != path)

    def rename(self, old: str, new: str):
        """Le fichier a changé de nom ; sa carte et son numéro le suivent."""
        card = self._cards.pop(old)
        card.set_path(new)
        self._cards[new] = card
        self._arrange()
        self.select(new if path == old else path for path in self.selection)

    def refresh(self, path: str) -> bool:
        """Relit un document qui vient d'être modifié. Renvoie False s'il n'est
        pas dans la liste."""
        if path in self._cards:
            self._cards[path].load()
        return path in self._cards

    def _arrange(self):
        """Range les cartes par nom de fichier, sans égard aux majuscules."""
        self._cards = dict(sorted(self._cards.items(),
                                  key=lambda item: os.path.basename(item[0]).lower()))
        for card in self._cards.values():
            self._flow.removeWidget(card)
            self._flow.addWidget(card)
        self._welcome.setVisible(not self._cards)

    def _load_next(self):
        """Dessine une vignette puis rend la main : ajouter beaucoup de documents
        n'immobilise pas la fenêtre."""
        if self._to_load:
            self._to_load.pop(0).load()
            self._timer.start()

    def stop_loading(self):
        self._to_load.clear()

    def event(self, event):
        if event.type() == QEvent.DevicePixelRatioChange:    # autre écran
            self._to_load = list(self._cards.values())
            self._timer.start()
        return super().event(event)

    # -------------------------------------------------------- sélection --
    def select(self, paths: Iterable[str]):
        """Remplace la sélection, numérotée dans l'ordre reçu."""
        self.selection = list(paths)
        for path, card in self._cards.items():
            card.set_number(self.selection.index(path) + 1
                            if path in self.selection else None)
        self.selectionChanged.emit()

    def toggle(self, path: str):
        """Ajoute un document à la sélection, ou l'en retire ; les suivants sont
        alors renumérotés."""
        if path in self.selection:
            self.select(kept for kept in self.selection if kept != path)
        else:
            self.select([*self.selection, path])

    def all_selected(self) -> bool:
        return bool(self._cards) and len(self.selection) == len(self._cards)

    def toggle_all(self):
        self.select([] if self.all_selected() else self._cards)

    def set_active(self, path: str):
        """Signale le document de l'onglet affiché ; aucun si le chemin est vide."""
        for other, card in self._cards.items():
            card.set_active(other == path)
        self.reveal(path)

    def reveal(self, path: str):
        if path in self._cards:
            self.ensureWidgetVisible(self._cards[path])

    # --------------------------------------------------------- clavier --
    def focused(self) -> Optional[str]:
        """Document qui a le focus."""
        return next((path for path, card in self._cards.items() if card.hasFocus()),
                    None)

    def targets(self) -> List[str]:
        """Documents visés par une touche : la sélection, sinon celui qui a le
        focus."""
        return self.selection or list(filter(None, [self.focused()]))

    def keyPressEvent(self, event):
        """Flèches : d'un document à l'autre ; Espace : (dé)sélectionner ; Entrée :
        ouvrir."""
        cards, path, key = list(self._cards.values()), self.focused(), event.key()
        columns = sum(card.y() == cards[0].y() for card in cards)
        steps = {Qt.Key_Left: -1, Qt.Key_Right: 1, Qt.Key_Up: -columns,
                 Qt.Key_Down: columns, Qt.Key_Home: -len(cards), Qt.Key_End: len(cards)}
        if cards and key in steps:
            position = self.paths().index(path) + steps[key] if path else 0
            card = cards[max(0, min(position, len(cards) - 1))]
            card.setFocus()
            self.ensureWidgetVisible(card)
        elif path and key == Qt.Key_Space:
            self.toggle(path)
        elif path and key in (Qt.Key_Return, Qt.Key_Enter):
            self.opened.emit(path)
        else:
            super().keyPressEvent(event)

    def resizeEvent(self, event):
        super().resizeEvent(event)
        self._welcome.setGeometry(0, 0, self.widget().width(), 300)
