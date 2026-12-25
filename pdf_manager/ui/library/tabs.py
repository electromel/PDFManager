"""
tabs.py
=======
Documents ouverts, un par onglet, et la garde du travail non enregistré.
"""

from __future__ import annotations

import os
from typing import List, Optional

from PySide6.QtCore import Qt, Signal
from PySide6.QtWidgets import QMessageBox, QTabWidget

from ...core import files, recovery
from ...core.jobs import explain
from .. import dialogs
from ..viewer import ViewerWindow

UNSAVED = "Modifications non enregistrées"


class ViewerTabs(QTabWidget):
    activeChanged = Signal(str)          # document affiché ; vide s'il n'y en a plus
    fileWritten = Signal(str)            # enregistré, ou créé par une découpe
    emptied = Signal(str)                # dernier onglet fermé : son document

    def __init__(self):
        super().__init__()
        self.setTabsClosable(True)
        self.setMovable(True)
        self.setDocumentMode(True)
        self.tabCloseRequested.connect(lambda index: self.close_panel(self.widget(index)))
        self.currentChanged.connect(self._announce_active)
        self.tabBar().setContextMenuPolicy(Qt.CustomContextMenu)
        self.tabBar().customContextMenuRequested.connect(self._show_menu)
        self.hide()

    def panels(self) -> List[ViewerWindow]:
        return [self.widget(index) for index in range(self.count())]

    def find(self, path: str) -> Optional[ViewerWindow]:
        """Visionneuse de ce document, s'il est ouvert."""
        path = files.canonical(path)
        return next((panel for panel in self.panels()
                     if panel.session.path == path), None)

    # ----------------------------------------------------------- ouvrir --
    def open(self, path: str, backup: Optional[recovery.Backup] = None) -> bool:
        """Affiche un document, dans son onglet s'il en a déjà un. `backup` : le
        travail non enregistré à y reprendre. Renvoie False s'il n'a pas pu être
        ouvert."""
        panel = self.find(path)
        if panel is None:
            try:
                panel = ViewerWindow(path, backup)
            except Exception as error:
                kept = ("\n\nVotre travail est gardé : il vous sera proposé de nouveau "
                        "au prochain démarrage." if backup else "")
                dialogs.fail(self.window(), "Ouverture impossible",
                             f"« {os.path.basename(path)} » n'a pas pu être ouvert."
                             f"\n\n{explain(error)}{kept}", error)
                return False
            self.addTab(panel, "")
            self._refresh(panel)
            panel.session.stateChanged.connect(lambda: self._refresh(panel))
            panel.fileWritten.connect(self.fileWritten)
        self.setCurrentWidget(panel)
        return True

    def _refresh(self, panel: ViewerWindow):
        """Accorde l'onglet au nom et à l'état du document."""
        index = self.indexOf(panel)
        self.setTabText(index, panel.session.title)
        self.setTabToolTip(index, panel.session.path)

    def _announce_active(self, _index: int):
        panel = self.currentWidget()
        self.activeChanged.emit(panel.session.path if panel else "")
        if panel:
            panel.focus_pages()

    # ------------------------------------------------- enregistrer, fermer --
    def save(self):
        """Enregistre le document affiché."""
        if self.currentWidget():
            self.currentWidget().save()

    def save_as(self):
        if self.currentWidget():
            self.currentWidget().save_as()

    def _may_close(self, panel: ViewerWindow) -> bool:
        """Propose d'enregistrer un document modifié. Renvoie False si
        l'utilisateur renonce à le fermer."""
        if not panel.session.modified:
            return True
        self.setCurrentWidget(panel)
        choice = dialogs.choose(
            self.window(), UNSAVED,
            f"« {os.path.basename(panel.session.path)} » a été modifié.\n\n"
            "Enregistrer les modifications avant de fermer ?",
            "Enregistrer", "Ne pas enregistrer", icon=QMessageBox.Warning)
        if choice == "Enregistrer":
            return panel.save()
        return choice is not None

    def may_close_all(self) -> bool:
        return all(self._may_close(panel) for panel in self.panels())

    def close_panel(self, panel: ViewerWindow) -> bool:
        """Ferme un onglet. Renvoie False si l'utilisateur renonce."""
        if not self._may_close(panel):
            return False
        path = panel.session.path
        self.removeTab(self.indexOf(panel))
        panel.close()
        panel.deleteLater()
        if not self.count():
            self.hide()
            self.emptied.emit(path)
        return True

    def step(self, by: int):
        """Passe à l'onglet suivant ou précédent, en boucle."""
        if self.count():
            self.setCurrentIndex((self.currentIndex() + by) % self.count())

    def close_current(self):
        if self.currentWidget():
            self.close_panel(self.currentWidget())

    def close_path(self, path: str) -> bool:
        """Ferme ce document s'il est ouvert. Renvoie False si l'utilisateur
        renonce."""
        panel = self.find(path)
        return panel is None or self.close_panel(panel)

    def _show_menu(self, position):
        index = self.tabBar().tabAt(position)
        if index >= 0:
            panel = self.widget(index)
            dialogs.popup(self, self.tabBar().mapToGlobal(position), [
                ("Fermer le fichier courant", "", lambda: self.close_panel(panel)),
                ("Fermer tous les fichiers", "",
                 lambda: all(self.close_panel(each) for each in self.panels()))])
