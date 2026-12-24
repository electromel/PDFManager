"""
dialogs.py
==========
Boîtes de dialogue communes : questions aux réponses explicites, erreurs
consignées dans le journal, mot de passe d'un document protégé.
"""

from __future__ import annotations

import os
from typing import Optional, Tuple

import fitz
from PySide6.QtWidgets import QInputDialog, QLineEdit, QMessageBox, QWidget

from . import document
from .log import logger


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


def ask_password(parent: Optional[QWidget], path: str) -> Optional[str]:
    """Mot de passe d'un document protégé, vérifié. None si l'utilisateur
    renonce ou se trompe trois fois."""
    message = f"« {os.path.basename(path)} » est protégé.\nMot de passe :"
    for _attempt in range(3):
        password, accepted = QInputDialog.getText(
            parent, "Document protégé", message, QLineEdit.Password)
        if not accepted:
            break
        with fitz.open(path) as doc:
            if doc.authenticate(password):
                return password
        message = "Mot de passe incorrect. Nouvel essai :"
    return None


def open_document(parent: Optional[QWidget], path: str) -> Tuple["fitz.Document", str]:
    """Ouvre un PDF, en demandant son mot de passe au besoin. Renvoie aussi ce
    mot de passe. Lève `PasswordError` s'il n'a pas été donné."""
    try:
        return document.open_file(path), ""
    except document.PasswordError:
        password = ask_password(parent, path)
        if password is None:
            raise
        return document.open_file(path, password), password
