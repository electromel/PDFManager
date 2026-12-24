"""
dialogs.py
==========
Contenu et mise en forme d'un texte, attributs d'un tracé ou d'un surlignage.
"""

from __future__ import annotations

from typing import Iterable, Optional, Tuple

from PySide6.QtGui import QIcon
from PySide6.QtWidgets import (
    QCheckBox, QComboBox, QDialog, QDialogButtonBox, QFormLayout,
    QPlainTextEdit, QWidget,
)

from ...core import annotations
from .. import rendering
from . import tools


def select_combo(box: QComboBox, value, label: str = "",
                 icon: Optional[QIcon] = None):
    """Choisit l'entrée qui porte cette valeur. Si elle n'est pas proposée
    (annotation venue d'un autre logiciel), elle est ajoutée sous ce libellé :
    ouvrir puis valider ne doit rien changer en silence."""
    for index in range(box.count()):
        if box.itemData(index) == value:
            box.setCurrentIndex(index)
            return
    if label:
        box.insertItem(0, icon or QIcon(), label, value)
    box.setCurrentIndex(0)


class _StyleDialog(QDialog):
    """Formulaire à valider ou annuler, qui propose aussi de supprimer
    l'annotation. `deleted` dit alors que c'est ce qui a été choisi."""

    def __init__(self, parent: Optional[QWidget], title: str, width: int):
        super().__init__(parent)
        self.setWindowTitle(title)
        self.setMinimumWidth(width)
        self.deleted = False
        self._form = QFormLayout(self)

    def _add_choices(self, label: str, choices: Iterable[Tuple[str, object]]
                     ) -> QComboBox:
        box = QComboBox()
        for name, value in choices:
            box.addItem(name, value)
        self._form.addRow(label, box)
        return box

    def _add_colors(self, label: str, colors: dict, current: Optional[tuple],
                    missing: str) -> QComboBox:
        box = self._add_choices(label, colors.items())
        for index, color in enumerate(colors.values()):
            box.setItemIcon(index, rendering.color_swatch(color))
        select_combo(box, current, missing, rendering.color_swatch(current))
        return box

    def _add_buttons(self, removable: bool):
        buttons = QDialogButtonBox(QDialogButtonBox.Ok | QDialogButtonBox.Cancel)
        buttons.button(QDialogButtonBox.Ok).setText("Valider")
        buttons.button(QDialogButtonBox.Cancel).setText("Annuler")
        if removable:
            buttons.addButton("Supprimer", QDialogButtonBox.DestructiveRole
                              ).clicked.connect(self._delete)
        buttons.accepted.connect(self.accept)
        buttons.rejected.connect(self.reject)
        self._form.addRow(buttons)

    def _delete(self):
        self.deleted = True
        self.accept()


class TextDialog(_StyleDialog):
    """Texte à poser, ou à modifier : contenu, police, corps, couleur et fond."""

    def __init__(self, parent: Optional[QWidget], style: dict, text: str = "",
                 editing: bool = False):
        super().__init__(parent, "Modifier le texte" if editing else
                         "Ajouter un texte", 430)
        self.edit = QPlainTextEdit(text)
        self.edit.setPlaceholderText("Texte à afficher sur la page…")
        self.edit.setMinimumHeight(90)
        self._form.addRow("Texte", self.edit)
        self.font_box = self._add_choices("Police", annotations.TEXT_FONTS.items())
        select_combo(self.font_box, style["font"])
        self.size_box = self._add_choices(
            "Corps", [(f"{size} pt", float(size)) for size in tools.TEXT_SIZES])
        select_combo(self.size_box, style["size"], f"{style['size']:g} pt")
        self.color_box = self._add_colors("Couleur", tools.DRAW_COLORS,
                                          style["color"], "Couleur actuelle")
        self.fill_box = QCheckBox("Fond blanc opaque (masque ce qu'il y a dessous)")
        self.fill_box.setChecked(bool(style["fill"]))
        self._form.addRow("", self.fill_box)
        self._add_buttons(removable=editing)
        self.edit.setFocus()

    def text(self) -> str:
        return self.edit.toPlainText()

    def style_values(self) -> dict:
        return {"font": self.font_box.currentData(),
                "size": self.size_box.currentData(),
                "color": tuple(self.color_box.currentData()),
                "fill": (1.0, 1.0, 1.0) if self.fill_box.isChecked() else None}


class ShapeDialog(_StyleDialog):
    """Attributs d'un tracé ou d'un surlignage déjà posé."""

    def __init__(self, parent: Optional[QWidget], style: dict, family: str):
        drawing = family == "draw"
        super().__init__(parent, "Modifier le tracé" if drawing else
                         "Modifier le surlignage", 380)
        colors = tools.DRAW_COLORS if drawing else tools.HIGHLIGHT_COLORS
        widths = tools.DRAW_WIDTHS if drawing else tools.MARKER_WIDTHS
        self.color_box = self._add_colors(
            "Couleur", colors, style["color"] or annotations.BLACK, "Couleur actuelle")
        self.width_box = self._add_choices(
            "Épaisseur", [(f"{name} ({value:g} pt)", value)
                          for name, value in widths.items()])
        select_combo(self.width_box, style["width"], f"Actuelle ({style['width']:g} pt)")
        self.fill_box = self._add_colors(
            "Remplissage", {"Aucun": None, **colors}, style["fill"],
            "Remplissage actuel") if drawing else None
        self._add_buttons(removable=True)

    def style_values(self) -> dict:
        """`fill` vaut False pour un surlignage, qui n'en a pas."""
        return {"color": tuple(self.color_box.currentData()),
                "width": self.width_box.currentData(),
                "fill": self.fill_box.currentData() if self.fill_box else False}
