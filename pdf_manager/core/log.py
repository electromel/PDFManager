"""
log.py
======
Journal de l'application : `%LOCALAPPDATA%\\PDFManager\\journal.log`.

L'exécutable n'a pas de console : sans trace écrite, une erreur chez
l'utilisateur ne laisse rien à examiner. Le journal reste sur le poste, ne
contient que des erreurs et des noms de fichiers, jamais de contenu de
document, et se limite à deux fichiers de 500 Ko.
"""

from __future__ import annotations

import faulthandler
import logging
import logging.handlers
import os
import platform

from .. import __version__
from . import files

logger = logging.getLogger("pdf_manager")


def path() -> str:
    return os.path.join(files.data_folder(), "journal.log")


def start() -> None:
    """Ouvre le journal et y consigne un éventuel plantage précédent."""
    try:
        handler = logging.handlers.RotatingFileHandler(
            path(), maxBytes=500_000, backupCount=1, encoding="utf-8")
    except OSError:
        return                           # dossier inaccessible : sans journal
    handler.setFormatter(logging.Formatter(
        "%(asctime)s %(levelname)s %(module)s : %(message)s", "%d.%m.%Y %H:%M:%S"))
    logger.addHandler(handler)
    logger.setLevel(logging.INFO)
    _watch_crashes()
    logger.info("Démarrage, version %s, %s", __version__, platform.platform())


def _crash_file() -> str:
    return os.path.join(files.data_folder(), "plantage.log")


def _watch_crashes() -> None:
    """Un plantage du code natif (Qt, MuPDF) ne passe pas par Python : sa trace
    va dans un fichier à part, recopié dans le journal au démarrage suivant."""
    try:
        with open(_crash_file(), encoding="utf-8", errors="replace") as f:
            trace = f.read().strip()
        if trace:
            logger.error("La session précédente s'est arrêtée brutalement :\n%s", trace)
    except OSError:
        pass                             # aucune trace : cas normal
    try:
        # Gardé ouvert jusqu'à la fin du processus : c'est là que la trace ira.
        faulthandler.enable(open(_crash_file(), "w", encoding="utf-8"))
    except OSError:
        pass


def stop() -> None:
    """Fin normale : une exception native rattrapée par Windows a pu laisser une
    trace, qui ne doit pas passer pour un plantage."""
    faulthandler.disable()
    try:
        open(_crash_file(), "w").close()
    except OSError:
        pass
