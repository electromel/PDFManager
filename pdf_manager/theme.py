"""
theme.py
========
Feuille de style (QSS) globale — Precision Tools design system.

Palette :
  surface-base    #ECEEF2  fond principal (gris bleuté froid)
  surface-card    #FFFFFF  cartes / surfaces élevées
  surface-thumb   #F4F5F8  fond des vignettes PDF
  ink-100         #0D1526  texte principal
  ink-60          #4B5675  texte secondaire
  ink-30          #8F99AD  métadonnées / inactif
  accent-navy     #1B3461  action primaire / survol spine
  accent-gold     #B8892C  sélection / badges
  accent-gold-bg  #FEF8EE  fond état sélectionné
  border          #D5D9E2  trait neutre
  status-bg       #0D1526  fond barre de statut (inversé)
"""

APP_QSS = """

* {
    font-family: "Segoe UI Variable", "Segoe UI", system-ui, sans-serif;
    font-size: 13px;
    color: #0D1526;
}

QMainWindow, QWidget {
    background: #ECEEF2;
    color: #0D1526;
}

/* ═══ TOOLTIPS ═════════════════════════════════════════════════════
   Style explicite : sans lui, Windows en mode sombre fournit un fond
   d'infobulle sombre alors que la règle « * » force un texte sombre,
   rendant les infobulles illisibles. */

QToolTip {
    background: #FFFFFF;
    color: #0D1526;
    border: 1px solid #D5D9E2;
    padding: 5px 8px;
    font-size: 12px;
}

/* ═══ TOOLBAR ════════════════════════════════════════════════════ */

QToolBar {
    background: #FFFFFF;
    border: none;
    border-bottom: 1px solid #D5D9E2;
    padding: 5px 12px;
    spacing: 2px;
}

QToolBar QToolButton {
    background: transparent;
    border: none;
    border-radius: 2px;
    padding: 7px 11px;
    margin: 0 1px;
    font-size: 12px;
    font-weight: 600;
    color: #1B3461;
}

QToolBar QToolButton:hover {
    background: #EEF0F5;
    color: #0D1526;
}

QToolBar QToolButton:pressed {
    background: #DDE1EB;
}

/* Flèche qui donne accès aux boutons repliés : la marge ci-dessus est plus
   large que ce bouton et la rendait invisible. */
QToolBar QToolButton#qt_toolbar_ext_button {
    padding: 0;
}

/* Outil actif (surligneur, texte, dessin) : l'état enfoncé doit se voir. */
QToolBar QToolButton:checked {
    background: #1B3461;
    color: #FFFFFF;
}

QToolBar QToolButton:checked:hover {
    background: #243E76;
    color: #FFFFFF;
}

QToolBar QToolButton::menu-indicator {
    subcontrol-position: right center;
    right: 4px;
}

#ModeSwitch, #ToolSwitch {
    background: #EEF0F5;
    border: 1px solid #D5D9E2;
    border-radius: 2px;
}

#ModeSwitch QToolButton, #ToolSwitch QToolButton {
    background: transparent;
    border: none;
    border-radius: 1px;
    padding: 5px 9px;
    margin: 0;
}

#ModeSwitch QToolButton:hover, #ToolSwitch QToolButton:hover {
    background: #DDE1EB;
}

#ModeSwitch QToolButton:checked, #ToolSwitch QToolButton:checked {
    background: #1B3461;
    color: #FFFFFF;
}

/* Bloc des outils d'annotation : la flèche du menu reste discrète. */
#ToolSwitch QToolButton::menu-indicator {
    subcontrol-position: right bottom;
    right: 2px;
    bottom: 1px;
}

QToolBar QLabel {
    color: #4B5675;
    font-weight: 600;
    font-size: 11px;
    padding: 0 4px;
}

QToolBar::separator {
    background: #D5D9E2;
    width: 1px;
    margin: 5px 6px;
}

/* ═══ INPUTS ══════════════════════════════════════════════════════ */

QComboBox {
    background: #FFFFFF;
    border: 1px solid #D5D9E2;
    border-radius: 2px;
    padding: 6px 10px;
    min-height: 20px;
    color: #0D1526;
}

QComboBox:hover { border-color: #1B3461; }
QComboBox::drop-down { border: none; width: 20px; }

/* Liste déroulante : couleurs explicites (sinon palette système sombre). */
QComboBox QAbstractItemView {
    background: #FFFFFF;
    color: #0D1526;
    border: 1px solid #D5D9E2;
    selection-background-color: #EEF0F5;
    selection-color: #0D1526;
}

QLineEdit {
    background: #FFFFFF;
    border: 1px solid #D5D9E2;
    border-radius: 2px;
    padding: 6px 10px;
    color: #0D1526;
    selection-background-color: #1B3461;
}

QLineEdit:focus {
    border-color: #1B3461;
}

/* ═══ BUTTONS ══════════════════════════════════════════════════════ */

QPushButton {
    background: #1B3461;
    color: #FFFFFF;
    border: none;
    border-radius: 2px;
    padding: 8px 16px;
    font-weight: 600;
    font-size: 12px;
}

QPushButton:hover { background: #243E76; }
QPushButton:pressed { background: #0D1526; }

/* ═══ SCROLL BARS ══════════════════════════════════════════════════ */

QScrollArea { border: none; background: transparent; }

QScrollBar:vertical {
    background: transparent;
    width: 7px;
    margin: 0;
}

QScrollBar::handle:vertical {
    background: #C0C8D5;
    border-radius: 3px;
    min-height: 28px;
}

QScrollBar::handle:vertical:hover { background: #8F99AD; }
QScrollBar::add-line:vertical, QScrollBar::sub-line:vertical { height: 0; }

QScrollBar:horizontal {
    background: transparent;
    height: 7px;
    margin: 0;
}

QScrollBar::handle:horizontal {
    background: #C0C8D5;
    border-radius: 3px;
    min-width: 28px;
}

QScrollBar::handle:horizontal:hover { background: #8F99AD; }
QScrollBar::add-line:horizontal, QScrollBar::sub-line:horizontal { width: 0; }

/* ═══ LIST (vignettes viewer) ══════════════════════════════════════ */

QListWidget {
    background: #ECEEF2;
    border: none;
    outline: 0;
}

QListWidget::item {
    color: #0D1526;
    border: 1px solid transparent;
    border-radius: 1px;
    padding: 6px;
    margin: 4px;
}

QListWidget::item:selected {
    background: #FEF8EE;
    border: 1px solid #B8892C;
    color: #0D1526;
}

/* ═══ STATUS BAR (inversé) ═════════════════════════════════════════ */

QStatusBar {
    background: #0D1526;
    border-top: none;
    color: #8F99AD;
    font-size: 11px;
    padding: 2px 8px;
}

/* ═══ TABS ═════════════════════════════════════════════════════════ */

QTabWidget::pane {
    border: none;
    background: #FFFFFF;
}

QTabBar {
    background: #ECEEF2;
}

QTabBar::tab {
    background: #E0E3EA;
    color: #4B5675;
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
    background: #FFFFFF;
    color: #0D1526;
    border-top: 2px solid #1B3461;
    font-weight: 600;
}

QTabBar::tab:hover:!selected {
    background: #D5D9E2;
    color: #0D1526;
}

/* ═══ CASES À COCHER / BOUTONS RADIO ═══════════════════════════════
   Indicateurs dessinés explicitement : sans cela, le mode sombre de
   Windows fournit une coche claire sur fond clair, invisible. */

QCheckBox, QRadioButton {
    background: transparent;
    color: #0D1526;
    spacing: 8px;
    padding: 2px 0;
}

QCheckBox::indicator, QRadioButton::indicator {
    width: 15px;
    height: 15px;
    background: #FFFFFF;
    border: 1px solid #8F99AD;
}

QCheckBox::indicator { border-radius: 2px; }
QRadioButton::indicator { border-radius: 8px; }

QCheckBox::indicator:hover, QRadioButton::indicator:hover {
    border-color: #1B3461;
}

QCheckBox::indicator:checked, QRadioButton::indicator:checked {
    background: #1B3461;
    border-color: #1B3461;
}

QCheckBox::indicator:disabled, QRadioButton::indicator:disabled {
    background: #ECEEF2;
    border-color: #D5D9E2;
}

QCheckBox:disabled, QRadioButton:disabled { color: #8F99AD; }

/* ═══ GROUPES ══════════════════════════════════════════════════════ */

QGroupBox {
    background: #FFFFFF;
    border: 1px solid #D5D9E2;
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
    color: #4B5675;
    font-size: 11px;
    text-transform: uppercase;
}

/* Les libellés d'un groupe reposent sur son fond blanc, pas sur le gris
   de la fenêtre hérité de la règle QWidget. */
QGroupBox QLabel { background: transparent; }

/* ═══ ARBRE (rapport d'optimisation) ═══════════════════════════════ */

QTreeWidget {
    background: #FFFFFF;
    border: 1px solid #D5D9E2;
    border-radius: 2px;
    outline: 0;
    alternate-background-color: #F7F8FA;
}

QTreeWidget::item {
    color: #0D1526;
    padding: 4px 2px;
    border: none;
}

QTreeWidget::item:selected {
    background: #EEF0F5;
    color: #0D1526;
}

QHeaderView::section {
    background: #F4F5F8;
    color: #4B5675;
    border: none;
    border-bottom: 1px solid #D5D9E2;
    padding: 6px 8px;
    font-size: 11px;
    font-weight: 600;
}

/* ═══ DIALOGS ══════════════════════════════════════════════════════ */

QMessageBox, QProgressDialog, QDialog { background: #FFFFFF; }

/* Barre de progression (OCR) : couleurs explicites, indépendantes du
   mode sombre de Windows. */
QProgressBar {
    background: #EEF0F5;
    border: 1px solid #D5D9E2;
    border-radius: 2px;
    text-align: center;
    color: #0D1526;
    min-height: 16px;
}

QProgressBar::chunk { background: #1B3461; }

/* ═══ MENUS ════════════════════════════════════════════════════════ */

QMenu {
    background: #FFFFFF;
    border: 1px solid #D5D9E2;
    border-radius: 0;
    padding: 4px 0;
}

QMenu::item { padding: 7px 20px; border-radius: 0; }
QMenu::item:selected { background: #EEF0F5; color: #0D1526; }

QMenu::separator {
    height: 1px;
    background: #E0E3EA;
    margin: 3px 8px;
}

/* ═══ SPLITTER ══════════════════════════════════════════════════════ */

QSplitter::handle {
    background: #D5D9E2;
    width: 1px;
}
"""
