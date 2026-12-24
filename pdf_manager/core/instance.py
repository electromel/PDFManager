"""
instance.py
===========
Une seule fenêtre pour tous les documents ouverts depuis l'explorateur.

La première application lancée tient un verrou. Les suivantes lui confient leurs
documents en déposant une demande dans un dossier qu'elle surveille ; si elle ne la
prend pas, elles les ouvrent elles-mêmes.
"""

from __future__ import annotations

import ctypes
import glob
import json
import msvcrt
import os
import time
from typing import List

from . import files

_lock = None                             # tenu jusqu'à la fin du processus


def mailbox() -> str:
    """Dossier des demandes."""
    folder = os.path.join(files.data_folder(), "demandes")
    os.makedirs(folder, exist_ok=True)
    return folder


def _requests() -> List[str]:
    return glob.glob(os.path.join(glob.escape(mailbox()), "*.json"))


def claim() -> bool:
    """Devient la première application, s'il n'y en a pas déjà une. Windows lève le
    verrou peu après la fin du processus, même s'il s'arrête brutalement."""
    global _lock
    if _lock is None:
        try:
            lock = open(os.path.join(files.data_folder(), "fenetre.lock"), "ab")
            msvcrt.locking(lock.fileno(), msvcrt.LK_NBLCK, 1)
        except OSError:
            return False
        _lock = lock
        for abandoned in _requests():
            files.discard(abandoned)
    return True


def release() -> None:
    """Laisse la place : plus aucune demande ne sera prise."""
    global _lock
    if _lock is not None:
        msvcrt.locking(_lock.fileno(), msvcrt.LK_UNLCK, 1)
        _lock.close()
        _lock = None


def hand_over(paths: List[str], patience: float = 10.0) -> bool:
    """Confie ces documents à la première application. Renvoie False si elle ne les a
    pas pris : elle est bloquée, ou vient de se fermer et laisse sa place."""
    try:
        # Seul le programme que l'on vient de lancer peut lui céder le premier plan.
        ctypes.windll.user32.AllowSetForegroundWindow(-1)
        request = os.path.join(mailbox(), f"{os.getpid()}.json")
        files.write_bytes(request, json.dumps(
            [files.canonical(path) for path in paths]).encode("utf-8"))
    except OSError:
        return False
    end = time.monotonic() + patience
    while os.path.exists(request):
        if claim():
            return False
        if time.monotonic() > end:
            return not _remove(request)
        time.sleep(0.05)
    return True


def take() -> List[str]:
    """Documents confiés par les autres lancements, chacun une seule fois."""
    paths: List[str] = []
    for request in _requests():
        try:
            with open(request, encoding="utf-8") as f:
                asked = json.load(f)
        except (OSError, ValueError):
            asked = []
        if _remove(request):             # sinon : reprise par qui l'a déposée
            paths += asked
    return paths


def _remove(request: str) -> bool:
    """Retire une demande. Un seul des deux côtés y parvient."""
    try:
        os.remove(request)
        return True
    except OSError:
        return False
