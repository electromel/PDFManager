"""
library.py
==========
Fenêtre principale : la « bibliothèque » de PDF.

- Glisser-déposer de fichiers PDF, ou ajout via une boîte de dialogue.
- Affichage des vignettes de la 1ère page de chaque PDF.
- Sélection multiple numérotée (1, 2, 3…) ; re-cliquer désélectionne et
  renumérote les suivants.
- Fusion des documents sélectionnés (dans l'ordre des numéros).
- Double-clic : ouvre la visionneuse du document.
"""

from __future__ import annotations

import os
from typing import Dict, List, Optional

import fitz
from PySide6.QtCore import QFile, Qt, Signal, QSize, QTimer
from PySide6.QtGui import QAction, QPixmap, QFont, QKeySequence, QShortcut
from PySide6.QtWidgets import (
    QFrame, QLabel, QVBoxLayout, QWidget, QScrollArea, QMainWindow,
    QFileDialog, QMessageBox, QToolBar, QInputDialog, QSizePolicy,
    QLineEdit, QDialog, QListWidget, QListWidgetItem,
    QHBoxLayout, QPushButton, QTabWidget, QSplitter, QMenu,
    QCheckBox, QComboBox, QGroupBox, QRadioButton, QTreeWidget,
    QTreeWidgetItem, QHeaderView, QGridLayout,
)

from . import (
    dialogs, document, files, icons, ocr, optimize, pdf_ops, printing, tasks,
)
from . import __version__, BUILD_DATE
from .flowlayout import FlowLayout
from .jobs import explain

THUMB_MAX = 260
CARD_W = 300

UNSAVED = "Modifications non enregistrées"


def norm_path(path: str) -> str:
    """Forme canonique d'un chemin (absolu, séparateurs de l'OS) : la boîte de
    dialogue Qt donne « C:/dossier/a.pdf », l'explorateur « C:\\dossier\\a.pdf » ;
    sans cela, un même fichier apparaîtrait deux fois dans la bibliothèque."""
    return os.path.normpath(os.path.abspath(path))


class SearchResultsDialog(QDialog):
    """Affiche les résultats de recherche ; double-clic ouvre le document."""

    def __init__(self, results, query, on_open, parent=None):
        super().__init__(parent)
        self.on_open = on_open
        self.setWindowTitle(f"Résultats pour « {query} »")
        self.resize(560, 420)
        lay = QVBoxLayout(self)

        total = sum(len(r["pages"]) for r in results)
        ndocs = sum(1 for r in results if r["pages"])
        lay.addWidget(QLabel(
            f"{total} page(s) trouvée(s) dans {ndocs} document(s)."
            if total else "Aucune correspondance."
        ))

        self.list = QListWidget()
        self.list.itemDoubleClicked.connect(self._open)
        lay.addWidget(self.list)

        for r in results:
            name = os.path.basename(r["path"])
            if r["pages"]:
                pages = ", ".join(str(n) for n in r["pages"])
                txt = f"📄  {name}  —  pages : {pages}"
            elif not r["has_text"]:
                txt = f"⚠  {name}  —  pas de texte (document scanné ? lancez l'OCR)"
            else:
                txt = f"—  {name}  —  aucune correspondance"
            it = QListWidgetItem(txt)
            it.setData(Qt.UserRole, r["path"])
            if not r["pages"]:
                it.setForeground(Qt.gray)
            self.list.addItem(it)

        row = QHBoxLayout()
        row.addStretch(1)
        btn = QPushButton("Fermer")
        btn.clicked.connect(self.accept)
        row.addWidget(btn)
        lay.addLayout(row)

    def _open(self, item):
        path = item.data(Qt.UserRole)
        if path and self.on_open:
            self.on_open(path)


class OptimizeDialog(QDialog):
    """Réglages du passage « contrôler / réparer / nettoyer / compresser »."""

    def __init__(self, count: int, parent=None):
        super().__init__(parent)
        self.setWindowTitle("Optimiser les PDF")
        # Bornée : sans maximum, les libellés explicatifs s'étalent sur une
        # seule ligne et la boîte devient plus large que l'écran.
        self.setMinimumWidth(620)
        self.setMaximumWidth(760)
        lay = QVBoxLayout(self)
        lay.setSpacing(12)

        intro = QLabel(
            f"{count} document(s) sélectionné(s). Chaque document est contrôlé, "
            "réparé si nécessaire, nettoyé puis compressé."
        )
        intro.setWordWrap(True)
        intro.setStyleSheet("color:#4B5675;")
        lay.addWidget(intro)

        # ---------------------------------------------- contrôle / réparation
        box_check = QGroupBox("Contrôle")
        check_lay = QVBoxLayout(box_check)
        self.chk_deep = QCheckBox(
            "Contrôle approfondi (rendu de chaque page, plus lent)"
        )
        self.chk_deep.setToolTip(
            "Rend chaque page en miniature pour détecter les pages dont le "
            "contenu est corrompu."
        )
        self.chk_repair = QCheckBox("Réparer les documents endommagés")
        self.chk_repair.setChecked(True)
        check_lay.addWidget(self.chk_deep)
        check_lay.addWidget(self.chk_repair)
        lay.addWidget(box_check)

        # --------------------------------------------------------- nettoyage
        box_clean = QGroupBox("Nettoyage")
        clean_lay = QGridLayout(box_clean)
        clean_lay.setHorizontalSpacing(18)
        self._clean_boxes = {}
        half = (len(optimize.CLEAN_OPTIONS) + 1) // 2
        for index, (key, label, hint, default) in enumerate(optimize.CLEAN_OPTIONS):
            box = QCheckBox(label)
            box.setToolTip(hint)
            box.setChecked(default)
            self._clean_boxes[key] = box
            clean_lay.addWidget(box, index % half, index // half)
        lay.addWidget(box_clean)

        # ------------------------------------------------------- compression
        box_zip = QGroupBox("Compression")
        zip_lay = QVBoxLayout(box_zip)
        self.combo_level = QComboBox()
        for level in optimize.COMPRESS_LEVELS:
            self.combo_level.addItem(optimize.COMPRESS_LABELS[level], level)
        self.combo_level.setCurrentIndex(
            optimize.COMPRESS_LEVELS.index("standard")
        )
        zip_lay.addWidget(self.combo_level)
        hint = QLabel(
            "Les deux derniers niveaux ré-échantillonnent les images : le texte "
            "reste intact, les photos et les scans perdent en finesse. Si le "
            "résultat est plus gros que l'original, celui-ci est conservé."
        )
        hint.setWordWrap(True)
        hint.setStyleSheet("color:#8F99AD;font-size:12px;")
        zip_lay.addWidget(hint)
        lay.addWidget(box_zip)

        # ----------------------------------------------------------- sortie
        box_out = QGroupBox("Résultat")
        out_lay = QVBoxLayout(box_out)
        self.radio_replace = QRadioButton("Remplacer les fichiers d'origine")
        self.radio_replace.setChecked(True)
        self.radio_copy = QRadioButton(
            f"Créer une copie suffixée « {optimize.COPY_SUFFIX} »"
        )
        out_lay.addWidget(self.radio_replace)
        out_lay.addWidget(self.radio_copy)
        lay.addWidget(box_out)

        # ---------------------------------------------------------- boutons
        buttons = QHBoxLayout()
        buttons.addStretch(1)
        btn_cancel = QPushButton("Annuler")
        btn_cancel.clicked.connect(self.reject)
        btn_ok = QPushButton("Optimiser")
        btn_ok.setDefault(True)
        btn_ok.clicked.connect(self.accept)
        buttons.addWidget(btn_cancel)
        buttons.addWidget(btn_ok)
        lay.addLayout(buttons)

    def settings(self) -> dict:
        return {
            "deep_check": self.chk_deep.isChecked(),
            "repair": self.chk_repair.isChecked(),
            "clean": {key: box.isChecked()
                      for key, box in self._clean_boxes.items()},
            "compress": self.combo_level.currentData(),
            "replace": self.radio_replace.isChecked(),
        }


class OptimizeReportDialog(QDialog):
    """Compte rendu d'optimisation : un document par ligne, détails dépliables."""

    def __init__(self, results, parent=None):
        super().__init__(parent)
        self.setWindowTitle("Rapport d'optimisation")
        self.resize(860, 500)
        lay = QVBoxLayout(self)

        changed = [r for r in results if r["status"] == "done"]
        before = sum(r["size_before"] for r in changed)
        after = sum(r["size_after"] for r in changed)
        gain = int(round((before - after) * 100.0 / before)) if before else 0

        counts = {key: sum(1 for r in results if r["status"] == key)
                  for key in ("done", "unchanged", "failed", "cancelled")}
        parts = []
        if counts["done"]:
            parts.append(
                f"{counts['done']} optimisé(s) : {optimize.human_size(before)} "
                f"→ {optimize.human_size(after)}, "
                f"{abs(gain)} % de {'moins' if gain >= 0 else 'plus'}"
            )
            improvements = sum(optimize.improvement_count(r) for r in results)
            if improvements:
                parts.append(f"{improvements} amélioration(s) appliquée(s)")
        if counts["unchanged"]:
            parts.append(f"{counts['unchanged']} inchangé(s)")
        if counts["failed"]:
            parts.append(f"{counts['failed']} en échec")
        if counts["cancelled"]:
            parts.append(f"{counts['cancelled']} annulé(s)")

        title = QLabel(" · ".join(parts) or "Aucun document traité.")
        title.setWordWrap(True)
        title.setStyleSheet("font-weight:600;font-size:14px;")
        lay.addWidget(title)

        if counts["failed"] or counts["cancelled"] or counts["unchanged"]:
            note = QLabel(
                "Dépliez une ligne pour savoir jusqu'où le traitement est allé "
                "et pourquoi il s'est arrêté là."
            )
            note.setWordWrap(True)
            note.setStyleSheet("color:#8F99AD;font-size:12px;")
            lay.addWidget(note)

        tree = QTreeWidget()
        tree.setColumnCount(4)
        tree.setHeaderLabels(["Document", "Avant", "Après", "Gain"])
        tree.setAlternatingRowColors(True)
        tree.header().setSectionResizeMode(0, QHeaderView.Stretch)
        for column in (1, 2, 3):
            tree.header().setSectionResizeMode(column, QHeaderView.ResizeToContents)

        for result in results:
            item = self._item_for(result)
            tree.addTopLevelItem(item)
            # Déplié dès que le résultat mérite une explication — et après
            # l'ajout à l'arbre, sinon l'état est ignoré.
            if result["status"] != "done" or result["repaired"]:
                item.setExpanded(True)
            if result["status"] == "failed":
                # Un échec : on montre d'emblée où le traitement s'est arrêté.
                for index in range(item.childCount()):
                    item.child(index).setExpanded(True)
        lay.addWidget(tree)

        buttons = QHBoxLayout()
        buttons.addStretch(1)
        btn = QPushButton("Fermer")
        btn.clicked.connect(self.accept)
        buttons.addWidget(btn)
        lay.addLayout(buttons)

    #: Marqueur d'état en tête de ligne, et l'état écrit en toutes lettres.
    STATUS = {
        "done":      ("✓", "Terminé"),
        "unchanged": ("=", "Inchangé"),
        "failed":    ("✕", "Échec"),
        "cancelled": ("⊘", "Annulé"),
    }

    @classmethod
    def _item_for(cls, result) -> QTreeWidgetItem:
        status = result["status"]
        glyph, label = cls.STATUS.get(status, ("?", "Inconnu"))
        # Sur un échec, la copie de sortie n'existe pas : on nomme la source.
        name = os.path.basename(
            result["path"] if status == "failed"
            else (result["out_path"] or result["path"])
        )

        if status in ("failed", "cancelled"):
            item = QTreeWidgetItem([f"{glyph}  {name}", "—", "—", label])
        else:
            item = QTreeWidgetItem([
                f"{glyph}  {name}",
                optimize.human_size(result["size_before"]),
                optimize.human_size(result["size_after"]),
                f"{optimize.gain_percent(result)} %",
            ])

        # 1. le verdict, 2. pourquoi, 3. jusqu'où on est allé, 4. les constats
        # du contrôle, 5. ce qui a été fait : lues à la suite, ces lignes
        # racontent le traitement du document.
        def add(parent, text):
            # Une ligne d'arbre tronque au lieu de revenir à la ligne :
            # l'infobulle garantit que le texte reste lisible en entier.
            child = QTreeWidgetItem([text])
            child.setToolTip(0, text.strip())
            parent.addChild(child)
            return child

        add(item, result["summary"])
        for note in result["notes"]:
            add(item, f"   {note}")

        if result["steps"]:
            # Le détail du parcours est replié : l'en-tête suffit le plus
            # souvent à savoir si le traitement est allé jusqu'au bout.
            group = add(item, optimize.steps_headline(result))
            group.setToolTip(0, optimize.steps_text(result))
            for label, state in result["steps"]:
                add(group, label if state is None else f"{label} — {state}")

        for issue in (result["report"] or {}).get("issues", []):
            add(item, f"⚠  {issue}")

        count = optimize.improvement_count(result)
        if count:
            improved = add(item, f"Améliorations : {count}")
            removed = [a for a in result["actions"] if a in result["cleaned"]]
            for line in result["actions"]:
                if line not in result["cleaned"]:
                    add(improved, f"·  {line}")
            if removed:
                group = add(improved, f"Éléments retirés : {len(removed)}")
                for line in removed:
                    add(group, f"·  {line}")
                group.setExpanded(True)
            improved.setExpanded(True)
        else:
            for line in result["actions"]:
                add(item, f"·  {line}")
        return item


class PdfCard(QFrame):
    """Vignette cliquable représentant un document PDF."""

    clicked = Signal(str)
    doubleClicked = Signal(str)
    rightClicked = Signal(str, object)   # (path, position globale)

    def __init__(self, path: str, parent: QWidget | None = None):
        super().__init__(parent)
        self.path = path
        self._selected_number: Optional[int] = None
        self._active: bool = False        # document actuellement affiché à droite

        self.setObjectName("PdfCard")
        self.setFixedWidth(CARD_W)
        self.setSizePolicy(QSizePolicy.Fixed, QSizePolicy.Fixed)
        self._apply_style()

        layout = QVBoxLayout(self)
        layout.setContentsMargins(12, 12, 12, 12)
        layout.setSpacing(8)

        # Vignette
        self.thumb = QLabel()
        self.thumb.setAlignment(Qt.AlignCenter)
        self.thumb.setFixedHeight(THUMB_MAX + 16)
        self.thumb.setStyleSheet(
            "background:#F4F5F8;border:1px solid #D5D9E2;border-radius:0;")
        self.thumb.setText("…")
        layout.addWidget(self.thumb)

        # Badge de sélection (au-dessus de la vignette)
        self.badge = QLabel("", self.thumb)
        self.badge.setAlignment(Qt.AlignCenter)
        self.badge.setFixedSize(36, 36)
        self.badge.move(12, 12)
        f_badge = QFont(); f_badge.setPointSize(13); f_badge.setBold(True)
        self.badge.setFont(f_badge)
        self.badge.setStyleSheet(
            "background:#B8892C;color:white;border-radius:18px;font-weight:bold;"
            "border:2px solid white;"
        )
        self.badge.hide()

        # Nom du fichier
        name = os.path.basename(path)
        self.name_label = QLabel(name)
        self.name_label.setWordWrap(True)
        self.name_label.setAlignment(Qt.AlignHCenter | Qt.AlignTop)
        self.name_label.setFixedHeight(46)
        f = QFont()
        f.setPointSize(10)
        self.name_label.setFont(f)
        layout.addWidget(self.name_label)

        # Nombre de pages (renseigné avec la vignette, voir `load`)
        self.pages_label = QLabel("")
        self.pages_label.setAlignment(Qt.AlignCenter)
        self.pages_label.setStyleSheet(
            "color:#8F99AD;font-family:Consolas,monospace;font-size:10px;"
        )
        gf = QFont("Consolas")
        gf.setPointSize(8)
        self.pages_label.setFont(gf)
        layout.addWidget(self.pages_label)

    def _apply_style(self):
        if self._selected_number is not None:
            self.setStyleSheet(
                "#PdfCard{"
                "background:#FEF8EE;"
                "border-top:1px solid #D5D9E2;"
                "border-right:1px solid #D5D9E2;"
                "border-bottom:1px solid #D5D9E2;"
                "border-left:4px solid #B8892C;"
                "border-radius:0;}"
            )
        elif self._active:
            self.setStyleSheet(
                "#PdfCard{"
                "background:#F5F2E8;"
                "border-top:1px solid #D5D9E2;"
                "border-right:1px solid #D5D9E2;"
                "border-bottom:1px solid #D5D9E2;"
                "border-left:4px solid #B8892C;"
                "border-radius:0;}"
            )
        else:
            self.setStyleSheet(
                "#PdfCard{"
                "background:#FFFFFF;"
                "border-top:1px solid #D5D9E2;"
                "border-right:1px solid #D5D9E2;"
                "border-bottom:1px solid #D5D9E2;"
                "border-left:4px solid transparent;"
                "border-radius:0;}"
                "#PdfCard:hover{"
                "border-left:4px solid #1B3461;"
                "border-top:1px solid #C8D0DB;"
                "border-right:1px solid #C8D0DB;"
                "border-bottom:1px solid #C8D0DB;}"
            )

    def set_active(self, active: bool):
        if self._active != active:
            self._active = active
            self._apply_style()

    def load(self):
        """Dessine la vignette et compte les pages. Séparé du constructeur :
        la bibliothèque les charge une par une, sans figer la fenêtre."""
        locked = pdf_ops.is_password_protected(self.path)
        png = None if locked else pdf_ops.render_first_page_png(
            self.path, max_size=THUMB_MAX)
        if png:
            pix = QPixmap()
            pix.loadFromData(png)
            self.thumb.setPixmap(pix)
        else:
            self.thumb.setPixmap(QPixmap())
            self.thumb.setText("🔒 Protégé par mot de passe" if locked
                               else "PDF illisible")
        if locked:
            self.pages_label.setText("protégé")
        else:
            self.pages_label.setText(f"{pdf_ops.page_count(self.path)} page(s)")

    def reload(self):
        """Recharge la vignette et le nombre de pages depuis le fichier (après
        une modification enregistrée sous le même nom)."""
        self.load()

    def set_selected_number(self, number: Optional[int]):
        self._selected_number = number
        if number is None:
            self.badge.hide()
        else:
            self.badge.setText(str(number))
            self.badge.show()
        self._apply_style()

    def mousePressEvent(self, event):
        if event.button() == Qt.LeftButton:
            self.clicked.emit(self.path)
        super().mousePressEvent(event)

    def mouseDoubleClickEvent(self, event):
        if event.button() == Qt.LeftButton:
            self.doubleClicked.emit(self.path)
        super().mouseDoubleClickEvent(event)

    def contextMenuEvent(self, event):
        self.rightClicked.emit(self.path, event.globalPos())


class LibraryWindow(QMainWindow):
    def __init__(self):
        super().__init__()
        self.setWindowTitle(
            f"PDF Manager — v{__version__}" + (f" — build du {BUILD_DATE}" if BUILD_DATE else "")
        )
        # Assez large pour que la barre d'outils de la visionneuse (moitié
        # droite de la fenêtre) montre ses outils sans repli.
        self.resize(1280, 800)
        self.setAcceptDrops(True)

        self._cards: Dict[str, PdfCard] = {}
        self._order: List[str] = []          # ordre d'ajout
        self._selection: List[str] = []      # ordre de sélection (numérotation)
        self._open_tabs: dict = {}           # path -> panneau visionneuse (onglet)
        self._thumb_queue: List[PdfCard] = []   # vignettes restant à dessiner

        self._build_toolbar()
        # Enregistrer agit sur le document affiché, où que soit le focus.
        QShortcut(QKeySequence.Save, self, lambda: self._save_current("save"))
        QShortcut(QKeySequence("Ctrl+Shift+S"), self,
                  lambda: self._save_current("save_as"))

        # Zone de défilement avec galerie de vignettes
        self.container = QWidget()
        self.flow = FlowLayout(self.container)
        self.scroll = QScrollArea()
        self.scroll.setWidgetResizable(True)
        self.scroll.setWidget(self.container)

        # Volet droit : onglets de visionneuses (caché tant qu'aucun PDF ouvert)
        self.tabs = QTabWidget()
        self.tabs.setTabsClosable(True)
        self.tabs.setMovable(True)
        self.tabs.setDocumentMode(True)
        self.tabs.tabCloseRequested.connect(self._close_tab)
        self.tabs.currentChanged.connect(self._on_tab_changed)
        self.tabs.tabBar().setContextMenuPolicy(Qt.CustomContextMenu)
        self.tabs.tabBar().customContextMenuRequested.connect(self._tab_context_menu)
        self.tabs.hide()

        self.splitter = QSplitter(Qt.Horizontal)
        self.splitter.addWidget(self.scroll)
        self.splitter.addWidget(self.tabs)
        self.splitter.setStretchFactor(0, 1)
        self.splitter.setStretchFactor(1, 1)
        self.splitter.setChildrenCollapsible(False)
        self.setCentralWidget(self.splitter)

        self._empty_hint = QLabel(
            "Glissez-déposez des fichiers PDF ici\nou utilisez « Ajouter des PDF »",
            self.container,
        )
        self._empty_hint.setAlignment(Qt.AlignCenter)
        self._empty_hint.setStyleSheet(
            "color:#8F99AD;font-size:13px;font-family:'Segoe UI Variable','Segoe UI',sans-serif;"
        )
        self._update_empty_hint()

        self.statusBar().showMessage("Prêt")

    # ----------------------------------------------------------------- UI --
    def _build_toolbar(self):
        tb = QToolBar("Actions")
        tb.setMovable(False)
        tb.setIconSize(QSize(28, 28))
        tb.setToolButtonStyle(Qt.ToolButtonTextBesideIcon)
        self.addToolBar(tb)

        # Icône seule (le texte complet reste en infobulle)
        act_add = QAction(icons.icon("file-plus"), "", self)
        act_add.setToolTip("Ajouter des PDF")
        act_add.triggered.connect(self.add_dialog)
        tb.addAction(act_add)

        tb.addSeparator()

        self.act_merge = QAction(icons.icon("merge"), "Fusion", self)
        self.act_merge.setToolTip("Fusionner la sélection")
        self.act_merge.triggered.connect(self.merge_selection)
        tb.addAction(self.act_merge)

        self.act_ocr = QAction(icons.icon("ocr"), "OCR", self)
        self.act_ocr.setToolTip("OCR sur la sélection")
        self.act_ocr.triggered.connect(self.ocr_selection)
        tb.addAction(self.act_ocr)

        self.act_optimize = QAction(icons.icon("optimize"), "Optimiser", self)
        self.act_optimize.setToolTip(
            "Contrôler, réparer, nettoyer et compresser la sélection"
        )
        self.act_optimize.triggered.connect(self.optimize_selection)
        tb.addAction(self.act_optimize)

        self.act_print = QAction(icons.icon("printer"), "", self)
        self.act_print.setToolTip("Imprimer la sélection  (Ctrl+P)")
        self.act_print.setShortcut(QKeySequence.Print)
        self.act_print.triggered.connect(self.print_selection)
        tb.addAction(self.act_print)

        self.act_open = QAction(icons.icon("eye"), "Ouvrir", self)
        self.act_open.setToolTip("Ouvrir le document sélectionné dans le volet de droite")
        self.act_open.triggered.connect(self._open_selected_single)
        tb.addAction(self.act_open)

        tb.addSeparator()

        self.act_select_all = QAction(icons.icon("check"), "Tout sélectionner", self)
        self.act_select_all.setToolTip("Tout sélectionner / désélectionner  (Ctrl+A)")
        self.act_select_all.setShortcut(QKeySequence.SelectAll)
        self.act_select_all.triggered.connect(self.toggle_select_all)
        tb.addAction(self.act_select_all)

        self.act_remove = QAction(icons.icon("trash"), "", self)
        self.act_remove.setToolTip("Retirer de la liste ou mettre à la corbeille")
        self.act_remove.triggered.connect(self.remove_selected)
        tb.addAction(self.act_remove)

        tb.addSeparator()
        self.search_edit = QLineEdit()
        self.search_edit.setPlaceholderText("Rechercher dans la sélection…")
        self.search_edit.setMaximumWidth(240)
        self.search_edit.returnPressed.connect(self.search_selection)
        tb.addWidget(self.search_edit)
        act_search = QAction(icons.icon("search"), "", self)
        act_search.setToolTip("Rechercher")
        act_search.triggered.connect(self.search_selection)
        tb.addAction(act_search)

    def _update_empty_hint(self):
        if self._order:
            self._empty_hint.hide()
        else:
            self._empty_hint.setGeometry(0, 0, self.container.width() or 800, 400)
            self._empty_hint.show()

    def resizeEvent(self, event):
        super().resizeEvent(event)
        if not self._order:
            self._empty_hint.setGeometry(0, 0, self.container.width(), 300)

    # ------------------------------------------------------ Ajout fichiers --
    def add_dialog(self):
        paths, _ = QFileDialog.getOpenFileNames(
            self, "Ajouter des PDF", "", "Fichiers PDF (*.pdf)"
        )
        if paths:
            self.add_paths(paths)

    def add_paths(self, paths: List[str]):
        added = 0
        for p in paths:
            p = norm_path(p) if p else p
            if not p or not p.lower().endswith(".pdf"):
                continue
            if p in self._cards:
                continue
            if not os.path.isfile(p):
                continue
            card = PdfCard(p)
            card.clicked.connect(self.toggle_selection)
            card.doubleClicked.connect(self.open_viewer)
            card.rightClicked.connect(self._card_context_menu)
            self.flow.addWidget(card)
            self._cards[p] = card
            self._order.append(p)
            self._thumb_queue.append(card)
            added += 1
        if added:
            self._relayout_sorted()
        self._update_empty_hint()
        if added:
            self.statusBar().showMessage(f"{added} document(s) ajouté(s)")
            QTimer.singleShot(0, self._load_next_thumb)

    def _load_next_thumb(self):
        """Dessine une vignette puis rend la main : l'ajout de nombreux PDF
        ne fige plus la fenêtre."""
        while self._thumb_queue:
            card = self._thumb_queue.pop(0)
            if self._cards.get(card.path) is card:     # pas retirée entre-temps
                card.load()
                break
        if self._thumb_queue:
            QTimer.singleShot(0, self._load_next_thumb)

    def _relayout_sorted(self):
        """Ordonne les cartes par nom de fichier (insensible à la casse)."""
        self._order.sort(key=lambda p: os.path.basename(p).lower())
        for p in self._order:
            card = self._cards.get(p)
            if card:
                self.flow.removeWidget(card)
        for p in self._order:
            card = self._cards.get(p)
            if card:
                self.flow.addWidget(card)
        self.container.updateGeometry()

    # ---------------------------------------------------- Glisser-déposer --
    def dragEnterEvent(self, event):
        if event.mimeData().hasUrls():
            if any(u.toLocalFile().lower().endswith(".pdf") for u in event.mimeData().urls()):
                event.acceptProposedAction()

    def dropEvent(self, event):
        paths = [u.toLocalFile() for u in event.mimeData().urls()]
        self.add_paths(paths)

    # --------------------------------------------------------- Sélection --
    def toggle_selection(self, path: str):
        if path in self._selection:
            self._selection.remove(path)
        else:
            self._selection.append(path)
        self._refresh_badges()

    def clear_selection(self):
        self._selection.clear()
        self._refresh_badges()

    def toggle_select_all(self):
        if self._order and len(self._selection) == len(self._order):
            self._selection.clear()
        else:
            self._selection = list(self._order)
        self._refresh_badges()

    def _refresh_badges(self):
        for p, card in self._cards.items():
            if p in self._selection:
                card.set_selected_number(self._selection.index(p) + 1)
            else:
                card.set_selected_number(None)
        if self._order and len(self._selection) == len(self._order):
            self.act_select_all.setText("Tout désélectionner")
        else:
            self.act_select_all.setText("Tout sélectionner")
        self.statusBar().showMessage(f"{len(self._selection)} sélectionné(s)")

    def remove_selected(self):
        targets = list(self._selection) if self._selection else []
        if not targets:
            QMessageBox.information(
                self, "Aucune sélection",
                "Sélectionnez d'abord un ou plusieurs documents."
            )
            return

        self._remove_paths(targets)

    def _remove_paths(self, targets):
        """Propose de retirer de la liste (défaut) ou de mettre à la corbeille."""
        names = "\n".join(os.path.basename(path) for path in targets[:10])
        if len(targets) > 10:
            names += f"\n… et {len(targets) - 10} autres"
        choice = dialogs.choose(
            self, "Retirer des documents", f"{names}\n\nQue souhaitez-vous faire ?",
            "Retirer de la liste", "Mettre à la corbeille")
        if choice == "Retirer de la liste":
            for path in targets:
                if self._close_tab_for_path(path):   # sinon : travail à garder
                    self._forget(path)
        elif choice == "Mettre à la corbeille":
            self._recycle(targets)

    def _recycle(self, targets):
        """Met des fichiers à la corbeille de Windows. Un fichier qui n'a pas pu
        y aller reste dans la liste."""
        stuck = []
        for path in targets:
            if not self._close_tab_for_path(path):
                continue
            if QFile.moveToTrash(path) or not os.path.exists(path):
                self._forget(path)
            else:
                stuck.append(os.path.basename(path))
        if stuck:
            dialogs.warn(
                self, "Suppression incomplète",
                "Ces fichiers n'ont pas pu être mis à la corbeille (ouverts dans "
                "un autre programme, ou sur un disque sans corbeille). Ils "
                "restent en place :\n\n" + "\n".join(stuck))

    def _forget(self, path: str):
        """Retire un document de la liste, sans toucher au fichier."""
        card = self._cards.pop(path, None)
        if card:
            self.flow.removeWidget(card)
            card.deleteLater()
        if path in self._order:
            self._order.remove(path)
        if path in self._selection:
            self._selection.remove(path)
        self._refresh_badges()
        self._update_empty_hint()

    # ----------------------------------------------- Menu contextuel carte --
    def _card_context_menu(self, path, global_pos):
        menu = QMenu(self)
        a_open = menu.addAction(icons.icon("eye"), "Ouvrir")
        a_rename = menu.addAction(icons.icon("edit"), "Renommer")
        a_ocr = menu.addAction(icons.icon("ocr"), "OCR")
        a_optimize = menu.addAction(icons.icon("optimize"), "Optimiser…")
        a_optimize.setToolTip("Contrôler, réparer, nettoyer et compresser")
        a_print = menu.addAction(icons.icon("printer"), "Imprimer…")
        a_merge = menu.addAction(icons.icon("merge"), "Fusionner la sélection")
        a_merge.setEnabled(len(self._selection) >= 2)
        a_merge.setToolTip("Sélectionnez au moins deux documents")
        menu.addSeparator()
        a_del = menu.addAction(icons.icon("trash"), "Supprimer")
        chosen = menu.exec(global_pos)
        if chosen == a_open:
            self.open_viewer(path)
        elif chosen == a_rename:
            self._rename_file(path)
        elif chosen == a_ocr:
            self._run_ocr_on([path])
        elif chosen == a_optimize:
            self._run_optimize_on([path])
        elif chosen == a_print:
            self._print_paths([path])
        elif chosen == a_merge:
            self.merge_selection()
        elif chosen == a_del:
            self._remove_paths([path])

    def _rename_file(self, path):
        base = os.path.basename(path)
        name, ext = os.path.splitext(base)
        new_name, ok = QInputDialog.getText(
            self, "Renommer", "Nouveau nom du fichier :", text=name
        )
        if not ok:
            return
        new_name = new_name.strip()
        if not new_name:
            return
        if not new_name.lower().endswith(".pdf"):
            new_name += ext if ext else ".pdf"
        if new_name == base:
            return
        problem = files.name_problem(new_name)
        new_path = os.path.join(os.path.dirname(path), new_name)
        # Un simple changement de casse désigne le même fichier pour Windows.
        if not problem and os.path.normcase(new_path) != os.path.normcase(path) \
                and os.path.exists(new_path):
            problem = "Un fichier de ce nom existe déjà."
        if problem:
            dialogs.warn(self, "Renommer", problem)
            return
        try:
            os.rename(path, new_path)
        except OSError as error:
            dialogs.fail(self, "Renommer",
                         f"« {base} » n'a pas pu être renommé. Il est peut-être "
                         "ouvert dans un autre programme.", error)
            return
        panel = self._open_tabs.pop(path, None)
        if panel is not None:                     # l'onglet suit, travail compris
            self._open_tabs[new_path] = panel
            panel.set_path(new_path)
            self.tabs.setTabToolTip(self.tabs.indexOf(panel), new_path)
        card = self._cards.pop(path, None)
        if card:
            card.path = new_path
            card.name_label.setText(new_name)
            self._cards[new_path] = card
        self._order = [new_path if p == path else p for p in self._order]
        self._selection = [new_path if p == path else p for p in self._selection]
        self._relayout_sorted()
        self._refresh_badges()
        self.statusBar().showMessage(f"Renommé : {new_name}")

    # ------------------------------------------------------- Visionneuse --
    def _open_selected_single(self):
        if len(self._selection) == 1:
            self.open_viewer(self._selection[0])
        else:
            QMessageBox.information(
                self, "Ouvrir",
                "Sélectionnez UN seul document (badge « 1 ») pour l'ouvrir, "
                "ou double-cliquez sur sa vignette."
            )

    def open_files(self, paths: List[str]):
        """Ouvre des documents demandés depuis l'extérieur : ligne de commande,
        « Ouvrir avec » de Windows, glisser-déposer sur l'exécutable.

        Les fichiers sont ajoutés à la bibliothèque (s'ils n'y sont pas déjà)
        puis affichés dans le volet de droite."""
        paths = [norm_path(p) for p in paths]
        self.add_paths(paths)
        for path in paths:
            if path in self._cards:
                self.open_viewer(path)

    def open_viewer(self, path: str):
        from .viewer import ViewerWindow
        path = norm_path(path)
        # Onglet déjà ouvert pour ce document ?
        existing = self._open_tabs.get(path)
        if existing is not None and self.tabs.indexOf(existing) != -1:
            self.tabs.setCurrentWidget(existing)
            self._reveal_tabs()
            return
        try:
            panel = ViewerWindow(path, library=self)
        except Exception as error:
            dialogs.fail(self, "Ouverture impossible",
                         f"« {os.path.basename(path)} » n'a pas pu être ouvert."
                         f"\n\n{explain(error)}", error)
            return
        idx = self.tabs.addTab(panel, panel.tab_title())
        self.tabs.setTabToolTip(idx, path)
        self._open_tabs[path] = panel
        panel.titleChanged.connect(lambda pn=panel: self._update_tab_title(pn))
        panel.pathChanged.connect(self._on_panel_path_changed)
        self.tabs.setCurrentIndex(idx)
        self._reveal_tabs()

    def _reveal_tabs(self):
        if self.tabs.isHidden():
            self.tabs.show()
            total = self.splitter.width() or self.width()
            # La visionneuse prend les deux tiers : sa barre d'outils est
            # fournie (annotation, pages, OCR) et doit rester lisible.
            self.splitter.setSizes([total // 3, total - total // 3])

    def _update_tab_title(self, panel):
        idx = self.tabs.indexOf(panel)
        if idx != -1:
            self.tabs.setTabText(idx, panel.tab_title())

    def _confirm_discard(self, panel) -> bool:
        """Propose d'enregistrer un document modifié avant de le fermer.
        Renvoie False si l'utilisateur renonce à fermer."""
        if not panel.modified:
            return True
        self.tabs.setCurrentWidget(panel)
        choice = dialogs.choose(
            self, UNSAVED,
            f"« {os.path.basename(panel.path)} » a été modifié.\n\n"
            "Enregistrer les modifications avant de fermer ?",
            "Enregistrer", "Ne pas enregistrer", icon=QMessageBox.Warning)
        if choice == "Enregistrer":
            return panel.save()
        return choice is not None

    def _save_current(self, action: str):
        """Ctrl+S et Ctrl+Maj+S : le document de l'onglet affiché."""
        panel = self.tabs.currentWidget()
        if panel is not None:
            getattr(panel, action)()

    def _close_tab(self, index: int) -> bool:
        panel = self.tabs.widget(index)
        if not self._confirm_discard(panel):
            return False
        closed_path = getattr(panel, "path", None)
        # retire l'entrée du dictionnaire
        for k, v in list(self._open_tabs.items()):
            if v is panel:
                del self._open_tabs[k]
        self.tabs.removeTab(index)
        try:
            panel.close()
        except Exception:
            pass
        panel.deleteLater()
        if self.tabs.count() == 0:
            self.tabs.hide()
            # plus aucun onglet : on sélectionne dans la liste le fichier fermé
            if closed_path and closed_path in self._cards:
                self._selection = [closed_path]
                self._refresh_badges()
                self.scroll.ensureWidgetVisible(self._cards[closed_path])
        return True

    def _on_panel_path_changed(self, old: str, new: str):
        """Une visionneuse a été enregistrée sous un autre nom : l'onglet suit."""
        panel = self._open_tabs.pop(norm_path(old), None)
        if panel is not None:
            self._open_tabs[norm_path(new)] = panel
            idx = self.tabs.indexOf(panel)
            if idx != -1:
                self.tabs.setTabToolTip(idx, new)

    def closeEvent(self, event):
        """Ne ferme pas l'application sur des modifications non enregistrées."""
        for index in range(self.tabs.count()):
            if not self._confirm_discard(self.tabs.widget(index)):
                event.ignore()
                return
        tasks.cancel_all()
        self._thumb_queue.clear()              # vignettes encore à dessiner
        for index in range(self.tabs.count()):
            try:
                self.tabs.widget(index).close()
            except Exception:
                pass
        super().closeEvent(event)

    def _tab_context_menu(self, pos):
        bar = self.tabs.tabBar()
        index = bar.tabAt(pos)
        if index < 0:
            return
        menu = QMenu(self)
        a_close = menu.addAction("Fermer le fichier courant")
        a_all = menu.addAction("Fermer tous les fichiers")
        chosen = menu.exec(bar.mapToGlobal(pos))
        if chosen == a_close:
            self._close_tab(index)
        elif chosen == a_all:
            self._close_all_tabs()

    def _close_all_tabs(self):
        while self.tabs.count():
            if not self._close_tab(0):
                break

    def _on_tab_changed(self, index: int):
        """Synchronise la sélection visuelle à gauche avec l'onglet affiché."""
        path = None
        if index >= 0:
            panel = self.tabs.widget(index)
            path = getattr(panel, "path", None)
        self._set_active_card(path)

    def _set_active_card(self, path):
        for p, card in self._cards.items():
            card.set_active(p == path)
        if path and path in self._cards:
            self.scroll.ensureWidgetVisible(self._cards[path])

    def _close_tab_for_path(self, path: str) -> bool:
        """Ferme l'onglet (et libère le fichier) si ce document est ouvert.
        Renvoie False si l'utilisateur a renoncé à fermer un document modifié."""
        panel = self._open_tabs.get(path)
        if panel is not None:
            idx = self.tabs.indexOf(panel)
            if idx != -1:
                return self._close_tab(idx)
        return True

    def notify_new_file(self, path: str):
        """Appelé par la visionneuse après une sauvegarde/split/OCR.
        Ajoute le document à la bibliothèque, ou rafraîchit sa vignette s'il
        y figure déjà (enregistrement sous le même nom)."""
        path = norm_path(path)
        if path in self._cards:
            self.refresh_file(path)
        else:
            self.add_paths([path])

    def refresh_file(self, path: str):
        """Met à jour la vignette et le nombre de pages d'un document existant."""
        card = self._cards.get(norm_path(path))
        if card:
            card.reload()
            self.statusBar().showMessage(f"Vignette mise à jour : {os.path.basename(path)}")

    # ------------------------------------------------ Avant un traitement --
    def _prepare(self, paths: List[str], in_place: bool) -> List[dict]:
        """Documents prêts à être traités, avec leur mot de passe.

        Le travail en cours dans les onglets est enregistré d'abord, et les
        documents signés sont écartés si l'utilisateur veut les laisser
        intacts. La liste est vide s'il renonce."""
        if not self._save_open_work(paths, in_place):
            return []
        items, signed = [], []
        for path in paths:
            panel = self._open_tabs.get(path)
            password = panel.password if panel else ""
            try:
                with fitz.open(path) as doc:
                    if doc.needs_pass and not doc.authenticate(password):
                        password = dialogs.ask_password(self, path)
                        doc.authenticate(password or "")
                    if not doc.is_encrypted and document.is_signed(doc):
                        signed.append(path)
            except Exception:
                pass                         # illisible : le traitement le dira
            items.append({"path": path, "password": password})
        if signed and in_place:
            choice = dialogs.choose(
                self, "Documents signés",
                "Ces documents portent une signature électronique, que le "
                "traitement rendrait invalide :\n\n"
                + "\n".join(os.path.basename(path) for path in signed),
                "Les laisser intacts", "Les traiter quand même")
            if choice is None:
                return []
            if choice == "Les laisser intacts":
                items = [item for item in items if item["path"] not in signed]
        return items

    def _save_open_work(self, paths: List[str], in_place: bool) -> bool:
        """Un traitement lit le fichier du disque : que faire des modifications
        encore à l'écran ? Renvoie False si l'utilisateur renonce."""
        modified = [self._open_tabs[path] for path in paths
                    if path in self._open_tabs and self._open_tabs[path].modified]
        if not modified:
            return True
        choices = ["Enregistrer et continuer"]
        if not in_place:                     # sinon elles seraient perdues
            choices.append("Continuer sans elles")
        choice = dialogs.choose(
            self, UNSAVED, "Ces documents ont des modifications non enregistrées :"
            "\n\n" + "\n".join(os.path.basename(panel.path) for panel in modified),
            *choices, icon=QMessageBox.Warning)
        if choice == "Enregistrer et continuer":
            return all(panel.save() for panel in modified)
        return choice is not None

    def _show_result(self, path: str):
        """Un traitement a écrit ce fichier : onglet et vignette suivent."""
        panel = self._open_tabs.get(norm_path(path))
        if panel is not None:
            panel.reload()
        self.notify_new_file(path)

    # --------------------------------------------------------- OCR multi --
    def ocr_selection(self):
        if not self._selection:
            dialogs.inform(self, "OCR",
                           "Sélectionnez d'abord un ou plusieurs documents.")
            return
        self._run_ocr_on(list(self._selection))

    def _run_ocr_on(self, paths):
        """Rend cherchables des documents (sélection ou menu contextuel)."""
        if not ocr.is_available():
            dialogs.warn(self, "OCR indisponible", ocr.MISSING_ENGINE)
            return
        choice = dialogs.choose(
            self, "OCR",
            f"Rendre {len(paths)} document(s) cherchable(s) par reconnaissance "
            "du texte.", "Remplacer les originaux", "Créer des copies")
        if choice is None:
            return
        in_place = choice == "Remplacer les originaux"
        items = self._prepare(paths, in_place)
        for item in items:
            item["out"] = item["path"] if in_place else files.free_name(
                files.with_suffix(item["path"], "_ocr"))
        if not items:
            return
        outcome = tasks.run(self, "OCR en cours", "ocr", items)
        done = [r for r in outcome.results if r["status"] == "done"]
        for result in done:
            self._show_result(result["out_path"])
        self.clear_selection()

        lines = [f"{len(done)} document(s) cherchable(s) sur {len(items)}."]
        lines += [f"« {os.path.basename(item['path'])} » est verrouillé par un autre "
                  "programme : sa version cherchable est dans "
                  f"« {os.path.basename(result['out_path'])} »."
                  for item, result in zip(items, outcome.results)
                  if result["status"] == "done" and result["out_path"] != item["out"]]
        lines += [f"« {os.path.basename(result['path'])} » : {result['error']}"
                  for result in outcome.results if result["status"] != "done"]
        if outcome.cancelled:
            lines.append("Les documents restants n'ont pas été traités.")
        report = dialogs.inform if len(lines) == 1 else dialogs.warn
        report(self, "OCR interrompu" if outcome.cancelled else "OCR terminé",
               "\n\n".join(lines))

    # -------------------------------------------------------- Optimiser --
    def optimize_selection(self):
        if not self._selection:
            dialogs.inform(self, "Optimiser",
                           "Sélectionnez d'abord un ou plusieurs documents.")
            return
        self._run_optimize_on(list(self._selection))

    def _run_optimize_on(self, paths):
        """Contrôle / réparation / nettoyage / compression d'une liste de PDF."""
        dialog = OptimizeDialog(len(paths), self)
        if dialog.exec() != QDialog.Accepted:
            return
        settings = dialog.settings()
        in_place = settings.pop("replace")
        items = self._prepare(paths, in_place)
        for item in items:
            item["out"] = item["path"] if in_place else files.free_name(
                files.with_suffix(item["path"], optimize.COPY_SUFFIX))
        if not items:
            return
        outcome = tasks.run(self, "Optimisation en cours", "optimise", items,
                            **settings)
        # Un traitement arrêté net n'a pas pu rédiger son compte rendu, et les
        # documents annulés y figurent aussi : aucun ne disparaît sans raison.
        results = [r if "steps" in r else optimize.failed_result(r["path"], r["error"])
                   for r in outcome.results]
        results += [optimize.cancelled_result(item["path"])
                    for item in items[len(results):]]
        changed = [r for r in results if r["status"] == "done"]
        for result in changed:
            self._show_result(result["out_path"])
        self.clear_selection()

        saved = sum(max(0, r["size_before"] - r["size_after"]) for r in changed)
        stuck = [r for r in results if r["status"] in ("failed", "cancelled")]
        message = (
            f"Optimisation terminée — {len(changed)}/{len(results)} document(s) "
            f"modifié(s), {optimize.human_size(saved)} récupéré(s)."
        )
        if stuck:
            message += f" {len(stuck)} n'ont pas abouti (voir le rapport)."
        self.statusBar().showMessage(message)
        OptimizeReportDialog(results, self).exec()

    # -------------------------------------------------------- Impression --
    def print_selection(self):
        if not self._selection:
            QMessageBox.information(
                self, "Imprimer",
                "Sélectionnez d'abord un ou plusieurs documents à imprimer."
            )
            return
        self._print_paths(list(self._selection))

    def _print_paths(self, paths: List[str]):
        """Imprime des documents, à la suite, en un seul travail."""
        if not paths:
            return
        if not printing.printers_available():
            QMessageBox.warning(
                self, "Aucune imprimante",
                "Aucune imprimante n'est installée sur ce poste.\n\n"
                "Ajoutez-en une dans les paramètres Windows, ou utilisez "
                "« Microsoft Print to PDF » pour produire un fichier."
            )
            return

        items = self._prepare(paths, in_place=False)
        if not items:
            return
        title = (os.path.basename(paths[0]) if len(paths) == 1
                 else f"{len(paths)} documents")
        printed, failed = printing.print_files(self, items, title=title)

        if failed:
            QMessageBox.warning(
                self, "Documents ignorés",
                "Ces documents n'ont pas pu être lus (illisibles ou protégés "
                "par un mot de passe) :\n\n" + "\n".join(failed)
            )
        self.statusBar().showMessage(
            f"{printed} page(s) envoyée(s) à l'impression." if printed
            else "Impression annulée."
        )

    # --------------------------------------------------------- Recherche --
    def search_selection(self):
        query = self.search_edit.text().strip()
        if not query:
            return
        if not self._selection:
            QMessageBox.information(
                self, "Aucune sélection",
                "Sélectionnez d'abord les documents où chercher."
            )
            return
        results = []
        for p in self._selection:
            r = pdf_ops.search_in_file(p, query)
            r["path"] = p
            results.append(r)
        dlg = SearchResultsDialog(results, query, self.open_viewer, self)
        dlg.exec()

    # ------------------------------------------------------------ Fusion --
    def merge_selection(self):
        if len(self._selection) < 2:
            QMessageBox.information(
                self, "Fusion",
                "Sélectionnez au moins DEUX documents (dans l'ordre voulu) à fusionner."
            )
            return
        items = self._prepare(list(self._selection), in_place=False)
        locked = [os.path.basename(item["path"]) for item in items
                  if item["password"] is None]
        if locked:
            dialogs.warn(self, "Fusion", "Sans leur mot de passe, ces documents ne "
                         "peuvent pas être fusionnés :\n\n" + "\n".join(locked))
        if locked or not items:
            return
        out_path, _filter = QFileDialog.getSaveFileName(
            self, "Enregistrer le document fusionné",
            files.free_name(files.with_suffix(items[0]["path"], "_fusion")),
            "Fichiers PDF (*.pdf)")
        if not out_path:
            return
        if not out_path.lower().endswith(".pdf"):
            out_path += ".pdf"
        out_path = norm_path(out_path)

        outcome = tasks.run(self, "Fusion en cours", "merge",
                            [{"path": out_path, "out": out_path, "sources": items}])
        if outcome.cancelled:
            self.statusBar().showMessage("Fusion annulée.")
            return
        result = outcome.results[0]
        if result["status"] != "done":
            dialogs.fail(self, "Fusion", f"Échec de la fusion :\n{result['error']}")
            return
        self.clear_selection()
        self._show_result(out_path)

        text = f"« {os.path.basename(out_path)} » réunit {len(items)} documents."
        if any(item["password"] for item in items):
            text += ("\n\nIl n'est pas protégé par un mot de passe, contrairement "
                     "à certains documents d'origine.")
        sources = [item["path"] for item in items if item["path"] != out_path]
        if dialogs.choose(
                self, "Fusion terminée", text + "\n\nQue faire des documents d'origine ?",
                "Les garder", "Les mettre à la corbeille",
                icon=QMessageBox.Information, cancel="") == "Les mettre à la corbeille":
            self._recycle(sources)
