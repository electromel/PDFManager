"""
files.py
========
Écriture sûre des fichiers de l'utilisateur.

Un fichier n'est jamais modifié sur place : le nouveau contenu est écrit à
côté, puis prend la place de l'ancien d'un seul coup. Une panne ou un verrou
laisse donc toujours un fichier complet, l'ancien ou le nouveau.
"""

from __future__ import annotations

import glob
import hashlib
import msvcrt
import os
import re
import sys
import tempfile
import time
from typing import IO, Callable, Optional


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


def sweep(path: str) -> None:
    """Efface les temporaires qu'un traitement interrompu a laissés à côté."""
    folder, name = os.path.split(os.path.abspath(path))
    for leftover in glob.glob(os.path.join(glob.escape(folder),
                                           f"~{glob.escape(name)}.*.tmp")):
        discard(leftover)


def _insist(action: Callable[[], None], path: str, attempts: int = 6,
            delay: float = 0.3) -> None:
    """Exécute `action` sur ce fichier, en réessayant : un antivirus ou OneDrive tient
    parfois un fichier une fraction de seconde. Lève `FileLocked`."""
    for attempt in range(attempts):
        try:
            action()
            return
        except PermissionError as error:
            if attempt + 1 == attempts:
                raise FileLocked(path) from error
            time.sleep(delay)


def replace(src: str, dst: str) -> None:
    """Met `src` à la place de `dst`. Lève `FileLocked`."""
    _insist(lambda: os.replace(src, dst), dst)


def erase(path: str) -> None:
    """Supprime un fichier. Lève `FileLocked`."""
    _insist(lambda: os.remove(path), path)


def lock(path: str) -> IO:
    """Réserve ce fichier à ce processus, tant qu'il reste ouvert. Lève `OSError` si un
    autre le tient. Windows lève le verrou peu après la fin du processus, même s'il
    s'arrête brutalement."""
    held = open(path, "ab")
    try:
        msvcrt.locking(held.fileno(), msvcrt.LK_NBLCK, 1)
    except OSError:
        held.close()
        raise
    return held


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


def digest(path: str) -> bytes:
    """Empreinte du contenu d'un fichier : deux contenus différents n'ont jamais la
    même. Vide si le fichier est illisible."""
    try:
        with open(path, "rb") as f:
            return hashlib.blake2b(f.read()).digest()
    except OSError:
        return b""


# --------------------------------------------------------------------------- #
#  Noms et emplacements
# --------------------------------------------------------------------------- #
def app_folder() -> str:
    """Dossier livré avec l'application : icône, moteur OCR, modèles de langue."""
    if getattr(sys, "frozen", False):
        return getattr(sys, "_MEIPASS", os.path.dirname(sys.executable))
    package = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
    return os.path.dirname(package)


def canonical(path: str) -> str:
    """Chemin absolu, avec les séparateurs de Windows : un même fichier arrive
    tantôt sous la forme « C:/dossier/a.pdf », tantôt « C:\\dossier\\a.pdf »."""
    return os.path.normpath(os.path.abspath(path))


def data_folder() -> str:
    """Dossier de données de l'application, créé au besoin."""
    base = os.environ.get("LOCALAPPDATA") or os.path.expanduser("~")
    folder = os.path.join(base, "PDFManager")
    os.makedirs(folder, exist_ok=True)
    return folder


def with_suffix(path: str, suffix: str) -> str:
    """« contrat.pdf » et « _ocr » donnent « contrat_ocr.pdf »."""
    base, extension = os.path.splitext(path)
    return f"{base}{suffix}{extension or '.pdf'}"


def free_name(path: str) -> str:
    """Ce chemin s'il est libre, sinon « contrat (2).pdf », etc. : une copie
    n'écrase jamais un fichier existant."""
    base, extension = os.path.splitext(path)
    number = 2
    while os.path.exists(path):
        path, number = f"{base} ({number}){extension}", number + 1
    return path


def name_problem(name: str) -> Optional[str]:
    """Ce qui empêche Windows d'accepter ce nom de fichier, ou None."""
    if re.search(r'[<>:"/\\|?*\x00-\x1f]', name):
        return 'Un nom de fichier ne peut pas contenir < > : " / \\ | ? *'
    if re.fullmatch(r"(?i)(con|prn|aux|nul|com\d|lpt\d)(\..*)?", name):
        return f"« {name} » est un nom réservé par Windows."
    if name != name.strip() or name.endswith("."):
        return "Un nom de fichier ne peut pas finir par un point ou une espace."
    return None
