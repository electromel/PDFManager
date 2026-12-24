"""
rendering.py
============
Des pages PDF aux images de Qt.
"""

from __future__ import annotations

from functools import lru_cache

import pymupdf
from PySide6.QtCore import Qt
from PySide6.QtGui import QColor, QIcon, QImage, QPainter, QPen, QPixmap

from ..core.log import logger
from . import theme


def render(page: "pymupdf.Page", scale: float, density: float = 1.0) -> QImage:
    """Page rendue à cette échelle (1 pour 72 points par pouce). `density` : pixels
    réels par pixel de Qt, 1,5 sur un écran réglé à 150 %. L'image est nulle si la
    page est illisible."""
    zoom = scale * density
    try:
        pix = page.get_pixmap(matrix=pymupdf.Matrix(zoom, zoom), alpha=False)
    except Exception as error:               # PyMuPDF n'a pas d'erreur dédiée
        logger.warning("Page %d illisible : %s", page.number + 1, error)
        return QImage()
    image = QImage(pix.samples, pix.width, pix.height, pix.stride,
                   QImage.Format_RGB888)
    # QImage pointe sur la mémoire de MuPDF, libérée avec `pix` : la copie est
    # indispensable, pas une précaution.
    image = image.copy()
    image.setDevicePixelRatio(density)
    return image


def _thumbnail_scale(page: "pymupdf.Page", size: int) -> float:
    return size / max(1.0, page.rect.width, page.rect.height)


def thumbnail(page: "pymupdf.Page", size: int, density: float) -> QPixmap:
    """Page rendue pour tenir dans un carré de `size` pixels."""
    return QPixmap.fromImage(render(page, _thumbnail_scale(page, size), density))


def placeholder(page: "pymupdf.Page", size: int, density: float) -> QIcon:
    """Image vide aux dimensions exactes de la vignette : elle tient sa place."""
    zoom = _thumbnail_scale(page, size) * density
    area = (page.rect * pymupdf.Matrix(zoom, zoom)).irect
    return _blank(max(1, area.width), max(1, area.height), density)


@lru_cache(maxsize=16)
def _blank(width: int, height: int, density: float) -> QIcon:
    pixmap = QPixmap(width, height)
    pixmap.setDevicePixelRatio(density)
    pixmap.fill(Qt.transparent)
    return QIcon(pixmap)


def color_swatch(rgb, size: int = 18) -> QIcon:
    """Pastille de couleur pour les menus. La couleur est au format du PDF, de 0
    à 1 ; None est représenté par un carré barré."""
    pixmap = QPixmap(2 * size, 2 * size)     # nette aussi sur un écran à 150 %
    pixmap.setDevicePixelRatio(2)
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
