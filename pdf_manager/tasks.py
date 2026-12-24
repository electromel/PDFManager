"""
tasks.py
========
Traitements longs vus de la fenêtre : lancement, progression, annulation.

Le travail se fait dans un processus séparé (voir `jobs.py`). `run` montre une
progression annulable et rend la main une fois tout terminé.
"""

from __future__ import annotations

import ctypes
import json
import os
import sys
from ctypes import wintypes
from typing import List, NamedTuple, Optional, Tuple

from PySide6.QtCore import QEventLoop, QObject, QProcess, Qt, Signal
from PySide6.QtWidgets import QProgressDialog, QWidget

from . import files
from .jobs import pack
from .log import logger

CRASHED = "Le traitement s'est arrêté de façon inattendue sur ce document."
NOT_STARTED = "Le traitement n'a pas pu démarrer."


class Outcome(NamedTuple):
    results: List[dict]        # un par document traité, dans l'ordre
    cancelled: bool            # les documents suivants n'ont pas été traités


def command() -> Tuple[str, List[str]]:
    """Programme et arguments du processus de traitement."""
    if getattr(sys, "frozen", False):
        return sys.executable, ["--tache"]
    root = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
    return sys.executable, [os.path.join(root, "run.py"), "--tache"]


# --------------------------------------------------------------------------- #
#  Groupe de processus Windows
# --------------------------------------------------------------------------- #
class _Group:
    """Un processus et tous ceux qu'il lance, arrêtés d'un bloc.

    Sans cela, arrêter le traitement laisserait tourner les moteurs OCR qu'il a
    démarrés, et un plantage de l'application laisserait tourner le tout."""

    _KILL_ON_CLOSE = 0x2000                  # JOB_OBJECT_LIMIT_KILL_ON_JOB_CLOSE
    _EXTENDED_LIMITS = 9                     # JobObjectExtendedLimitInformation
    _SET_QUOTA_AND_TERMINATE = 0x0101

    def __init__(self, pid: int):
        self._api = ctypes.WinDLL("kernel32")
        for name in ("CreateJobObjectW", "OpenProcess"):
            getattr(self._api, name).restype = wintypes.HANDLE
        self._job = wintypes.HANDLE(self._api.CreateJobObjectW(None, None))
        limits = (wintypes.DWORD * 36)()     # structure de 144 octets, à zéro
        limits[4] = self._KILL_ON_CLOSE      # sauf le champ LimitFlags
        self._api.SetInformationJobObject(
            self._job, self._EXTENDED_LIMITS, limits, ctypes.sizeof(limits))
        process = wintypes.HANDLE(
            self._api.OpenProcess(self._SET_QUOTA_AND_TERMINATE, False, pid))
        self._api.AssignProcessToJobObject(self._job, process)
        self._api.CloseHandle(process)

    def close(self) -> None:
        """Arrête ce qui tourne encore."""
        if self._job:
            self._api.CloseHandle(self._job)
            self._job = None


# --------------------------------------------------------------------------- #
#  Un traitement
# --------------------------------------------------------------------------- #
class _Task(QObject):
    progressed = Signal(float, str)
    finished = Signal()

    def __init__(self, kind: str, items: List[dict], options: dict):
        super().__init__()
        self._request = {"kind": kind, "items": items, "options": options}
        self._buffer = bytearray()
        self._message: Optional[dict] = None     # en attente de ses octets
        self._group: Optional[_Group] = None
        self.results: List[dict] = []
        self.cancelled = False
        self.done = False

    # ------------------------------------------------------- déroulement --
    def start(self) -> None:
        """Lance le processus sur les documents qui restent à traiter."""
        self._buffer.clear()
        self._message = None
        self._process = QProcess(self)
        self._process.readyReadStandardOutput.connect(self._read)
        self._process.finished.connect(self._ended)
        self._process.errorOccurred.connect(self._failed)
        self._process.start(*command())
        if not self._process.waitForStarted():
            return                               # `_failed` a conclu
        self._group = _Group(self._process.processId())
        request = {**self._request, "first": len(self.results)}
        self._process.write(pack(request, *request["items"]))
        self._process.closeWriteChannel()

    def cancel(self) -> None:
        if not self.done and not self.cancelled:
            self.cancelled = True
            self._group.close()

    # ---------------------------------------------------------- messages --
    def _read(self) -> None:
        """Lit les messages complets ; le reste attend la suite."""
        self._buffer += self._process.readAllStandardOutput().data()
        while True:
            if self._message is None:
                end = self._buffer.find(b"\n")
                if end < 0:
                    return
                line = bytes(self._buffer[:end])
                del self._buffer[:end + 1]
                if not line.startswith(b"{"):
                    continue                 # avertissement d'une bibliothèque
                self._message = json.loads(line)
            result = self._message.get("result", {})
            size = result.get("data", 0)
            if len(self._buffer) < size:
                return
            if size:
                result["data"] = bytes(self._buffer[:size])
                del self._buffer[:size]
            message, self._message = self._message, None
            if result:
                self.results.append(result)
            else:
                self.progressed.emit(*message["progress"])

    # --------------------------------------------------------------- fin --
    def _ended(self) -> None:
        self._read()
        self._group.close()
        trace = self._process.readAllStandardError().data().decode("utf-8", "replace")
        self._process.deleteLater()
        items = self._request["items"]
        if self.cancelled:
            for item in items[len(self.results):]:
                self._sweep(item)
        elif len(self.results) < len(items):
            # Arrêt brutal : ce document-là est en cause, les suivants non.
            logger.error("Traitement arrêté sur %s :\n%s",
                         items[len(self.results)]["path"], trace)
            self._give_up(CRASHED)
            if len(self.results) < len(items):
                self.start()
                return
        elif "Traceback" in trace:
            logger.error("Échec dans un traitement :\n%s", trace)
        self._finish()

    def _failed(self, error) -> None:
        if error == QProcess.ProcessError.FailedToStart:
            logger.error("Processus non démarré : %s", self._process.errorString())
            while len(self.results) < len(self._request["items"]):
                self._give_up(NOT_STARTED)
            self._finish()

    def _give_up(self, reason: str) -> None:
        item = self._request["items"][len(self.results)]
        self._sweep(item)
        self.results.append({"path": item["path"], "status": "failed",
                             "error": reason, "out_path": None})

    @staticmethod
    def _sweep(item: dict) -> None:
        if "out" in item:
            files.sweep(item["out"])

    def _finish(self) -> None:
        self.done = True
        self.finished.emit()


_running: List[_Task] = []


def run(parent: Optional[QWidget], title: str, kind: str, items: List[dict],
        **options) -> Outcome:
    """Traite des documents, la fenêtre restant réactive et l'utilisateur libre
    d'annuler. Chaque élément porte `path`, et `out` s'il écrit un fichier."""
    dialog = QProgressDialog("Préparation…", "Annuler", 0, 1000, parent)
    dialog.setWindowTitle(title)
    dialog.setWindowModality(Qt.WindowModal)
    dialog.setMinimumWidth(420)
    dialog.setMinimumDuration(0)
    dialog.setAutoClose(False)
    dialog.setAutoReset(False)
    dialog.setValue(0)

    def show_progress(part: float, message: str) -> None:
        dialog.setLabelText(message)
        dialog.setValue(int(part * 1000))

    task, loop = _Task(kind, items, options), QEventLoop()
    # En différé : `setValue` traite les évènements en attente, dont l'arrivée
    # du message suivant, qui passerait alors avant celui en cours.
    task.progressed.connect(show_progress, Qt.QueuedConnection)
    task.finished.connect(loop.quit)
    dialog.canceled.connect(task.cancel)
    _running.append(task)
    try:
        task.start()
        if not task.done:
            loop.exec()
    finally:
        _running.remove(task)
        dialog.close()
        dialog.deleteLater()
    return Outcome(task.results, task.cancelled)


def cancel_all() -> None:
    """Arrête les traitements en cours : l'application se ferme."""
    for task in list(_running):
        task.cancel()
