"""
dialogs.py
==========
Boîtes de dialogue communes : questions aux réponses explicites, erreurs
consignées dans le journal, menus contextuels, choix d'un fichier, mot de passe.
"""

from __future__ import annotations

import os
from typing import Optional, Tuple

import pymupdf
from PySide6.QtWidgets import (
    QFileDialog, QInputDialog, QLineEdit, QMenu, QMessageBox, QWidget,
)

from ..core import document
from ..core.log import logger
from . import icons


def inform(parent: Optional[QWidget], title: str, text: str) -> None:
    QMessageBox.information(parent, title, text)


def warn(parent: Optional[QWidget], title: str, text: str) -> None:
    QMessageBox.warning(parent, title, text)


def fail(parent: Optional[QWidget], title: str, text: str,
         error: Optional[BaseException] = None) -> None:
    """Annonce un échec ; `error`, s'il est donné, va dans le journal."""
    logger.error("%s : %s", title, text.replace("\n", " "), exc_info=error)
    QMessageBox.critical(parent, title, text)


def choose(parent: Optional[QWidget], title: str, text: str, *choices: str,
           icon=QMessageBox.Question, cancel: str = "Annuler") -> Optional[str]:
    """Question dont chaque bouton dit ce qu'il fait. Le premier choix est celui
    par défaut. Renvoie le libellé choisi, ou None si l'utilisateur renonce.
    Avec `cancel` vide, il n'y a pas de bouton pour renoncer."""
    box = QMessageBox(icon, title, text, QMessageBox.NoButton, parent)
    buttons = [box.addButton(label, QMessageBox.AcceptRole) for label in choices]
    box.setDefaultButton(buttons[0])
    box.setEscapeButton(box.addButton(cancel, QMessageBox.RejectRole) if cancel
                        else buttons[0])
    box.exec()
    clicked = box.clickedButton()
    return next((label for label, button in zip(choices, buttons)
                 if button is clicked), None)


def popup(parent: QWidget, position, entries) -> None:
    """Menu contextuel. Une entrée est un triplet (libellé, icône, action), None
    une séparation ; sans action, l'entrée est grisée."""
    menu, slots = QMenu(parent), {}
    for entry in entries:
        if entry is None:
            menu.addSeparator()
            continue
        label, icon, slot = entry
        action = menu.addAction(icons.icon(icon), label)
        action.setEnabled(slot is not None)
        slots[action] = slot
    chosen = menu.exec(position)
    menu.deleteLater()
    if chosen in slots:
        slots[chosen]()


def ask_save_path(parent: Optional[QWidget], title: str, proposed: str) -> str:
    """Fichier PDF où enregistrer. Vide si l'utilisateur renonce."""
    path, _filter = QFileDialog.getSaveFileName(
        parent, title, proposed, "Fichiers PDF (*.pdf)")
    return path + ".pdf" if path and not path.lower().endswith(".pdf") else path


def ask_password(parent: Optional[QWidget], path: str, data: Optional[bytes] = None
                 ) -> Optional[str]:
    """Mot de passe d'un document protégé, vérifié. None si l'utilisateur
    renonce ou se trompe trois fois. `data` : son contenu, s'il n'est pas à lire dans
    le fichier."""
    message = f"« {os.path.basename(path)} » est protégé.\nMot de passe :"
    for _attempt in range(3):
        password, accepted = QInputDialog.getText(
            parent, "Document protégé", message, QLineEdit.Password)
        if not accepted:
            break
        with pymupdf.open(path, data) as doc:
            if doc.authenticate(password):
                return password
        message = "Mot de passe incorrect. Nouvel essai :"
    return None


def open_document(parent: Optional[QWidget], path: str, data: Optional[bytes] = None
                  ) -> Tuple["pymupdf.Document", str]:
    """Ouvre un PDF, en demandant son mot de passe au besoin. Renvoie aussi ce
    mot de passe. Lève `PasswordError` s'il n'a pas été donné. `data` : comme pour
    `ask_password`."""
    if data is None:
        with open(path, "rb") as f:
            data = f.read()
    try:
        return document.open_bytes(data), ""
    except document.PasswordError:
        password = ask_password(parent, path, data)
        if password is None:
            raise
        return document.open_bytes(data, password), password
