"""
theme.py
========
Couleurs et feuille de style de l'application.

Le thème est clair, quel que soit le mode de Windows. Les couleurs sont donc
toutes fixées ici : celles laissées au système viendraient de sa palette sombre
(infobulles, listes déroulantes, cases à cocher) et seraient illisibles.
"""

from __future__ import annotations

import os
from string import Template

from PySide6.QtCore import QDir
from PySide6.QtGui import QColor, QPalette

from ..core import files

BASE = "#ECEEF2"          # fond des fenêtres
SURFACE = "#FFFFFF"       # cartes, dialogues, champs
THUMB = "#F4F5F8"         # fond d'une vignette
ROW = "#F7F8FA"           # une ligne sur deux dans les tableaux
INK = "#0D1526"           # texte
INK_SOFT = "#4B5675"      # texte secondaire
INK_FAINT = "#5C677F"     # indications, lisibles sur tous les fonds clairs
STEEL = "#8F99AD"         # éléments inactifs ; texte sur le fond de la barre d'état
NAVY = "#1B3461"          # action, élément actif
NAVY_LIGHT = "#243E76"    # le même, survolé
GOLD = "#B8892C"          # sélection
GOLD_WASH = "#FEF8EE"     # fond d'un élément sélectionné
GOLD_PALE = "#F5F2E8"     # fond du document affiché
BORDER = "#D5D9E2"        # traits
BORDER_STRONG = "#C8D0DB" # traits d'un élément survolé
HOVER = "#EEF0F5"         # bouton survolé
PRESSED = "#DDE1EB"       # bouton enfoncé
HANDLE = "#C0C8D5"        # barres de défilement
TAB = "#E0E3EA"           # onglet inactif
MARK = "#AEB6C6"          # repères pendant un glisser
RED = "#C0392B"           # « aucune couleur »
ICON = "#243044"          # icônes


def apply(app) -> None:
    """Style neutre, palette claire et feuille de style."""
    QDir.setSearchPaths("assets", [os.path.join(files.app_folder(), "assets")])
    app.setStyle("Fusion")
    app.setPalette(_palette())
    app.setStyleSheet(Template(_QSS).substitute(
        {name: value for name, value in globals().items() if name.isupper()}))


def spine(color: str, background: str, border: str = BORDER) -> str:
    """Contour d'une vignette : trait fin, tranche épaisse à gauche."""
    return (f"background:{background};border:1px solid {border};"
            f"border-left:4px solid {color};")


def _palette() -> QPalette:
    palette = QPalette()
    for role, color in (
            (QPalette.Window, BASE), (QPalette.WindowText, INK),
            (QPalette.Base, SURFACE), (QPalette.AlternateBase, THUMB),
            (QPalette.Text, INK), (QPalette.PlaceholderText, INK_FAINT),
            (QPalette.Button, SURFACE), (QPalette.ButtonText, INK),
            (QPalette.ToolTipBase, SURFACE), (QPalette.ToolTipText, INK),
            (QPalette.Highlight, NAVY), (QPalette.HighlightedText, SURFACE),
            (QPalette.Link, NAVY)):
        palette.setColor(role, QColor(color))
    for role in (QPalette.Text, QPalette.WindowText, QPalette.ButtonText):
        palette.setColor(QPalette.Disabled, role, QColor(STEEL))
    return palette


_QSS = """

* {
    font-family: "Segoe UI Variable", "Segoe UI", system-ui, sans-serif;
    font-size: 13px;
    color: $INK;
}

QMainWindow, QWidget {
    background: $BASE;
    color: $INK;
}

/* Un texte repose sur le fond de son cadre, pas sur celui des fenêtres. */
QLabel, QDialogButtonBox, QSizeGrip { background: transparent; }

/* ═══ TOOLTIPS ═════════════════════════════════════════════════════
   Style explicite : sans lui, Windows en mode sombre fournit un fond
   d'infobulle sombre alors que la règle « * » force un texte sombre,
   rendant les infobulles illisibles. */

QToolTip {
    background: $SURFACE;
    color: $INK;
    border: 1px solid $BORDER;
    padding: 5px 8px;
    font-size: 12px;
}

/* ═══ TOOLBAR ════════════════════════════════════════════════════ */

QToolBar {
    background: $SURFACE;
    border: none;
    border-bottom: 1px solid $BORDER;
    padding: 5px 12px;
    spacing: 2px;
}

#FindBar {
    border-top: 1px solid $BORDER;
    border-bottom: none;
}

QToolBar QToolButton {
    background: transparent;
    border: none;
    border-radius: 2px;
    padding: 8px 7px;
    margin: 0 1px;
    font-size: 12px;
    font-weight: 600;
    color: $NAVY;
}

QToolBar QToolButton:hover {
    background: $HOVER;
    color: $INK;
}

QToolBar QToolButton:pressed {
    background: $PRESSED;
}

/* Bouton qui n'ouvre qu'un menu : place pour la flèche, à droite de l'icône. */
QToolBar QToolButton[popupMode="2"] {
    padding-right: 16px;
}

/* Flèche qui donne accès aux boutons repliés : la marge ci-dessus est plus
   large que ce bouton et la rendait invisible. */
QToolBar QToolButton#qt_toolbar_ext_button {
    padding: 0;
}

/* Outil actif (surligneur, texte, dessin) : l'état enfoncé doit se voir. */
QToolBar QToolButton:checked {
    background: $NAVY;
    color: $SURFACE;
}

QToolBar QToolButton:checked:hover {
    background: $NAVY_LIGHT;
    color: $SURFACE;
}

QToolBar QToolButton::menu-indicator {
    subcontrol-position: right center;
    right: 4px;
}

#ModeSwitch, #ToolSwitch {
    background: $HOVER;
    border: 1px solid $BORDER;
    border-radius: 2px;
}

#ModeSwitch QToolButton, #ToolSwitch QToolButton {
    background: transparent;
    border: none;
    border-radius: 1px;
    padding: 5px 6px;
    margin: 0;
}

#ModeSwitch QToolButton:hover, #ToolSwitch QToolButton:hover {
    background: $PRESSED;
}

#ModeSwitch QToolButton:checked, #ToolSwitch QToolButton:checked {
    background: $NAVY;
    color: $SURFACE;
}

/* Bloc des outils d'annotation : la flèche du menu reste discrète. */
#ToolSwitch QToolButton::menu-indicator {
    subcontrol-position: right bottom;
    right: 2px;
    bottom: 1px;
}

QToolBar QLabel {
    color: $INK_SOFT;
    font-weight: 600;
    font-size: 11px;
    padding: 0 4px;
}

QToolBar::separator {
    background: $BORDER;
    width: 1px;
    margin: 5px 6px;
}

/* ═══ INPUTS ══════════════════════════════════════════════════════ */

QComboBox {
    background: $SURFACE;
    border: 1px solid $BORDER;
    border-radius: 2px;
    padding: 6px 10px;
    min-height: 20px;
    color: $INK;
}

QComboBox:hover { border-color: $NAVY; }
QComboBox::drop-down { border: none; width: 24px; }
QComboBox::down-arrow { image: url(assets:chevron.svg); width: 14px; height: 14px; }

/* Liste déroulante : couleurs explicites (sinon palette système sombre). */
QComboBox QAbstractItemView {
    background: $SURFACE;
    color: $INK;
    border: 1px solid $BORDER;
    selection-background-color: $HOVER;
    selection-color: $INK;
}

QLineEdit, QPlainTextEdit {
    background: $SURFACE;
    border: 1px solid $BORDER;
    border-radius: 2px;
    padding: 6px 10px;
    color: $INK;
    selection-background-color: $NAVY;
}

QLineEdit:focus, QPlainTextEdit:focus {
    border-color: $NAVY;
}

/* ═══ BUTTONS ══════════════════════════════════════════════════════ */

QPushButton {
    background: $NAVY;
    color: $SURFACE;
    border: none;
    border-radius: 2px;
    padding: 8px 16px;
    font-weight: 600;
    font-size: 12px;
}

QPushButton:hover { background: $NAVY_LIGHT; }
QPushButton:pressed { background: $INK; }

/* ═══ SCROLL BARS ══════════════════════════════════════════════════ */

QScrollArea { border: none; background: transparent; }

QScrollBar:vertical {
    background: transparent;
    width: 7px;
    margin: 0;
}

QScrollBar::handle:vertical {
    background: $HANDLE;
    border-radius: 3px;
    min-height: 28px;
}

QScrollBar::handle:vertical:hover { background: $STEEL; }
QScrollBar::add-line:vertical, QScrollBar::sub-line:vertical { height: 0; }

QScrollBar:horizontal {
    background: transparent;
    height: 7px;
    margin: 0;
}

QScrollBar::handle:horizontal {
    background: $HANDLE;
    border-radius: 3px;
    min-width: 28px;
}

QScrollBar::handle:horizontal:hover { background: $STEEL; }
QScrollBar::add-line:horizontal, QScrollBar::sub-line:horizontal { width: 0; }

/* ═══ LIST (vignettes viewer) ══════════════════════════════════════ */

QListWidget {
    background: $BASE;
    border: none;
    outline: 0;
}

QListWidget::item {
    color: $INK;
    border: 1px solid transparent;
    border-radius: 1px;
    padding: 6px;
    margin: 4px;
}

QListWidget::item:selected {
    background: $GOLD_WASH;
    border: 1px solid $GOLD;
    color: $INK;
}

/* ═══ STATUS BAR (inversé) ═════════════════════════════════════════ */

QStatusBar {
    background: $INK;
    border-top: none;
    color: $STEEL;
    font-size: 11px;
    padding: 2px 8px;
}

QStatusBar QSpinBox {
    background: $INK;
    color: $SURFACE;
    border: 1px solid $INK_SOFT;
    border-radius: 2px;
    padding: 1px 6px;
    font-size: 11px;
    selection-background-color: $STEEL;
}

QStatusBar QSpinBox:focus { border-color: $SURFACE; }

/* Sans position, ses flèches masquées prendraient toute la place du texte. */
QStatusBar QSpinBox::up-button, QStatusBar QSpinBox::down-button {
    subcontrol-origin: margin;
    width: 0;
    border: none;
}

/* Son champ intérieur prendrait sinon les marges des champs de saisie. */
QStatusBar QSpinBox QLineEdit {
    background: transparent;
    border: none;
    padding: 0;
    color: $SURFACE;
    font-size: 11px;
}

/* ═══ TABS ═════════════════════════════════════════════════════════ */

QTabWidget::pane {
    border: none;
    background: $SURFACE;
}

QTabBar {
    background: $BASE;
}

QTabBar::tab {
    background: $TAB;
    color: $INK_SOFT;
    border: none;
    border-top: 2px solid transparent;
    border-radius: 0;
    padding: 7px 16px;
    margin-right: 1px;
    font-size: 12px;
    font-weight: 500;
    min-width: 80px;
}

QTabBar::tab:selected {
    background: $SURFACE;
    color: $INK;
    border-top: 2px solid $NAVY;
    font-weight: 600;
}

QTabBar::tab:hover:!selected {
    background: $BORDER;
    color: $INK;
}

/* ═══ CASES À COCHER / BOUTONS RADIO ═══════════════════════════════
   Indicateurs dessinés explicitement : sans cela, le mode sombre de
   Windows fournit une coche claire sur fond clair, invisible. */

QCheckBox, QRadioButton {
    background: transparent;
    color: $INK;
    spacing: 8px;
    padding: 2px 0;
}

QCheckBox::indicator, QRadioButton::indicator {
    width: 15px;
    height: 15px;
    background: $SURFACE;
    border: 1px solid $INK_FAINT;
}

QCheckBox::indicator { border-radius: 2px; }
QRadioButton::indicator { border-radius: 8px; }
QCheckBox::indicator:checked { image: url(assets:check.svg); }
QRadioButton::indicator:checked { image: url(assets:dot.svg); }

QCheckBox::indicator:hover, QRadioButton::indicator:hover {
    border-color: $NAVY;
}

QCheckBox::indicator:checked, QRadioButton::indicator:checked {
    background: $NAVY;
    border-color: $NAVY;
}

QCheckBox::indicator:disabled, QRadioButton::indicator:disabled {
    background: $BASE;
    border-color: $BORDER;
}

QCheckBox:disabled, QRadioButton:disabled { color: $STEEL; }

/* ═══ GROUPES ══════════════════════════════════════════════════════ */

QGroupBox {
    background: $SURFACE;
    border: 1px solid $BORDER;
    border-radius: 2px;
    margin-top: 14px;
    padding: 12px 14px 12px 14px;
    font-weight: 600;
}

QGroupBox::title {
    subcontrol-origin: margin;
    subcontrol-position: top left;
    left: 10px;
    padding: 0 6px;
    color: $INK_SOFT;
    font-size: 11px;
    text-transform: uppercase;
}

/* ═══ ARBRE (rapport d'optimisation) ═══════════════════════════════ */

QTreeWidget {
    background: $SURFACE;
    border: 1px solid $BORDER;
    border-radius: 2px;
    outline: 0;
    alternate-background-color: $ROW;
}

QTreeWidget::item {
    color: $INK;
    padding: 4px 2px;
    border: none;
}

QTreeWidget::item:selected {
    background: $HOVER;
    color: $INK;
}

QHeaderView::section {
    background: $THUMB;
    color: $INK_SOFT;
    border: none;
    border-bottom: 1px solid $BORDER;
    padding: 6px 8px;
    font-size: 11px;
    font-weight: 600;
}

/* ═══ DIALOGS ══════════════════════════════════════════════════════ */

QMessageBox, QProgressDialog, QDialog { background: $SURFACE; }

/* Barre de progression (OCR) : couleurs explicites, indépendantes du
   mode sombre de Windows. */
QProgressBar {
    background: $HOVER;
    border: 1px solid $BORDER;
    border-radius: 2px;
    text-align: center;
    color: $INK;
    min-height: 16px;
}

QProgressBar::chunk { background: $NAVY; }

/* ═══ MENUS ════════════════════════════════════════════════════════ */

QMenu {
    background: $SURFACE;
    border: 1px solid $BORDER;
    border-radius: 0;
    padding: 4px 0;
}

QMenu::item { padding: 7px 20px; border-radius: 0; }
QMenu::item:selected { background: $HOVER; color: $INK; }

QMenu::separator {
    height: 1px;
    background: $TAB;
    margin: 3px 8px;
}

/* ═══ SPLITTER ══════════════════════════════════════════════════════ */

QSplitter::handle {
    background: $BORDER;
    width: 1px;
}
"""
