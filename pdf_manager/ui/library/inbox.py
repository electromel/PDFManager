"""
inbox.py
========
Documents ouverts depuis l'explorateur alors que l'application tourne déjà.
"""

from __future__ import annotations

from typing import List

from PySide6.QtCore import QFileSystemWatcher, QObject, Qt, QTimer
from PySide6.QtWidgets import QApplication

from ...core import instance

_RETRY = 300                             # ms


class Inbox(QObject):
    """La fenêtre passe devant et ouvre les documents reçus, une fois refermée la
    boîte de dialogue éventuelle."""

    def __init__(self, window):
        super().__init__(window)
        self._window = window
        self._asked: List[str] = []
        watcher = QFileSystemWatcher([instance.mailbox()], self)
        watcher.directoryChanged.connect(self._collect)
        # Ceux qui sont arrivés pendant le démarrage attendent qu'il soit fini.
        QTimer.singleShot(0, self._collect)

    def _collect(self):
        asked = instance.take()
        if asked:
            self._asked += asked
            self._window.setWindowState(self._window.windowState() & ~Qt.WindowMinimized)
            self._window.raise_()
            self._window.activateWindow()
            self._open()

    def _open(self):
        if QApplication.activeModalWidget():
            QTimer.singleShot(_RETRY, self._open)
        else:
            asked, self._asked = self._asked, []
            self._window.open_files(asked)
