"""
icons.py
========
Icônes vectorielles (style Feather), dessinées depuis le SVG écrit ici : aucun
fichier à livrer avec l'application.
"""

from __future__ import annotations

from functools import lru_cache

from PySide6.QtCore import QByteArray, QRectF, Qt
from PySide6.QtGui import QGuiApplication, QIcon, QPainter, QPixmap
from PySide6.QtSvg import QSvgRenderer

from . import theme

SIZE = 22                        # côté d'une icône, dans les barres d'outils

# Corps SVG (24x24) de chaque icône.
_ICONS = {
    "file-plus":  '<path d="M14 2H6a2 2 0 0 0-2 2v16a2 2 0 0 0 2 2h12a2 2 0 0 0 2-2V8z"/>'
                  '<polyline points="14 2 14 8 20 8"/><line x1="12" y1="18" x2="12" y2="12"/>'
                  '<line x1="9" y1="15" x2="15" y2="15"/>',
    "merge":      '<polygon points="12 2 2 7 12 12 22 7 12 2"/>'
                  '<polyline points="2 17 12 22 22 17"/><polyline points="2 12 12 17 22 12"/>',
    "eye":        '<path d="M1 12s4-8 11-8 11 8 11 8-4 8-11 8-11-8-11-8z"/>'
                  '<circle cx="12" cy="12" r="3"/>',
    "check":      '<polyline points="9 11 12 14 22 4"/>'
                  '<path d="M21 12v7a2 2 0 0 1-2 2H5a2 2 0 0 1-2-2V5a2 2 0 0 1 2-2h11"/>',
    "trash":      '<polyline points="3 6 5 6 21 6"/>'
                  '<path d="M19 6v14a2 2 0 0 1-2 2H7a2 2 0 0 1-2-2V6m3 0V4a2 2 0 0 1 2-2h4a2 2 0 0 1 2 2v2"/>'
                  '<line x1="10" y1="11" x2="10" y2="17"/><line x1="14" y1="11" x2="14" y2="17"/>',
    "search":     '<circle cx="11" cy="11" r="8"/><line x1="21" y1="21" x2="16.65" y2="16.65"/>',
    "ocr":        '<path d="M14 2H6a2 2 0 0 0-2 2v16a2 2 0 0 0 2 2h12a2 2 0 0 0 2-2V8z"/>'
                  '<polyline points="14 2 14 8 20 8"/><line x1="16" y1="13" x2="8" y2="13"/>'
                  '<line x1="16" y1="17" x2="8" y2="17"/><polyline points="10 9 9 9 8 9"/>',
    "undo":       '<polyline points="9 14 4 9 9 4"/>'
                  '<path d="M20 20v-7a4 4 0 0 0-4-4H4"/>',
    "redo":       '<polyline points="15 14 20 9 15 4"/>'
                  '<path d="M4 20v-7a4 4 0 0 1 4-4h12"/>',
    "up":         '<polyline points="18 15 12 9 6 15"/>',
    "down":       '<polyline points="6 9 12 15 18 9"/>',
    "close":      '<line x1="18" y1="6" x2="6" y2="18"/><line x1="6" y1="6" x2="18" y2="18"/>',
    "info":       '<circle cx="12" cy="12" r="10"/><line x1="12" y1="16" x2="12" y2="12"/>'
                  '<line x1="12" y1="8" x2="12.01" y2="8"/>',
    "minus":      '<line x1="5" y1="12" x2="19" y2="12"/>',
    "plus":       '<line x1="12" y1="5" x2="12" y2="19"/><line x1="5" y1="12" x2="19" y2="12"/>',
    "fit":        '<path d="M8 3H5a2 2 0 0 0-2 2v3"/><path d="M21 8V5a2 2 0 0 0-2-2h-3"/>'
                  '<path d="M3 16v3a2 2 0 0 0 2 2h3"/><path d="M16 21h3a2 2 0 0 0 2-2v-3"/>',
    "rotate-cw":  '<polyline points="23 4 23 10 17 10"/>'
                  '<path d="M20.49 15a9 9 0 1 1-2.12-9.36L23 10"/>',
    "rotate-ccw": '<polyline points="1 4 1 10 7 10"/>'
                  '<path d="M3.51 15a9 9 0 1 0 2.13-9.36L1 10"/>',
    "save":       '<path d="M19 21H5a2 2 0 0 1-2-2V5a2 2 0 0 1 2-2h11l5 5v11a2 2 0 0 1-2 2z"/>'
                  '<polyline points="17 21 17 13 7 13 7 21"/><polyline points="7 3 7 8 15 8"/>',
    "rows":       '<rect x="6" y="3" width="12" height="7" rx="1"/>'
                  '<rect x="6" y="14" width="12" height="7" rx="1"/>',
    "grid":       '<rect x="3" y="3" width="7" height="7" rx="1"/>'
                  '<rect x="14" y="3" width="7" height="7" rx="1"/>'
                  '<rect x="3" y="14" width="7" height="7" rx="1"/>'
                  '<rect x="14" y="14" width="7" height="7" rx="1"/>',
    "edit":       '<path d="M11 4H4a2 2 0 0 0-2 2v14a2 2 0 0 0 2 2h14a2 2 0 0 0 2-2v-7"/>'
                  '<path d="M18.5 2.5a2.121 2.121 0 0 1 3 3L12 15l-4 1 1-4 9.5-9.5z"/>',
    "highlight":  '<path d="M12 20h9"/>'
                  '<path d="M16.5 3.5a2.121 2.121 0 0 1 3 3L7 19l-4 1 1-4L16.5 3.5z"/>',
    "copy":       '<rect x="9" y="9" width="13" height="13" rx="2" ry="2"/>'
                  '<path d="M5 15H4a2 2 0 0 1-2-2V4a2 2 0 0 1 2-2h9a2 2 0 0 1 2 2v1"/>',
    "scissors":   '<circle cx="6" cy="6" r="3"/><circle cx="6" cy="18" r="3"/>'
                  '<line x1="20" y1="4" x2="8.12" y2="15.88"/>'
                  '<line x1="14.47" y1="14.48" x2="20" y2="20"/>'
                  '<line x1="8.12" y1="8.12" x2="12" y2="12"/>',
    "clipboard":  '<path d="M16 4h2a2 2 0 0 1 2 2v14a2 2 0 0 1-2 2H6a2 2 0 0 1-2-2V6a2 2 0 0 1 2-2h2"/>'
                  '<rect x="8" y="2" width="8" height="4" rx="1" ry="1"/>',
    "text":       '<polyline points="4 7 4 4 20 4 20 7"/>'
                  '<line x1="9" y1="20" x2="15" y2="20"/>'
                  '<line x1="12" y1="4" x2="12" y2="20"/>',
    "pen":        '<path d="M17 3a2.828 2.828 0 1 1 4 4L7.5 20.5 2 22l1.5-5.5L17 3z"/>',
    "line":       '<line x1="4" y1="20" x2="20" y2="4"/>',
    "arrow":      '<line x1="4" y1="20" x2="19" y2="5"/>'
                  '<polyline points="20 11 20 4 13 4"/>',
    "square":     '<rect x="3" y="4" width="18" height="16" rx="2"/>',
    "circle":     '<ellipse cx="12" cy="12" rx="9" ry="7"/>',
    "marker":     '<path d="M15 3l6 6-9 9H6v-6l9-9z"/><line x1="3" y1="22" x2="21" y2="22"/>',
    "pointer":    '<path d="M4 3l7 17 2.2-7 6.8-2.4L4 3z"/>',
    "cursor-text": '<line x1="12" y1="4" x2="12" y2="20"/>'
                  '<line x1="8" y1="4" x2="16" y2="4"/>'
                  '<line x1="8" y1="20" x2="16" y2="20"/>',
    "optimize":   '<path d="M11 3l1.9 4.9L18 9.8l-5.1 1.9L11 17l-1.9-5.3L4 9.8l5.1-1.9L11 3z"/>'
                  '<line x1="18" y1="15" x2="18" y2="21"/>'
                  '<line x1="15" y1="18" x2="21" y2="18"/>',
    "printer":    '<polyline points="6 9 6 2 18 2 18 9"/>'
                  '<path d="M6 18H4a2 2 0 0 1-2-2v-5a2 2 0 0 1 2-2h16a2 2 0 0 1 2 2v5'
                  'a2 2 0 0 1-2 2h-2"/>'
                  '<rect x="6" y="13" width="12" height="9" rx="1"/>',
}


@lru_cache(maxsize=None)
def icon(name: str, color: str = theme.ICON, size: int = SIZE) -> QIcon:
    """Icône de ce nom, vide s'il n'existe pas. Elle est dessinée pour la densité
    de chaque écran, donc nette partout."""
    result = QIcon()
    if name not in _ICONS:
        return result
    svg = (f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 24 24" fill="none" '
           f'stroke="{color}" stroke-width="2" stroke-linecap="round" '
           f'stroke-linejoin="round">{_ICONS[name]}</svg>')
    renderer = QSvgRenderer(QByteArray(svg.encode("utf-8")))
    for density in {screen.devicePixelRatio() for screen in QGuiApplication.screens()}:
        pixels = round(size * density)
        pixmap = QPixmap(pixels, pixels)
        pixmap.fill(Qt.transparent)
        painter = QPainter(pixmap)
        renderer.render(painter, QRectF(0, 0, pixels, pixels))
        painter.end()
        pixmap.setDevicePixelRatio(density)
        result.addPixmap(pixmap)
    return result
