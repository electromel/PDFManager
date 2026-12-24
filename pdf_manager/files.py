"""
files.py
========
Écriture sûre des fichiers de l'utilisateur.

Un fichier n'est jamais modifié sur place : le nouveau contenu est écrit à
côté, puis prend la place de l'ancien d'un seul coup. Une panne ou un verrou
laisse donc toujours un fichier complet, l'ancien ou le nouveau.
"""

from __future__ import annotations

import os
import tempfile
import time


class FileLocked(OSError):
    """Le fichier est tenu par un autre programme (Acrobat, OneDrive…)."""

    def __init__(self, path: str):
        super().__init__(
            f"« {os.path.basename(path)} » est ouvert dans un autre programme "
            "(lecteur PDF, aperçu de l'explorateur, synchronisation OneDrive).")
        self.path = path


def discard(path: str) -> None:
    """Supprime un fichier temporaire, sans se plaindre s'il n'existe pas."""
    try:
        os.remove(path)
    except OSError:
        pass


def temporary_beside(path: str) -> str:
    """Nom d'un fichier temporaire neuf, dans le même dossier que `path` :
    seul un renommage à l'intérieur d'un même disque est instantané."""
    folder, name = os.path.split(os.path.abspath(path))
    handle, tmp = tempfile.mkstemp(prefix=f"~{name}.", suffix=".tmp", dir=folder)
    os.close(handle)
    return tmp


def replace(src: str, dst: str, attempts: int = 6, delay: float = 0.3) -> None:
    """Met `src` à la place de `dst`, en réessayant : un antivirus ou OneDrive
    tient parfois un fichier une fraction de seconde. Lève `FileLocked`."""
    for attempt in range(attempts):
        try:
            os.replace(src, dst)
            return
        except PermissionError as error:
            if attempt + 1 == attempts:
                raise FileLocked(dst) from error
            time.sleep(delay)


def write_bytes(path: str, data: bytes) -> None:
    """Écrit un fichier entier. En cas d'échec, l'ancien contenu est intact."""
    tmp = temporary_beside(path)
    try:
        with open(tmp, "wb") as f:
            f.write(data)
            f.flush()
            os.fsync(f.fileno())
        replace(tmp, path)
    finally:
        discard(tmp)
