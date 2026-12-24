"""
previews.py
===========
Ce qui se dessine par-dessus une page sans faire partie du PDF : texte
sélectionné, passages trouvés, annotation reprise, aperçu du tracé en cours.
"""

from __future__ import annotations

import math
from typing import Sequence

from PySide6.QtCore import QPoint, QPointF, QRect, Qt
from PySide6.QtGui import QColor, QPainter, QPainterPath, QPen, QPolygonF

from .. import theme
from . import tools


def paint_selected_text(painter: QPainter, rects: Sequence[QRect]) -> None:
    wash = QColor(theme.NAVY)
    wash.setAlpha(60)
    for rect in rects:
        painter.fillRect(rect, wash)


def paint_passage(painter: QPainter, zones: Sequence[QRect], current: bool) -> None:
    """Passage trouvé par la recherche ; le passage courant est encadré."""
    wash = QColor(theme.GOLD)
    wash.setAlpha(110 if current else 70)
    for zone in zones:
        painter.fillRect(zone.adjusted(-1, -1, 1, 1), wash)
        if current:
            painter.setPen(QPen(QColor(theme.GOLD), 2))
            painter.setBrush(Qt.NoBrush)
            painter.drawRect(zone.adjusted(-2, -2, 2, 2))


def paint_frame(painter: QPainter, rect: QRect, handles: bool = False) -> None:
    """Cadre pointillé, avec une poignée à chaque coin."""
    painter.setPen(QPen(QColor(theme.NAVY), 1, Qt.DashLine))
    painter.setBrush(Qt.NoBrush)
    painter.drawRect(rect)
    if handles:
        for corner in (rect.topLeft(), rect.topRight(), rect.bottomLeft(),
                       rect.bottomRight()):
            painter.fillRect(QRect(corner - QPoint(3, 3), corner + QPoint(3, 3)),
                             QColor(theme.NAVY))


def paint_stroke(painter: QPainter, tool: str, points: Sequence[QPoint],
                 pen: tools.Pen, scale: float) -> None:
    """Aperçu du geste, tel qu'il sera écrit dans le PDF. `scale` : pixels par
    point."""
    area = QRect(points[0], points[-1]).normalized()
    width = max(1.0, pen.width * scale)
    stroke = QPen(pen.color, width, Qt.SolidLine, Qt.RoundCap, Qt.RoundJoin)
    painter.setPen(stroke)
    painter.setBrush(Qt.NoBrush)
    if tool == tools.TEXT:
        paint_frame(painter, area)
    elif tool == tools.HIGHLIGHT:
        wash = QColor(pen.color)
        wash.setAlpha(80)
        painter.fillRect(area, wash)
        painter.setPen(QPen(pen.color.darker(140), 1, Qt.DashLine))
        painter.drawRect(area)
    elif tool in tools.FREEHAND:
        if tool == tools.MARKER:
            wash = QColor(pen.color)
            wash.setAlpha(110)
            stroke.setColor(wash)
            painter.setPen(stroke)
        painter.drawPath(_path(points))
    elif tool == tools.CHECK:
        stroke.setWidthF(max(1.5, width))
        painter.setPen(stroke)
        painter.drawPath(_check_mark(area))
    elif tool == tools.LINE:
        painter.drawLine(points[0], points[-1])
    elif tool == tools.ARROW:
        painter.drawLine(points[0], points[-1])
        painter.setBrush(pen.color)
        painter.drawPolygon(_arrow_head(points[0], points[-1], max(8.0, width * 4)))
    else:
        painter.setBrush(pen.fill or Qt.NoBrush)
        draw = painter.drawEllipse if tool == tools.ELLIPSE else painter.drawRect
        draw(area)


def _path(points: Sequence) -> QPainterPath:
    path = QPainterPath(QPointF(points[0]))
    for point in points[1:]:
        path.lineTo(QPointF(point))
    return path


def _check_mark(area: QRect) -> QPainterPath:
    """Coche, aux proportions de `annotations.add_check_mark`."""
    if area.width() < 4 or area.height() < 4:
        area = QRect(area.topLeft(), area.topLeft() + QPoint(17, 17))
    return _path([QPointF(area.left() + area.width() * x, area.top() + area.height() * y)
                  for x, y in ((0.12, 0.55), (0.40, 0.86), (0.90, 0.14))])


def _arrow_head(start: QPoint, end: QPoint, size: float) -> QPolygonF:
    """Pointe de la flèche ; dans le PDF, c'est le lecteur qui la dessine."""
    angle = math.atan2(end.y() - start.y(), end.x() - start.x())
    return QPolygonF([QPointF(end)] + [
        QPointF(end.x() - size * math.cos(angle + side),
                end.y() - size * math.sin(angle + side)) for side in (-0.4, 0.4)])
