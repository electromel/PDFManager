"""
tools.py
========
Outils d'annotation : leur liste, leur mode d'emploi, leurs réglages.
"""

from __future__ import annotations

from typing import NamedTuple, Optional

from PySide6.QtCore import QObject, Qt, Signal
from PySide6.QtGui import QColor

from ...core import annotations

PICK = "pick"                    # reprendre une annotation
TEXT_SELECT = "text_select"      # sélectionner le texte du document
HIGHLIGHT = "highlight"          # surligner des mots, ou une zone
MARKER = "marker"                # surligner à main levée
TEXT = "text"                    # poser, modifier, déplacer un texte
CHECK = "check"                  # cocher une case
# Les formes portent le nom que leur donne `annotations.add_drawing`.
INK, LINE, ARROW, RECT, ELLIPSE = "ink", "line", "arrow", "rect", "ellipse"

HIGHLIGHTERS = (HIGHLIGHT, MARKER)
DRAWINGS = (INK, LINE, ARROW, RECT, ELLIPSE)
FREEHAND = (INK, MARKER)

ICONS = {
    PICK: "pointer", TEXT_SELECT: "cursor-text", HIGHLIGHT: "highlight",
    MARKER: "marker", TEXT: "text", CHECK: "check", INK: "pen", LINE: "line",
    ARROW: "arrow", RECT: "square", ELLIPSE: "circle",
}

#: Formes du menu « Dessiner » : nom, et annonce une fois tracées.
SHAPES = {
    INK: ("Main levée", "Tracé ajouté"),
    LINE: ("Ligne droite", "Ligne ajoutée"),
    ARROW: ("Flèche", "Flèche ajoutée"),
    RECT: ("Rectangle", "Rectangle ajouté"),
    ELLIPSE: ("Ellipse", "Ellipse ajoutée"),
}

#: Mode d'emploi affiché dans la barre d'état quand l'outil est choisi.
HINTS = {
    PICK: "Reprise : cliquez une annotation pour la sélectionner, glissez-la pour "
          "la déplacer, double-cliquez pour changer ses attributs, Suppr pour "
          "l'effacer.",
    TEXT_SELECT: "Sélection de texte : glissez sur le texte du document, puis "
                 "Ctrl+C pour le copier ou clic droit pour le surligner.",
    CHECK: "Cases à cocher : cliquez une case de formulaire pour la (dé)cocher ; "
           "sur une case imprimée (PDF image), le clic ou le glisser pose une "
           "coche.",
    HIGHLIGHT: "Surligneur : glissez sur du texte (chaque mot est surligné) ou sur "
               "une image/zone (aplat teinté).",
    MARKER: "Marqueur : glissez pour passer un trait de surlignage, même sur un "
            "PDF image (page scannée).",
    TEXT: "Texte : cliquez pour en poser un, double-cliquez sur un texte existant "
          "pour le modifier, glissez-le pour le déplacer.",
    INK: "Dessin à main levée : glissez pour tracer.",
    LINE: "Ligne droite : glissez du début à la fin du trait.",
    ARROW: "Flèche : glissez de la base vers la pointe.",
    RECT: "Rectangle : glissez d'un coin à l'autre.",
    ELLIPSE: "Ellipse : glissez d'un coin à l'autre du cadre.",
}

HIGHLIGHT_COLORS = {
    "Jaune": annotations.YELLOW,
    "Vert": (0.35, 0.85, 0.35),
    "Bleu": (0.40, 0.70, 1.0),
    "Rose": (1.0, 0.45, 0.70),
}
DRAW_COLORS = {
    "Rouge": annotations.RED,
    "Noir": annotations.BLACK,
    "Bleu": (0.10, 0.30, 0.75),
    "Vert": (0.10, 0.55, 0.20),
    "Orange": (0.95, 0.55, 0.05),
    "Blanc": (1.0, 1.0, 1.0),
}
# Épaisseurs et corps, en points.
MARKER_WIDTHS = {"Fin": 8.0, "Moyen": 14.0, "Épais": 22.0}
DRAW_WIDTHS = {"Fin": 1.0, "Moyen": 2.0, "Épais": 4.0, "Très épais": 8.0}
TEXT_SIZES = (8, 9, 10, 11, 12, 14, 16, 18, 20, 24, 28, 32, 40, 48, 60, 72)


def cursor(tool: Optional[str]) -> Qt.CursorShape:
    """Curseur de la souris sur une page."""
    if tool is None:
        return Qt.ArrowCursor
    if tool in (TEXT, TEXT_SELECT):
        return Qt.IBeamCursor
    return Qt.PointingHandCursor if tool in (PICK, CHECK) else Qt.CrossCursor


class Pen(NamedTuple):
    """Trait de l'aperçu d'un tracé ; l'épaisseur est en points."""
    color: QColor
    width: float
    fill: Optional[QColor]


class ToolSettings(QObject):
    """Réglages des outils, communs à la barre d'outils et au tracé."""

    changed = Signal()

    def __init__(self, parent: Optional[QObject] = None):
        super().__init__(parent)
        self.highlighter = HIGHLIGHT             # surligneur : mots ou marqueur
        self.highlight_color = HIGHLIGHT_COLORS["Jaune"]
        self.marker_width = MARKER_WIDTHS["Moyen"]
        self.shape = INK                         # forme à dessiner
        self.color = DRAW_COLORS["Rouge"]
        self.width = DRAW_WIDTHS["Moyen"]
        self.fill = None
        self.text_style = dict(annotations.TEXT_STYLE)

    def update(self, **values) -> None:
        for name, value in values.items():
            setattr(self, name, value)
        self.changed.emit()

    def current(self, group: tuple) -> str:
        """Outil choisi dans un groupe, ou le seul qu'il contient."""
        if group is HIGHLIGHTERS:
            return self.highlighter
        return self.shape if group is DRAWINGS else group[0]

    def pen(self, tool: Optional[str]) -> Pen:
        if tool in HIGHLIGHTERS:
            return Pen(QColor.fromRgbF(*self.highlight_color), self.marker_width, None)
        return Pen(QColor.fromRgbF(*self.color), self.width,
                   QColor.fromRgbF(*self.fill) if self.fill else None)
