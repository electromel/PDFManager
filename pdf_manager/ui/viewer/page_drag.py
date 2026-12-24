"""
page_drag.py
============
Glisser-déposer de pages, à l'intérieur d'une même vue.
"""

from __future__ import annotations

from typing import Iterable, List, Optional

from PySide6.QtCore import QMimeData, Qt
from PySide6.QtGui import QDrag, QPixmap
from PySide6.QtWidgets import QWidget

_MIME = "application/x-pdfmanager-pages"


def payload(view: QWidget, indices: Iterable[int]) -> QMimeData:
    """Pages transportées, signées par leur vue d'origine : déposées dans un autre
    document, ces positions désigneraient d'autres pages."""
    data = QMimeData()
    data.setData(_MIME, f"{id(view)}:{','.join(map(str, indices))}".encode("ascii"))
    return data


def start(view: QWidget, indices: Iterable[int], picture: QPixmap) -> None:
    """Emporte ces pages. Rend la main une fois déposées, ou le geste abandonné."""
    drag = QDrag(view)
    drag.setMimeData(payload(view, indices))
    if not picture.isNull():
        drag.setPixmap(picture)
    drag.exec(Qt.MoveAction)


def pages(event, view: QWidget) -> Optional[List[int]]:
    """Pages transportées, ou None si elles ne viennent pas de cette vue."""
    raw = bytes(event.mimeData().data(_MIME)).decode("ascii", "replace")
    origin, _colon, numbers = raw.partition(":")
    return [int(n) for n in numbers.split(",")] if origin == str(id(view)) else None
