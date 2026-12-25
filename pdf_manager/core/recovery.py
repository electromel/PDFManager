"""
recovery.py
===========
Copies de secours : ce qui n'est pas enregistré survit à un plantage ou à une coupure
de courant.

Un document modifié a sa copie dans le dossier de données, effacée dès qu'il est
enregistré ou refermé. Une copie dont l'application ne tourne plus est donc un travail
interrompu, à proposer au démarrage suivant.

Chaque application range ses copies dans un dossier à elle, verrouillé tant qu'elle
tourne. Une copie est un PDF ordinaire, protégé comme l'original, suivi d'une ligne
qui dit de quel fichier il vient.
"""

from __future__ import annotations

import glob
import json
import os
import shutil
import uuid
from concurrent.futures import Future, ThreadPoolExecutor
from typing import IO, Dict, List, Optional

import pymupdf

from . import document, files
from .log import logger

_FOLDER = "recuperation-"                # suivi d'un nom unique, dans les données
_ORIGIN = b"\n%"                         # sépare le document de son origine
_held: Dict[str, IO] = {}                # dossiers de cette application, et leur verrou
# Le disque prend son temps : un fil à part écrit et efface, dans l'ordre demandé.
_disk = ThreadPoolExecutor(1)


class Backup:
    """Copie de secours d'un document ouvert."""

    def __init__(self, file: str = "", path: str = "", content: bytes = b"",
                 time: float = 0.0):
        self._file = file                # vide tant qu'il n'y a rien à garder
        self._writing: Optional[Future] = None
        # D'une copie retrouvée : son fichier d'origine, l'empreinte de ce qu'il
        # contenait, et quand elle a été écrite.
        self.path, self.content, self.time = path, content, time

    def read(self) -> bytes:
        """Le document, tel qu'il était."""
        with open(self._file, "rb") as f:
            return f.read().rpartition(_ORIGIN)[0]

    def write(self, doc: "pymupdf.Document", path: str, content: bytes) -> bool:
        """Garde l'état de `doc`, parti du fichier `path` qui avait ce contenu. Renvoie
        False si la copie précédente s'écrit encore : c'est à refaire plus tard."""
        if self._writing and not self._writing.done():
            return False
        draft = ""
        try:
            self._file = self._file or os.path.join(_home(), f"{uuid.uuid4().hex}.pdf")
            draft = self._file + ".tmp"
            document.save_snapshot(doc, draft)
        except Exception as error:       # disque plein, dossier inaccessible
            logger.warning("Copie de secours impossible : %s", error)
            files.discard(draft)
            return True
        self._writing = _disk.submit(_store, draft, self._file,
                                     json.dumps([path, content.hex()]).encode("ascii"))
        return True

    def discard(self) -> None:
        """Plus rien à retrouver : le document est enregistré, ou refermé."""
        if self._file:
            _disk.submit(_erase, self._file)
            self._file = ""


def _store(draft: str, file: str, origin: bytes) -> None:
    """Met un brouillon à l'abri d'une coupure, puis à la place de la copie d'avant."""
    try:
        with open(draft, "ab") as f:
            f.write(_ORIGIN + origin)
            f.flush()
            os.fsync(f.fileno())
        files.replace(draft, file)
    except OSError as error:
        logger.warning("Copie de secours impossible : %s", error)
        files.discard(draft)


def _erase(file: str) -> None:
    try:
        files.erase(file)
    except FileNotFoundError:
        pass                             # elle n'avait pas pu être écrite
    except OSError as error:
        logger.warning("Copie de secours non effacée : %s", error)


# --------------------------------------------------------------------------- #
#  D'une application à la suivante
# --------------------------------------------------------------------------- #
def _in(folder: str, pattern: str) -> List[str]:
    return glob.glob(os.path.join(glob.escape(folder), pattern))


def _hold(folder: str) -> None:
    """Prend ce dossier. Lève `OSError` si une autre application s'en sert."""
    _held[folder] = files.lock(os.path.join(folder, "verrou"))


def _home() -> str:
    """Dossier où cette application range ses copies."""
    if not _held:
        folder = os.path.join(files.data_folder(), _FOLDER + uuid.uuid4().hex)
        os.mkdir(folder)
        _hold(folder)
    return next(iter(_held))


def abandoned() -> List[Backup]:
    """Copies laissées par un arrêt brutal, de la plus ancienne à la plus récente. Elles
    reviennent à cette application. Celles d'une autre, encore ouverte, n'en font pas
    partie."""
    found = []
    try:
        folders = _in(files.data_folder(), _FOLDER + "*")
    except OSError:
        return []                        # dossier de données inaccessible
    for folder in folders:
        try:
            _hold(folder)
        except OSError:
            continue
        for draft in _in(folder, "*.tmp"):
            files.discard(draft)
        found += filter(None, map(_identify, _in(folder, "*.pdf")))
    return sorted(found, key=lambda backup: backup.time)


def _identify(file: str) -> Optional[Backup]:
    """La copie que contient ce fichier. Abîmée, elle est effacée."""
    try:
        with open(file, "rb") as f:
            path, content = json.loads(f.read().rpartition(_ORIGIN)[2])
        backup = Backup(file, path, bytes.fromhex(content), os.path.getmtime(file))
        logger.info("Travail non enregistré retrouvé : %s", path)
        return backup
    except (ValueError, TypeError) as error:
        logger.warning("Copie de secours abîmée, effacée : %s", error)
        files.discard(file)
    except Exception as error:           # à revoir au prochain démarrage
        logger.warning("Copie de secours illisible : %s", error)
    return None


def release() -> None:
    """Fin de l'application : ne laisse que ce qui reste à retrouver."""
    _disk.submit(int).result()           # tout ce qui était demandé est fait
    for folder, lock in _held.items():
        lock.close()
        if not _in(folder, "*.pdf"):
            shutil.rmtree(folder, ignore_errors=True)
    _held.clear()
