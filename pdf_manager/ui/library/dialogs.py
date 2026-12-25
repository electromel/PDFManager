"""
dialogs.py
==========
Résultats d'une recherche, réglages et compte rendu d'une optimisation, à propos.
"""

from __future__ import annotations

import math
import os
import platform
from typing import List, Optional

import pymupdf
from PySide6.QtCore import Qt, QUrl, Signal, qVersion
from PySide6.QtGui import QColor, QDesktopServices
from PySide6.QtWidgets import (
    QCheckBox, QComboBox, QDialog, QGridLayout, QGroupBox, QHBoxLayout,
    QHeaderView, QLabel, QMessageBox, QPushButton, QRadioButton, QTreeWidget,
    QTreeWidgetItem, QVBoxLayout, QWidget,
)

from ... import BUILD_DATE, __version__
from ...core import log, optimize
from .. import dialogs, theme


def _note(text: str, style: str) -> QLabel:
    label = QLabel(text)
    label.setWordWrap(True)
    label.setStyleSheet(style)
    return label


def _button_row(*buttons: QPushButton) -> QHBoxLayout:
    row = QHBoxLayout()
    row.addStretch(1)
    for button in buttons:
        row.addWidget(button)
    return row


class SearchResultsDialog(QDialog):
    """Pages où le texte a été trouvé, par document. La fenêtre peut rester ouverte
    pendant que l'on va de l'une à l'autre."""

    opened = Signal(str, int)            # document, page à montrer

    def __init__(self, results: List[dict], query: str, parent: Optional[QWidget] = None):
        super().__init__(parent)
        self.setAttribute(Qt.WA_DeleteOnClose)
        self.setWindowTitle(f"Résultats pour « {query} »")
        self.resize(660, 460)
        self.tree = QTreeWidget()
        self.tree.setHeaderHidden(True)
        self.tree.setExpandsOnDoubleClick(False)
        self.tree.itemActivated.connect(lambda item: self.opened.emit(
            item.data(0, Qt.UserRole), item.data(0, Qt.UserRole + 1)))
        hits = [self._add(result) for result in results]
        close = QPushButton("Fermer")
        close.clicked.connect(self.close)
        column = QVBoxLayout(self)
        column.addWidget(QLabel(
            f"{sum(hits)} page(s) dans {sum(map(bool, hits))} document(s). Double-clic ou "
            "Entrée : aller à la page." if any(hits) else "Aucune correspondance."))
        column.addWidget(self.tree)
        column.addLayout(_button_row(close))

    def _add(self, result: dict) -> int:
        """Une ligne pour le document et une par page. Renvoie le nombre de pages."""
        hits = result.get("hits", [])
        if hits:
            state = f"{len(hits)} page(s)"
        elif result["status"] != "done":
            state = result["error"]
        elif result["has_text"]:
            state = "aucune correspondance"
        else:
            state = "pas de texte (document scanné ? lancez l'OCR)"
        item = self._line(self.tree, f"{os.path.basename(result['path'])}  —  {state}",
                          result["path"], hits[0]["page"] if hits else 0)
        if not hits:
            item.setForeground(0, QColor(theme.INK_FAINT))
        for hit in hits:
            times = f" ({hit['count']} fois)" if hit["count"] > 1 else ""
            self._line(item, f"Page {hit['page'] + 1}{times} :  {hit['extract']}",
                       result["path"], hit["page"])
        item.setExpanded(True)
        return len(hits)

    @staticmethod
    def _line(parent, text: str, path: str, page: int) -> QTreeWidgetItem:
        line = QTreeWidgetItem(parent, [text])
        line.setToolTip(0, text)
        line.setData(0, Qt.UserRole, path)
        line.setData(0, Qt.UserRole + 1, page)
        return line


class OptimizeDialog(QDialog):
    """Réglages d'une optimisation."""

    def __init__(self, count: int, parent: Optional[QWidget] = None):
        super().__init__(parent)
        self.setWindowTitle("Optimiser les PDF")
        # Bornée : sans maximum, les explications s'étalent sur une seule ligne et
        # la boîte devient plus large que l'écran.
        self.setMinimumWidth(620)
        self.setMaximumWidth(760)
        self._column = QVBoxLayout(self)
        self._column.setSpacing(12)
        self._column.addWidget(_note(
            f"{count} document(s) sélectionné(s). Chaque document est contrôlé, "
            "réparé si nécessaire, nettoyé puis compressé.",
            f"color:{theme.INK_SOFT};"))

        self.deep_box = QCheckBox("Contrôle approfondi (plus lent)")
        self.deep_box.setToolTip("Rend chaque page en miniature pour détecter les pages "
                                 "dont le contenu est corrompu.")
        self.repair_box = QCheckBox("Réparer les documents endommagés")
        self.repair_box.setChecked(True)
        self._add_group("Contrôle", 2, self.deep_box, self.repair_box)

        self._cleaning = {}
        for key, label, hint, default in optimize.CLEAN_OPTIONS:
            box = self._cleaning[key] = QCheckBox(label)
            box.setToolTip(hint)
            box.setChecked(default)
        self._add_group("Nettoyage", 3, *self._cleaning.values())

        self.level_box = QComboBox()
        for level, label in optimize.COMPRESS_LABELS.items():
            self.level_box.addItem(label, level)
        self.level_box.setCurrentIndex(self.level_box.findData("standard"))
        self._add_group("Compression", 1, self.level_box, _note(
            "Les deux derniers niveaux ré-échantillonnent les images : le texte reste "
            "intact, les photos et les scans perdent en finesse. S'il n'y a rien à "
            "réparer ni à retirer et rien à gagner, l'original est conservé.",
            f"color:{theme.INK_FAINT};font-size:12px;"))

        self.replace_radio = QRadioButton("Remplacer les fichiers d'origine")
        self.replace_radio.setChecked(True)
        self.copy_radio = QRadioButton(
            f"Créer une copie suffixée « {optimize.COPY_SUFFIX} »")
        self._add_group("Résultat", 2, self.replace_radio, self.copy_radio)

        cancel, accept = QPushButton("Annuler"), QPushButton("Optimiser")
        cancel.clicked.connect(self.reject)
        accept.clicked.connect(self.accept)
        accept.setDefault(True)
        self._column.addLayout(_button_row(cancel, accept))
        # Sans ce minimum, Qt rogne les cases plutôt que d'agrandir la boîte.
        self.setMinimumHeight(self._column.heightForWidth(self.minimumWidth()))

    def _add_group(self, title: str, columns: int, *widgets: QWidget):
        group = QGroupBox(title)
        grid = QGridLayout(group)
        grid.setHorizontalSpacing(18)
        rows = math.ceil(len(widgets) / columns)
        for index, widget in enumerate(widgets):
            grid.addWidget(widget, index % rows, index // rows)
        self._column.addWidget(group)

    def in_place(self) -> bool:
        return self.replace_radio.isChecked()

    def options(self) -> dict:
        """Réglages, tels que les attend `optimize_file`."""
        return {"deep_check": self.deep_box.isChecked(),
                "repair": self.repair_box.isChecked(),
                "clean": {key: box.isChecked() for key, box in self._cleaning.items()},
                "compress": self.level_box.currentData()}


class OptimizeReportDialog(QDialog):
    """Compte rendu : une ligne par document, à déplier pour les détails."""

    #: Marque en tête de ligne, et état en toutes lettres.
    STATUS = {"done": ("✓", "Terminé"), "unchanged": ("=", "Inchangé"),
              "failed": ("✕", "Échec"), "cancelled": ("⊘", "Annulé")}

    def __init__(self, results: List[dict], parent: Optional[QWidget] = None):
        super().__init__(parent)
        self.setWindowTitle("Rapport d'optimisation")
        self.resize(860, 500)
        column = QVBoxLayout(self)
        column.addWidget(_note(self._headline(results), "font-weight:600;font-size:14px;"))
        if any(result["status"] != "done" for result in results):
            column.addWidget(_note(
                "Dépliez une ligne pour savoir jusqu'où le traitement est allé et "
                "pourquoi il s'est arrêté là.",
                f"color:{theme.INK_FAINT};font-size:12px;"))
        self.tree = QTreeWidget()
        self.tree.setHeaderLabels(["Document", "Avant", "Après", "Gain"])
        self.tree.setAlternatingRowColors(True)
        self.tree.header().setSectionResizeMode(QHeaderView.ResizeToContents)
        self.tree.header().setSectionResizeMode(0, QHeaderView.Stretch)
        for result in results:
            self._add(result)
        column.addWidget(self.tree)
        close = QPushButton("Fermer")
        close.clicked.connect(self.accept)
        column.addLayout(_button_row(close))

    @staticmethod
    def _headline(results: List[dict]) -> str:
        """Le bilan, en une ligne."""
        def total(key: str, status: str = "done") -> int:
            return sum(result[key] for result in results if result["status"] == status)
        counts = {status: sum(result["status"] == status for result in results)
                  for status in OptimizeReportDialog.STATUS}
        parts = []
        if counts["done"]:
            sizes = {"size_before": total("size_before"), "size_after": total("size_after")}
            gain = optimize.gain_percent(sizes)
            parts += [f"{counts['done']} optimisé(s) : "
                      f"{optimize.human_size(sizes['size_before'])} → "
                      f"{optimize.human_size(sizes['size_after'])}, {abs(gain)} % de "
                      f"{'moins' if gain >= 0 else 'plus'}"]
            improvements = sum(map(optimize.improvement_count, results))
            if improvements:
                parts.append(f"{improvements} amélioration(s) appliquée(s)")
        parts += [f"{counts[status]} {label}" for status, label in (
            ("unchanged", "inchangé(s)"), ("failed", "en échec"),
            ("cancelled", "annulé(s)")) if counts[status]]
        return " · ".join(parts) or "Aucun document traité."

    def _add(self, result: dict):
        """Une ligne pour le document et, dessous, dans l'ordre : le verdict, ses
        raisons, les étapes, les constats du contrôle, ce qui a été fait."""
        status = result["status"]
        mark, label = self.STATUS[status]
        finished = status in ("done", "unchanged")
        # Après un échec, la copie n'existe pas : c'est la source qu'on nomme.
        path = result["out_path"] if finished else result["path"]
        columns = [f"{mark}  {os.path.basename(path)}"] + (
            [optimize.human_size(result["size_before"]),
             optimize.human_size(result["size_after"]),
             f"{optimize.gain_percent(result)} %"] if finished else ["—", "—", label])
        item = QTreeWidgetItem(self.tree, columns)
        self._line(item, result["summary"])
        for note in result["notes"]:
            self._line(item, f"   {note}")
        if result["steps"]:
            steps = self._line(item, optimize.steps_headline(result))
            steps.setToolTip(0, optimize.steps_text(result))
            for step, state in result["steps"]:
                self._line(steps, f"{step} — {state}")
            steps.setExpanded(status == "failed")
        for issue in (result["report"] or {}).get("issues", []):
            self._line(item, f"⚠  {issue}")
        if status == "done":
            self._add_improvements(item, result)
        # Déplié d'emblée quand il y a quelque chose à expliquer.
        item.setExpanded(status != "done" or result["repaired"])

    def _add_improvements(self, item: QTreeWidgetItem, result: dict):
        """Ce qui a été fait ; les données retirées sont regroupées."""
        if not result["actions"]:
            return
        group = self._line(item, f"Améliorations : {len(result['actions'])}")
        for action in result["actions"]:
            if action not in result["cleaned"]:
                self._line(group, f"·  {action}")
        if result["cleaned"]:
            removed = self._line(group, f"Éléments retirés : {len(result['cleaned'])}")
            for line in result["cleaned"]:
                self._line(removed, f"·  {line}")
            removed.setExpanded(True)
        group.setExpanded(True)

    @staticmethod
    def _line(parent: QTreeWidgetItem, text: str) -> QTreeWidgetItem:
        """Une ligne d'arbre tronque au lieu de revenir à la ligne : l'infobulle
        garde le texte entier."""
        line = QTreeWidgetItem(parent, [text])
        line.setToolTip(0, text.strip())
        return line


def show_about(parent: QWidget) -> None:
    """Version, confidentialité, composants et leurs licences, accès au journal."""
    built = f"\nCompilé le {BUILD_DATE}" if BUILD_DATE else ""
    choice = dialogs.choose(
        parent, "À propos",
        f"PDF Manager {__version__}{built}\n\n"
        "Vos documents restent sur cet ordinateur. L'application ne se connecte à "
        "Internet que pour télécharger un modèle de langue, quand l'OCR rencontre une "
        "langue nouvelle. Tant qu'un document modifié n'est pas enregistré, elle en "
        "garde une copie de secours dans son dossier de données.\n\n"
        f"Elle s'appuie sur Qt et PySide6 {qVersion()} (LGPL 3), MuPDF et PyMuPDF "
        f"{pymupdf.VersionBind} (AGPL 3 ou licence commerciale Artifex), Tesseract et "
        "langdetect (Apache 2.0) et Python "
        f"{platform.python_version()} (PSF).",
        "Fermer", "Ouvrir le journal", icon=QMessageBox.Information, cancel="")
    if choice == "Ouvrir le journal" \
            and not QDesktopServices.openUrl(QUrl.fromLocalFile(log.path())):
        dialogs.warn(parent, "Journal", f"Le journal n'a pas pu être ouvert :\n{log.path()}")
