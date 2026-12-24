"""
toolbar.py
==========
Barre d'outils de la visionneuse.
"""

from __future__ import annotations

from typing import Callable, Iterable, Optional, Tuple

from PySide6.QtCore import QSize, Qt
from PySide6.QtGui import QAction, QKeySequence
from PySide6.QtWidgets import (
    QButtonGroup, QFrame, QHBoxLayout, QMenu, QToolBar, QToolButton,
)

from .. import icons, theme
from ..rendering import color_swatch
from . import tools


class ViewerToolBar(QToolBar):
    def __init__(self, viewer):
        super().__init__()
        self._viewer = viewer
        self._annotator, self._settings = viewer.annotator, viewer.settings
        self._tool_buttons: list = []        # (bouton, outils qu'il regroupe)
        self._choices: list = []             # (entrée de menu, réglage, valeur)
        self.setMovable(False)
        self.setIconSize(QSize(icons.SIZE, icons.SIZE))
        self.setToolButtonStyle(Qt.ToolButtonTextBesideIcon)
        self._add_save()
        self._undo = self._add_action("undo", "Annuler", "la dernière modification  "
                                      "(Ctrl+Z)", viewer.undo, QKeySequence.Undo)
        self._redo = self._add_action(
            "redo", "Rétablir", "ce qui vient d'être annulé  (Ctrl+Y)", viewer.redo,
            QKeySequence.Redo, "Ctrl+Shift+Z")
        self.addSeparator()
        self._add_modes()
        self.addSeparator()
        self._add_action("minus", "Zoom arrière", "Ctrl+molette, ou Ctrl et -",
                         viewer.zoom_out, QKeySequence.ZoomOut)
        self._add_action("plus", "Zoom avant", "Ctrl+molette, ou Ctrl et +",
                         viewer.zoom_in, QKeySequence.ZoomIn, "Ctrl+=")
        self._add_action("fit", "Ajuster", "à la largeur de la fenêtre  (Ctrl+0)",
                         viewer.zoom_fit, "Ctrl+0", shown=True)
        self.addSeparator()
        self._add_rotation()
        self._add_action(
            "trash", "Supprimer", "l'annotation reprise si elle existe, sinon la/les "
            "page(s) sélectionnée(s)  (Suppr)", viewer.delete, QKeySequence.Delete)
        self.addSeparator()
        self._add_tools()
        self.addSeparator()
        actions = viewer.page_actions
        self._add_action("copy", "Copier", "la/les page(s) sélectionnée(s)  (Ctrl+C)",
                         viewer.copy, QKeySequence.Copy)
        self._add_action("scissors", "Couper", "la/les page(s) sélectionnée(s)  (Ctrl+X)",
                         actions.cut, QKeySequence.Cut)
        self._add_action(
            "clipboard", "Coller", "les pages copiées au point d'insertion (clic entre "
            "deux pages), sinon après la sélection ou à la fin  (Ctrl+V)",
            actions.paste, QKeySequence.Paste)
        self.addSeparator()
        self._add_action("ocr", "OCR", "reconnaître le texte du document",
                         viewer.run_ocr, shown=True)
        self.addSeparator()
        self._add_print()
        self._annotator.toolChanged.connect(self._refresh)
        self._settings.changed.connect(self._refresh)
        viewer.session.stateChanged.connect(self._refresh_history)
        self._refresh()
        self._refresh_history()

    # ---------------------------------------------------------- éléments --
    def _add_action(self, icon: str, name: str, tip: str, slot: Callable, *keys,
                    shown: bool = False) -> QAction:
        """Bouton simple. Son nom n'est écrit que si `shown` ; les lecteurs d'écran
        l'annoncent toujours. Les raccourcis valent dès que le focus est quelque
        part dans la visionneuse."""
        action = QAction(icons.icon(icon), name, self._viewer)
        action.setToolTip(f"{name} : {tip}")
        action.triggered.connect(lambda: slot())     # sans l'état « coché »
        action.setShortcuts([QKeySequence(key) for key in keys])
        action.setShortcutContext(Qt.WidgetWithChildrenShortcut)
        self._viewer.addAction(action)
        self.addAction(action)
        self.widgetForAction(action).setToolButtonStyle(
            Qt.ToolButtonTextBesideIcon if shown else Qt.ToolButtonIconOnly)
        return action

    def _add_menu(self, button: QToolButton, entries: Iterable[Tuple]) -> QMenu:
        """Menu d'un bouton, à ouvrir par sa flèche. Chaque entrée : icône,
        libellé, action."""
        button.setPopupMode(QToolButton.MenuButtonPopup)
        menu = QMenu(button)
        for icon, label, slot in entries:
            menu.addAction(icons.icon(icon), label, slot)
        button.setMenu(menu)
        return menu

    def _add_menu_button(self, icon: str, name: str, tip: str, entries: Iterable[Tuple]):
        """Bouton sans action propre : un clic ouvre son menu."""
        button = QToolButton()
        button.setText(name)
        button.setToolTip(tip)
        button.setIcon(icons.icon(icon))
        button.setToolButtonStyle(Qt.ToolButtonIconOnly)
        self._add_menu(button, entries)
        button.setPopupMode(QToolButton.InstantPopup)
        self.addWidget(button)

    def _add_frame(self, name: str) -> QHBoxLayout:
        """Cadre commun à des boutons dont un seul est enfoncé."""
        frame = QFrame()
        frame.setObjectName(name)
        row = QHBoxLayout(frame)
        row.setContentsMargins(3, 3, 3, 3)
        row.setSpacing(2)
        self.addWidget(frame)
        return row

    @staticmethod
    def _add_toggle(row: QHBoxLayout, name: str, tip: str = "") -> QToolButton:
        button = QToolButton()
        button.setText(name)                 # non affiché : pour les lecteurs d'écran
        button.setCheckable(True)
        button.setIconSize(QSize(icons.SIZE, icons.SIZE))
        button.setToolTip(f"{name} : {tip}" if tip else name)
        row.addWidget(button)
        return button

    @staticmethod
    def _show_active(button: QToolButton, icon: str, active: bool):
        """L'icône s'éclaircit sur le fond marine du bouton enfoncé."""
        button.setChecked(active)
        button.setIcon(icons.icon(icon, theme.SURFACE if active else theme.NAVY))

    # ------------------------------------- enregistrer, affichage, pages --
    def _add_save(self):
        # En tête de barre : reste visible quelle que soit la largeur.
        self.save_button = QToolButton()
        self.save_button.setText("Enregistrer")
        self.save_button.setIcon(icons.icon("save"))
        self.save_button.setToolTip("Enregistrer le document  (Ctrl+S)")
        self.save_button.setToolButtonStyle(Qt.ToolButtonTextBesideIcon)
        self.save_button.clicked.connect(lambda: self._viewer.save())
        self._add_menu(self.save_button, [
            ("", "Enregistrer sous…\tCtrl+Maj+S", lambda: self._viewer.save_as())])
        self.addWidget(self.save_button)

    def _add_modes(self):
        row = self._add_frame("ModeSwitch")
        self._modes = [(self._add_toggle(row, "Pages en continu"), "rows"),
                       (self._add_toggle(row, "Vignettes"), "grid")]
        group = QButtonGroup(self)
        for index, (button, _icon) in enumerate(self._modes):
            group.addButton(button, index)
        group.idClicked.connect(self._viewer.show_mode)

    def show_mode(self, mode: int):
        for index, (button, icon) in enumerate(self._modes):
            self._show_active(button, icon, index == mode)

    def _add_rotation(self):
        rotate = self._viewer.page_actions.rotate
        self._add_menu_button("rotate-cw", "Pivoter", "Pivoter les pages", [
            ("rotate-cw", "90° horaire (sélection/tout)", lambda: rotate(90)),
            ("rotate-ccw", "90° anti-horaire (sélection/tout)", lambda: rotate(270)),
            ("rotate-cw", "180° (sélection/tout)", lambda: rotate(180))])

    def _add_print(self):
        actions = self._viewer.page_actions
        self._add_menu_button("printer", "Imprimer", "Imprimer  (Ctrl+P)", [
            ("printer", "Imprimer… (sélection/tout)", actions.print_document),
            ("eye", "Aperçu avant impression…", actions.preview)])

    # ------------------------------------------------ outils d'annotation --
    def _add_tools(self):
        row = self._add_frame("ToolSwitch")
        self.pick_button = self._add_tool(
            row, (tools.PICK,), "Reprendre une annotation", "cliquez-la pour la "
            "sélectionner, glissez-la pour la déplacer, double-cliquez pour changer "
            "ses attributs, Suppr pour l'effacer.")
        select = self._add_tool(
            row, (tools.TEXT_SELECT,), "Sélectionner du texte", "glissez sur le texte "
            "du document, puis Ctrl+C pour le copier ou clic droit pour le surligner "
            "(PDF texte ; un PDF image doit d'abord passer par l'OCR).")
        self._add_menu(select, [
            ("copy", "Copier le texte sélectionné", lambda: self._annotator.copy_text()),
            ("highlight", "Surligner le texte sélectionné",
             lambda: self._annotator.highlight_text())])
        self._add_highlighter(row)
        self.text_button = self._add_tool(
            row, (tools.TEXT,), "Texte", "cliquez sur la page pour ajouter un texte, "
            "double-cliquez sur un texte existant pour le modifier (police, corps, "
            "couleur, fond), glissez-le pour le déplacer.")
        self._add_menu(self.text_button, [self._eraser("les textes ajoutés", "text")])
        self._add_pencil(row)
        self._add_tool(
            row, (tools.CHECK,), "Cocher", "cliquez une case de formulaire pour la "
            "(dé)cocher. Sur une case imprimée (PDF image), le clic pose une coche ; "
            "glissez pour l'ajuster à la taille de la case.")

    def _add_highlighter(self, row: QHBoxLayout):
        group = tools.HIGHLIGHTERS
        button = self._add_tool(
            row, group, "Surligner", "glissez sur du texte (surlignage mot à mot) ou sur "
            "une image/zone (aplat de couleur). Flèche : mode marqueur, couleur, "
            "épaisseur.")
        menu = self._add_menu(button, [])
        self._add_choices(menu, group, "highlighter", [
            ("Sélection (texte ou zone)", tools.HIGHLIGHT, icons.icon("highlight")),
            ("Marqueur (trait libre)", tools.MARKER, icons.icon("marker"))])
        menu.addSeparator()
        self._add_choices(menu, group, "highlight_color",
                          self._swatches(tools.HIGHLIGHT_COLORS))
        menu.addSeparator()
        self._add_choices(menu.addMenu("Épaisseur du marqueur"), group, "marker_width",
                          self._named(tools.MARKER_WIDTHS))
        menu.addSeparator()
        menu.addAction(icons.icon("highlight"), "Surligner le texte sélectionné",
                       lambda: self._annotator.highlight_text())
        icon, label, slot = self._eraser("les surlignages", "highlight")
        menu.addAction(icons.icon(icon), label, slot)

    def _add_pencil(self, row: QHBoxLayout):
        group = tools.DRAWINGS
        self._draw_button = self._add_tool(row, group, "Dessiner", "")
        menu = self._add_menu(self._draw_button, [])
        self._add_choices(menu, group, "shape", [
            (label, shape, icons.icon(tools.ICONS[shape]))
            for shape, (label, _done) in tools.SHAPES.items()])
        menu.addSeparator()
        self._add_choices(menu.addMenu("Couleur du trait"), group, "color",
                          self._swatches(tools.DRAW_COLORS))
        self._add_choices(menu.addMenu("Remplissage des formes"), group, "fill",
                          self._swatches({"Aucun": None, **tools.DRAW_COLORS}))
        self._add_choices(menu.addMenu("Épaisseur du trait"), group, "width",
                          self._named(tools.DRAW_WIDTHS))
        menu.addSeparator()
        icon, label, slot = self._eraser("les dessins", "draw")
        menu.addAction(icons.icon(icon), label, slot)

    def _add_tool(self, row: QHBoxLayout, group: tuple, name: str, tip: str
                  ) -> QToolButton:
        """Bouton d'un outil, ou d'un groupe dont le menu choisit le courant."""
        button = self._add_toggle(row, name, tip)
        button.clicked.connect(lambda on: self._annotator.set_tool(
            self._settings.current(group) if on else None))
        self._tool_buttons.append((button, group))
        return button

    def _eraser(self, what: str, family: str) -> Tuple[str, str, Callable]:
        return ("trash", f"Effacer {what} (sélection/tout)",
                lambda: self._viewer.clear_annotations(family))

    @staticmethod
    def _swatches(colors: dict) -> list:
        return [(name, color, color_swatch(color)) for name, color in colors.items()]

    @staticmethod
    def _named(values: dict) -> list:
        return [(name, value, icons.icon("")) for name, value in values.items()]

    def _add_choices(self, menu: QMenu, group: tuple, setting: str, choices: list):
        """Valeurs possibles d'un réglage ; l'actuelle est cochée. En choisir une
        active l'outil qu'elle concerne."""
        def choose(value):
            self._settings.update(**{setting: value})
            self._annotator.set_tool(self._settings.current(group))
        for label, value, icon in choices:
            action = menu.addAction(icon, label)
            action.setCheckable(True)
            action.triggered.connect(lambda _on, value=value: choose(value))
            self._choices.append((action, setting, value))

    def _refresh(self, _tool: Optional[str] = None):
        """Accorde boutons et menus à l'outil actif et aux réglages."""
        for button, group in self._tool_buttons:
            self._show_active(button, tools.ICONS[self._settings.current(group)],
                              self._annotator.tool in group)
        self._draw_button.setToolTip(
            f"Dessiner : {tools.SHAPES[self._settings.shape][0].lower()}. Flèche : "
            "forme, couleur, épaisseur et remplissage.")
        for action, setting, value in self._choices:
            action.setChecked(getattr(self._settings, setting) == value)

    def _refresh_history(self):
        history = self._viewer.session.history
        self._undo.setEnabled(history.can_undo)
        self._redo.setEnabled(history.can_redo)
