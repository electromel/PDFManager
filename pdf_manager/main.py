"""
main.py
=======
Point d'entrée : la fenêtre, un traitement séparé ou l'autotest.

Qt n'est importé que s'il y a une fenêtre à montrer : un traitement séparé démarre
ainsi bien plus vite.
"""

from __future__ import annotations

import os
import sys
import traceback
from typing import List, Optional

from .core import files, instance, log


def _install_excepthook() -> None:
    """Dans l'exécutable, sans console, une erreur au milieu d'une action passerait
    inaperçue. Elle est consignée dans le journal et montrée."""
    from PySide6.QtWidgets import QMessageBox

    def hook(kind, error, trace):
        log.logger.critical("Erreur inattendue", exc_info=(kind, error, trace))
        box = QMessageBox(QMessageBox.Critical, "Erreur inattendue",
                          f"Une erreur est survenue :\n{error or kind.__name__}\n\n"
                          f"Le détail est consigné dans :\n{log.path()}")
        box.setDetailedText("".join(traceback.format_exception(kind, error, trace)))
        box.addButton("Fermer", QMessageBox.AcceptRole)
        box.exec()

    sys.excepthook = hook


def configure(app) -> None:
    """Nom, icône, langue et thème de l'application."""
    from PySide6.QtCore import QLibraryInfo, QTranslator
    from PySide6.QtGui import QIcon

    from .ui import theme
    app.setApplicationName("PDF Manager")
    # Boutons et menus que Qt fournit : « Annuler », « Copier »…
    translator = QTranslator(app)
    if translator.load("qtbase_fr", QLibraryInfo.path(QLibraryInfo.TranslationsPath)):
        app.installTranslator(translator)
    app.setWindowIcon(QIcon(os.path.join(files.app_folder(), "assets", "app_icon.ico")))
    theme.apply(app)


def main(argv: Optional[List[str]] = None) -> int:
    argv = sys.argv[1:] if argv is None else argv
    if argv[:1] == ["--tache"]:              # voir ui/tasks.py
        from .core import jobs
        return jobs.main()
    if argv[:1] == ["--autotest"]:
        from . import selftest
        return selftest.run(*argv[1:2])

    # « Ouvrir avec » de l'explorateur Windows, ou des PDF déposés sur l'icône.
    paths = [arg for arg in argv if not arg.startswith("-")]
    if paths and not instance.claim() and instance.hand_over(paths):
        return 0
    first = instance.claim()

    from PySide6.QtWidgets import QApplication

    from .core import recovery
    from .ui.library import Inbox, LibraryWindow
    log.start()
    _install_excepthook()
    app = QApplication(sys.argv)
    configure(app)
    window = LibraryWindow()
    if first:
        window.restore_place()
    window.show()
    if first:
        Inbox(window)
    window.recover()                         # d'abord : `paths` peut en faire partie
    window.open_files(paths)
    code = app.exec()
    recovery.release()
    instance.release()
    log.stop()
    return code


if __name__ == "__main__":
    raise SystemExit(main())
