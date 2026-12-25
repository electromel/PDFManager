"""Socle commun des tests : fabrique de PDF et interface pilotée sans écran.

Rien ici ne touche aux données de l'utilisateur : chaque test travaille dans un
dossier temporaire, et le dossier de données de l'application est redirigé.
"""

from __future__ import annotations

import atexit
import gc
import os
import re
import shutil
import sys
import tempfile
import time
import traceback
import unittest
from unittest import mock

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
if ROOT not in sys.path:
    sys.path.insert(0, ROOT)

# À fixer avant tout import de Qt : aucune fenêtre ne s'affiche.
os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
_DATA_DIR = tempfile.mkdtemp(prefix="pdfm_tests_")
os.environ["LOCALAPPDATA"] = _DATA_DIR
atexit.register(shutil.rmtree, _DATA_DIR, ignore_errors=True)

import pymupdf  # noqa: E402

PASSWORD = "secret"


# --------------------------------------------------------------------------- #
#  Fabrique de PDF
# --------------------------------------------------------------------------- #
def make_pdf(path: str, pages: int = 3, text: str = "Page {n} hello world") -> str:
    """Document simple : une ligne de texte par page."""
    doc = pymupdf.open()
    for number in range(1, pages + 1):
        doc.new_page().insert_text((72, 72), text.format(n=number), fontsize=14)
    doc.save(path)
    doc.close()
    return path


def make_rich_pdf(path: str, pages: int = 3) -> str:
    """Document qui porte tout ce qu'un enregistrement pourrait perdre :
    signets, liens, champs, pièce jointe, métadonnées, étiquettes de page."""
    doc = pymupdf.open()
    for number in range(1, pages + 1):
        doc.new_page().insert_text((72, 72), f"Chapitre {number}", fontsize=14)
    doc.set_toc([[1, f"Chapitre {n}", n] for n in range(1, pages + 1)])
    page = doc[0]
    page.insert_link({"kind": pymupdf.LINK_GOTO, "from": pymupdf.Rect(72, 100, 200, 120),
                      "page": pages - 1, "to": pymupdf.Point(0, 0)})
    page.insert_link({"kind": pymupdf.LINK_URI, "from": pymupdf.Rect(72, 130, 200, 150),
                      "uri": "https://example.com"})
    add_field(page, "nom", (72, 200, 300, 220), value="Dupont")
    add_field(page, "accord", (72, 240, 90, 258), checkbox=True)
    doc.embfile_add("note.txt", b"bonjour", filename="note.txt")
    doc.set_metadata({"title": "Contrat 2026", "author": "Etude X"})
    doc.set_page_labels([{"startpage": 0, "prefix": "A-", "style": "D",
                          "firstpagenum": 1}])
    doc.save(path)
    doc.close()
    return path


def add_field(page, name: str, rect, value: str = "", checkbox: bool = False):
    widget = pymupdf.Widget()
    widget.field_type = (pymupdf.PDF_WIDGET_TYPE_CHECKBOX if checkbox
                         else pymupdf.PDF_WIDGET_TYPE_TEXT)
    widget.field_name = name
    widget.rect = pymupdf.Rect(rect)
    if not checkbox:
        widget.field_value = value
    page.add_widget(widget)


def make_encrypted(path: str, password: str = PASSWORD, pages: int = 1) -> str:
    """Document qui demande un mot de passe à l'ouverture."""
    doc = pymupdf.open()
    for number in range(1, pages + 1):
        doc.new_page().insert_text((72, 72), f"confidentiel {number}")
    doc.save(path, encryption=pymupdf.PDF_ENCRYPT_AES_256, user_pw=password,
             owner_pw="proprietaire")
    doc.close()
    return path


def make_restricted(path: str) -> str:
    """Document lisible par tous, mais dont l'impression est interdite."""
    doc = pymupdf.open()
    doc.new_page().insert_text((72, 72), "relevé de compte")
    doc.save(path, encryption=pymupdf.PDF_ENCRYPT_AES_256, user_pw="",
             owner_pw="proprietaire", permissions=pymupdf.PDF_PERM_ACCESSIBILITY)
    doc.close()
    return path


def make_signed(path: str) -> str:
    """Document déclaré signé (indicateur SigFlags d'une vraie signature)."""
    doc = pymupdf.open()
    add_field(doc.new_page(), "nom", (72, 100, 300, 120), value="x")
    doc.xref_set_key(doc.pdf_catalog(), "AcroForm/SigFlags", "3")
    doc.save(path)
    doc.close()
    return path


def make_tagged(path: str, pages: int = 3) -> str:
    """Document balisé pour l'accessibilité, comme ceux qu'exporte Word : la
    page n et tout ce qui la décrit contiennent le mot « secret<n> »."""
    doc = pymupdf.open()
    for number in range(1, pages + 1):
        page = doc.new_page()
        page.insert_text((72, 72), f"texte secret{number}")
        page.add_freetext_annot((72, 100, 300, 120), f"note secret{number}")
        add_field(page, f"champ{number}", (72, 200, 300, 220),
                  value=f"valeur secret{number}")
    root, elements = doc.get_new_xref(), []
    for page in doc:
        note = next(page.annots()).xref
        elements.append(doc.get_new_xref())
        doc.update_object(elements[-1], (
            f"<</Type/StructElem/S/P/P {root} 0 R/Pg {page.xref} 0 R"
            f"/K<</Type/OBJR/Obj {note} 0 R>>/ActualText(alt secret{page.number + 1})>>"))
    doc.update_object(root, "<</Type/StructTreeRoot/K[%s]>>"
                      % " ".join(f"{xref} 0 R" for xref in elements))
    catalog = doc.pdf_catalog()
    doc.xref_set_key(catalog, "StructTreeRoot", f"{root} 0 R")
    doc.xref_set_key(catalog, "MarkInfo", "<</Marked true>>")
    doc.xref_set_key(catalog, "Names/Dests", "<</Names[%s]>>" % " ".join(
        f"(d{page.number + 1})[{page.xref} 0 R/Fit]" for page in doc))
    doc.save(path)
    doc.close()
    return path


def make_damaged(path: str, pages: int = 2) -> str:
    """Document dont la table des objets est fausse : lisible après réparation."""
    make_pdf(path, pages)
    with open(path, "rb") as f:
        raw = f.read()
    with open(path, "wb") as f:
        f.write(raw[:raw.rfind(b"startxref")] + b"startxref\n99999999\n%%EOF")
    return path


def make_scan(path: str, texts=("Le contrat est valable en Suisse",),
              dpi: int = 150, rotation: int = 0, size: float = 16) -> str:
    """Document numérisé : une image par page, aucune couche de texte.

    Chaque élément de `texts` est le contenu d'une page (une ligne, ou
    plusieurs séparées par des retours à la ligne)."""
    doc = pymupdf.open()
    for text in texts:
        source = pymupdf.open()
        page = source.new_page()
        for row, line in enumerate(text.splitlines()):
            page.insert_text((72, 100 + row * size * 1.6), line, fontsize=size)
        image = page.get_pixmap(dpi=dpi)
        page = doc.new_page()
        page.insert_image(page.rect, pixmap=image)
        page.set_rotation(rotation)
        source.close()
    doc.save(path)
    doc.close()
    return path


def describe(path: str, password: str = "") -> dict:
    """Relève, dans le fichier, tout ce qu'un enregistrement doit conserver."""
    with pymupdf.open(path) as doc:
        locked = bool(doc.needs_pass)
        if locked and not doc.authenticate(password):
            return {"mot de passe": True, "chiffrement": True}
        links = [link for page in doc for link in page.get_links()]
        return {
            "pages": doc.page_count,
            "signets": len(doc.get_toc()),
            "liens internes": sum(k["kind"] == pymupdf.LINK_GOTO for k in links),
            "liens web": sum(k["kind"] == pymupdf.LINK_URI for k in links),
            "champs": sum(1 for page in doc for _ in (page.widgets() or [])),
            "pièces jointes": doc.embfile_count(),
            "titre": doc.metadata.get("title"),
            "étiquettes": len(doc.get_page_labels()),
            "mot de passe": locked,
            "chiffrement": bool(doc.metadata.get("encryption")),
        }


def raw_content(doc) -> str:
    """Tout ce que contient le fichier, y compris ce qui ne s'affiche plus :
    textes extraits, objets et flux décompressés."""
    parts = []
    for xref in range(1, doc.xref_length()):
        parts.append(doc.xref_object(xref))
        if doc.xref_is_stream(xref):
            parts.append((doc.xref_stream(xref) or b"").decode("latin-1"))
    text = "\n".join(parts)
    # Le texte des pages y est écrit en hexadécimal : <73656372657431>.
    decoded = re.findall(r"<([0-9a-fA-F]{4,})>", text)
    return text + "\n".join(bytes.fromhex(h[:len(h) // 2 * 2]).decode("latin-1")
                            for h in decoded)


def page_texts(path: str) -> list:
    with pymupdf.open(path) as doc:
        return [page.get_text().strip() for page in doc]


def added_texts(doc) -> list:
    """Textes posés sur le document avec l'outil texte, page après page."""
    return [annot.info["content"] for page in doc for annot in page.annots()
            if annot.type[0] == pymupdf.PDF_ANNOT_FREE_TEXT]


# --------------------------------------------------------------------------- #
#  Cas de base : un dossier temporaire par test
# --------------------------------------------------------------------------- #
class FileCase(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory(prefix="pdfm_")
        self.dir = folder.name
        # Les documents retiennent leur fichier jusqu'au ramasse-miettes.
        self.addCleanup(folder.cleanup)
        self.addCleanup(gc.collect)

    def path(self, name: str) -> str:
        return os.path.join(self.dir, name)

    def files(self) -> list:
        return sorted(os.listdir(self.dir))


# --------------------------------------------------------------------------- #
#  Interface : application hors écran et boîtes de dialogue simulées
# --------------------------------------------------------------------------- #
class Dialogs:
    """Répond aux boîtes de dialogue à la place de l'utilisateur.

    `answers` associe le titre d'une boîte au bouton choisi ("Oui", "Non",
    "Annuler" ou le libellé affiché). Une question à laquelle le test n'a pas
    prévu de réponse fait échouer le test : l'interface a demandé quelque
    chose d'inattendu. Tout ce qui s'affiche est consigné dans `log`.
    """

    def __init__(self):
        self.log = []            # (genre, titre, texte)
        self.answers = {}        # titre -> bouton
        self.save_path = ""      # réponse à « Enregistrer sous »
        self.open_paths = []     # réponse à « Ajouter des PDF »
        self.inputs = []         # saisies successives (None : annuler)
        self.menu = None         # entrée choisie dans un menu contextuel
        self.forms = {}          # classe de dialogue -> fonction(dialogue)

    def titles(self, *kinds) -> list:
        return [title for kind, title, _text in self.log
                if not kinds or kind in kinds]

    def last(self) -> tuple:
        return self.log[-1] if self.log else ("", "", "")

    # ----------------------------------------------------- remplacements --
    def patches(self) -> list:
        from PySide6.QtWidgets import (
            QDialog, QFileDialog, QInputDialog, QMenu, QMessageBox,
        )
        boxes = self
        standard = {"Oui": QMessageBox.Yes, "Non": QMessageBox.No,
                    "Annuler": QMessageBox.Cancel}

        def question(parent, title, text, *args, **kwargs):
            boxes.log.append(("question", title, text))
            return standard[boxes._answer(title)]

        def notice(kind):
            def show(parent, title, text, *args, **kwargs):
                boxes.log.append((kind, title, text))
                return QMessageBox.Ok
            return staticmethod(show)

        def run_box(box):
            title = box.windowTitle()
            boxes.log.append(("box", title, box.text()))
            wanted = boxes._answer(title)
            for button in box.buttons():
                if button.text() == wanted:
                    button.click()
                    return 0
            raise AssertionError(
                f"« {title} » n'a pas de bouton « {wanted} » : "
                f"{[b.text() for b in box.buttons()]}")

        def run_dialog(dialog, *args):
            name = type(dialog).__name__
            boxes.log.append(("dialog", dialog.windowTitle(), name))
            form = boxes.forms.get(name)
            result = form(dialog) if form else None
            return QDialog.Accepted if result is None else result

        class Menu(QMenu):
            def exec(self, *args):
                labels = [action.text() for action in self.actions()]
                boxes.log.append(("menu", "", " | ".join(filter(None, labels))))
                for action in self.actions():
                    if boxes.menu and action.text().startswith(boxes.menu):
                        return action if action.isEnabled() else None
                return None

        def read_text(*args, **kwargs):
            boxes.log.append(("input", args[1], args[2]))
            value = boxes.inputs.pop(0) if boxes.inputs else None
            return (value or "", value is not None)

        # PySide résout `QMenu.exec` en C++ sans regarder la classe Python :
        # c'est donc la classe elle-même qui est remplacée, là où l'application
        # l'a importée.
        menus = [mock.patch.object(module, "QMenu", Menu)
                 for name, module in list(sys.modules.items())
                 if name.startswith("pdf_manager.") and hasattr(module, "QMenu")]
        return menus + [
            mock.patch.object(QMessageBox, "question", staticmethod(question)),
            mock.patch.object(QMessageBox, "information", notice("information")),
            mock.patch.object(QMessageBox, "warning", notice("warning")),
            mock.patch.object(QMessageBox, "critical", notice("critical")),
            mock.patch.object(QMessageBox, "exec", run_box),
            mock.patch.object(QDialog, "exec", run_dialog),
            mock.patch.object(QInputDialog, "getText", staticmethod(read_text)),
            mock.patch.object(QFileDialog, "getSaveFileName", staticmethod(
                lambda *a, **k: (boxes.save_path, ""))),
            mock.patch.object(QFileDialog, "getOpenFileNames", staticmethod(
                lambda *a, **k: (list(boxes.open_paths), ""))),
        ]

    def _answer(self, title: str) -> str:
        if title not in self.answers:
            raise AssertionError(f"question inattendue : « {title} »")
        return self.answers[title]


def application():
    """L'unique QApplication du processus, réglée comme la vraie."""
    from PySide6.QtWidgets import QApplication
    from pdf_manager import main
    from pdf_manager.ui import library  # noqa: F401  (modules à simuler)
    app = QApplication.instance()
    if app is None:
        app = QApplication(["tests"])
        main.configure(app)
    return app


class QtCase(FileCase):
    """Test de l'interface : fenêtres réelles, écran et réponses simulés."""

    def setUp(self):
        super().setUp()
        from PySide6.QtCore import QFile
        from pdf_manager.core import ocr
        from pdf_manager.ui import tasks
        self.app = application()
        self.dialogs = Dialogs()
        self.errors = []
        self.recycled = []               # fichiers « mis à la corbeille »
        self._windows = []
        worker = os.path.join(os.path.dirname(os.path.abspath(__file__)),
                              "fake_worker.py")
        for patcher in self.dialogs.patches() + [
            mock.patch.object(sys, "excepthook", self._record_error),
            mock.patch.object(QFile, "moveToTrash", staticmethod(self._recycle)),
            mock.patch.object(tasks, "command", lambda: (sys.executable, [worker])),
            mock.patch.object(ocr, "is_available", lambda: True),
        ]:
            patcher.start()
            self.addCleanup(patcher.stop)
        # Exécuté avant les autres nettoyages (ordre inverse d'ajout).
        self.addCleanup(self._close_windows)

    def _recycle(self, path) -> bool:
        """Corbeille simulée : le fichier disparaît, sauf s'il est verrouillé."""
        try:
            os.remove(path)
        except OSError:
            return False
        self.recycled.append(os.path.basename(path))
        return True

    def _record_error(self, kind, error, trace):
        self.errors.append("".join(traceback.format_exception(kind, error, trace)))

    def _close_windows(self):
        from PySide6.QtCore import QCoreApplication, QEvent
        self.dialogs.answers["Modifications non enregistrées"] = "Ne pas enregistrer"
        for window in self._windows:
            window.close()
            window.deleteLater()
        self._windows.clear()
        QCoreApplication.sendPostedEvents(None, QEvent.DeferredDelete)
        self.app.processEvents()
        if self.errors:
            self.fail("exception dans l'interface :\n" + "\n".join(self.errors))

    # ------------------------------------------------------------ gestes --
    def settle(self, ms: int = 40):
        """Laisse l'interface traiter ses évènements et ses rendus différés. Ceux qui
        sont dus dans ce délai sont faits au retour, si lente que soit la machine."""
        from PySide6.QtCore import QAbstractEventDispatcher, QEventLoop, QTimer
        from PySide6.QtTest import QTest
        QTest.qWait(ms)
        events = QAbstractEventDispatcher.instance()
        while events.processEvents(QEventLoop.AllEvents) or any(
                timer.isActive() and timer.isSingleShot() and timer.interval() <= ms
                for window in self._windows for timer in window.findChildren(QTimer)):
            time.sleep(0.001)

    def press(self, key, *modifiers):
        """Appuie sur une touche, là où se trouve le focus."""
        from PySide6.QtCore import Qt
        from PySide6.QtTest import QTest
        focus = self.app.focusWidget()       # absent, QTest arrêterait le processus
        self.assertIsNotNone(focus, "rien n'a le focus : activer d'abord la fenêtre")
        QTest.keyClick(focus, key, *(modifiers or [Qt.NoModifier]))
        self.settle()

    def wait_until(self, condition, seconds: float = 30.0, what: str = ""):
        end = time.monotonic() + seconds
        while not condition():
            if time.monotonic() > end:
                self.fail(f"délai dépassé : {what or 'condition jamais remplie'}")
            self.settle(20)

    def during_task(self, action, message: str = "bloqué"):
        """Appelle `action(boîte)` dès que la progression du prochain traitement
        affiche ce message. À préparer avant : le traitement rend la main une
        fois terminé."""
        from PySide6.QtCore import QTimer
        from PySide6.QtWidgets import QProgressDialog
        timer = QTimer()

        def look():
            for box in self.app.topLevelWidgets():
                if isinstance(box, QProgressDialog) and message in box.labelText():
                    timer.stop()
                    action(box)
                    return
        timer.timeout.connect(look)
        timer.start(20)
        self.addCleanup(timer.stop)

    def library(self, *paths):
        """Fenêtre principale, avec ces documents dans la bibliothèque."""
        from pdf_manager.ui.library import LibraryWindow
        window = LibraryWindow()
        window.resize(1280, 800)             # quel que soit l'écran simulé
        self._windows.append(window)
        window.show()
        if paths:
            window.add_paths(list(paths))
        self.settle()
        return window

    def viewer(self, path: str, window=None):
        """Ouvre un document dans un onglet et renvoie sa visionneuse."""
        window = window or self.library()
        window.open_files([path])
        self.settle()
        panel = window.tabs.currentWidget()
        self.assertIsNotNone(panel, f"document non ouvert : {self.dialogs.log}")
        return panel
