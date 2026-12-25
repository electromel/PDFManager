"""Application des tests de récupération : la vraie, sans personne devant.

    python tests/fake_app.py a.pdf b.pdf

Elle ajoute « TRAVAIL » à chaque document ouvert, écrit le nom de ses onglets, puis
attend d'être tuée. Quand son entrée se ferme, elle se ferme elle-même, normalement et
sans enregistrer.
"""

import os
import sys
import threading

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from PySide6.QtCore import Signal  # noqa: E402

from pdf_manager import main  # noqa: E402
from pdf_manager.core import annotations  # noqa: E402
from pdf_manager.ui import dialogs, library  # noqa: E402
from pdf_manager.ui.viewer import session  # noqa: E402

ANSWERS = {"Travail non enregistré": "Rouvrir",
           "Modifications non enregistrées": "Ne pas enregistrer"}


class Window(library.LibraryWindow):
    leaving = Signal()

    def open_files(self, paths):
        super().open_files(paths)
        for panel in self.tabs.panels():
            panel.session.edit(lambda doc: annotations.add_text_box(
                doc, 0, (50, 300), "TRAVAIL"), page=0)
        print([self.tabs.tabText(index) for index in range(self.tabs.count())], flush=True)
        self.leaving.connect(self.close)
        threading.Thread(target=self._wait, daemon=True).start()

    def _wait(self):
        sys.stdin.read()
        self.leaving.emit()


library.LibraryWindow = Window
session._DELAY = 0
dialogs.choose = lambda _parent, title, *_args, **_options: ANSWERS[title]
dialogs.ask_password = lambda *_args: "secret"
raise SystemExit(main.main())
