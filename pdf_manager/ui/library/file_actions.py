"""
file_actions.py
===============
Actions sur les fichiers de la liste : retirer, mettre à la corbeille, renommer.
L'onglet d'un document ouvert suit le sort de son fichier.
"""

from __future__ import annotations

import os
from typing import List, Optional

from PySide6.QtCore import QFile, QObject, Signal
from PySide6.QtWidgets import QInputDialog, QWidget

from ...core import files
from .. import dialogs
from .gallery import Gallery
from .tabs import ViewerTabs


class FileActions(QObject):
    message = Signal(str)                # pour la barre d'état

    def __init__(self, window: QWidget, gallery: Gallery, tabs: ViewerTabs):
        super().__init__(window)
        self._window, self._gallery, self._tabs = window, gallery, tabs

    def remove(self, paths: List[str]):
        """Retire des documents de la liste, ou les met à la corbeille, au choix."""
        if not paths:
            return
        names = "\n".join(os.path.basename(path) for path in paths[:10])
        if len(paths) > 10:
            names += f"\n… et {len(paths) - 10} autres"
        choice = dialogs.choose(
            self._window, "Retirer des documents",
            f"{names}\n\nQue souhaitez-vous faire ?",
            "Retirer de la liste", "Mettre à la corbeille")
        if choice == "Retirer de la liste":
            for path in paths:
                if self._tabs.close_path(path):      # sinon : travail à garder
                    self._gallery.remove(path)
        elif choice == "Mettre à la corbeille":
            self.recycle(paths)

    def recycle(self, paths: List[str]):
        """Met des fichiers à la corbeille de Windows. Un fichier qui n'a pas pu y
        aller reste dans la liste."""
        stuck = []
        for path in paths:
            if not self._tabs.close_path(path):
                continue
            if QFile.moveToTrash(path) or not os.path.exists(path):
                self._gallery.remove(path)
            else:
                stuck.append(os.path.basename(path))
        if stuck:
            dialogs.warn(
                self._window, "Suppression incomplète",
                "Ces fichiers n'ont pas pu être mis à la corbeille (ouverts dans un "
                "autre programme, ou sur un disque sans corbeille). Ils restent en "
                "place :\n\n" + "\n".join(stuck))

    def rename(self, paths: List[str]):
        """Renomme un document ; s'il y en a plusieurs, il n'y a rien à faire."""
        new_path = self._ask_name(paths[0]) if len(paths) == 1 else None
        if not new_path:
            return
        path = paths[0]
        try:
            os.rename(path, new_path)
        except OSError as error:
            dialogs.fail(self._window, "Renommer",
                         f"« {os.path.basename(path)} » n'a pas pu être renommé. Il est "
                         "peut-être ouvert dans un autre programme.", error)
            return
        panel = self._tabs.find(path)
        if panel:                            # l'onglet suit, travail compris
            panel.session.relocate(new_path)
        self._gallery.rename(path, new_path)
        self.message.emit(f"Renommé : {os.path.basename(new_path)}")

    def _ask_name(self, path: str) -> Optional[str]:
        """Nouveau chemin, ou None si l'utilisateur renonce ou si ce nom ne convient
        pas, ce qui lui est alors expliqué."""
        name = os.path.basename(path)
        stem, extension = os.path.splitext(name)
        new_name, accepted = QInputDialog.getText(
            self._window, "Renommer", "Nouveau nom du fichier :", text=stem)
        new_name = new_name.strip()
        if not accepted or not new_name:
            return None
        if not new_name.lower().endswith(".pdf"):
            new_name += extension
        if new_name == name:
            return None
        problem = files.name_problem(new_name)
        new_path = os.path.join(os.path.dirname(path), new_name)
        # Un simple changement de casse désigne le même fichier pour Windows.
        if not problem and os.path.exists(new_path) \
                and os.path.normcase(new_path) != os.path.normcase(path):
            problem = "Un fichier de ce nom existe déjà."
        if problem:
            dialogs.warn(self._window, "Renommer", problem)
            return None
        return new_path
