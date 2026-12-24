"""
rendering.py
============
Des pages PDF aux images de Qt.
"""

from __future__ import annotations

import pymupdf
from PySide6.QtCore import Qt
from PySide6.QtGui import QColor, QIcon, QImage, QPainter, QPen, QPixmap

from ..core.log import logger
from . import theme


def render(page: "pymupdf.Page", scale: float) -> QImage:
    """Page rendue à cette échelle (1 pour 72 points par pouce). L'image est nulle
    si la page est illisible."""
    try:
        pix = page.get_pixmap(matrix=pymupdf.Matrix(scale, scale), alpha=False)
    except Exception as error:               # PyMuPDF n'a pas d'erreur dédiée
        logger.warning("Page %d illisible : %s", page.number + 1, error)
        return QImage()
    image = QImage(pix.samples, pix.width, pix.height, pix.stride,
                   QImage.Format_RGB888)
    # QImage pointe sur la mémoire de MuPDF, libérée avec `pix` : la copie est
    # indispensable, pas une précaution.
    return image.copy()


def thumbnail(page: "pymupdf.Page", size: int) -> QPixmap:
    """Page rendue pour tenir dans un carré de `size` pixels."""
    longest = max(1.0, page.rect.width, page.rect.height)
    return QPixmap.fromImage(render(page, size / longest))


def color_swatch(rgb, size: int = 18) -> QIcon:
    """Pastille de couleur pour les menus. La couleur est au format du PDF, de 0
    à 1 ; None est représenté par un carré barré."""
    pixmap = QPixmap(size, size)
    pixmap.fill(Qt.transparent)
    painter = QPainter(pixmap)
    painter.setRenderHint(QPainter.Antialiasing)
    painter.setBrush(QColor(theme.SURFACE) if rgb is None else QColor.fromRgbF(*rgb))
    painter.setPen(QColor(theme.INK_FAINT))
    painter.drawRoundedRect(1, 1, size - 3, size - 3, 3, 3)
    if rgb is None:
        painter.setPen(QPen(QColor(theme.RED), 2))
        painter.drawLine(3, size - 4, size - 4, 3)
    painter.end()
    return QIcon(pixmap)
