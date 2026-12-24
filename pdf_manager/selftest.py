"""
selftest.py
===========
Contrôle de l'exécutable : `PDFManager.exe --autotest rapport.txt`.

Les tests du dossier `tests/` vérifient le code source. Ce contrôle vérifie ce
que la construction peut oublier dans le dossier livré : bibliothèque, moteur
OCR, modèle de langue, icône. Aucune fenêtre ne s'affiche, tout se passe dans un
dossier temporaire et sans accès au réseau.
"""

from __future__ import annotations

import os
import sys
import tempfile
import time
import traceback

TEXT = "Le contrat de bail commercial est valable en Suisse"


def _versions(folder: str) -> str:
    import pymupdf
    import PySide6
    from . import BUILD_DATE, __version__
    return (f"PDF Manager {__version__} ({BUILD_DATE or 'sources'}), "
            f"Qt {PySide6.__version__}, MuPDF {pymupdf.mupdf_version}")


def _document(folder: str) -> str:
    """Crée, annote, enregistre puis relit un PDF."""
    import pymupdf
    from .core import annotations, document, files
    path = os.path.join(folder, "essai.pdf")
    doc = pymupdf.open()
    for number in (1, 2):
        doc.new_page().insert_text((72, 72), f"{TEXT} {number}", fontsize=16)
    annotations.add_text_box(doc, 0, (72, 200), "Texte ajouté")
    annotations.highlight_zone(doc, 0, doc[0].search_for("contrat")[0])
    files.write_bytes(path, document.to_bytes(doc))
    saved = document.open_file(path)
    assert saved.page_count == 2 and TEXT in saved[0].get_text(), "relecture"
    assert len(list(saved[0].annots())) == 2, "annotations perdues"
    return f"{os.path.getsize(path)} octets"


def _process(folder: str) -> str:
    """Optimise un document dans un processus séparé, comme l'application."""
    from PySide6.QtWidgets import QApplication
    from .ui import tasks
    QApplication.instance() or QApplication(sys.argv[:1])
    outcome = tasks.run(None, "Essai", "optimise", [{
        "path": os.path.join(folder, "essai.pdf"),
        "out": os.path.join(folder, "optimise.pdf")}], compress="max")
    result = outcome.results[0]
    assert result["status"] == "done", result["error"]
    return f"{result['size_before']} -> {result['size_after']} octets"


def _recognition(folder: str) -> str:
    """Numérise une page puis la rend cherchable avec le moteur livré."""
    import pymupdf
    from .core import document, files, ocr
    from .ui import tasks
    engine = ocr._find_tesseract()
    assert engine and engine.startswith(files.app_folder()), f"moteur : {engine}"
    source, scan = pymupdf.open(), pymupdf.open()
    source.new_page().insert_text((72, 100), TEXT, fontsize=16)
    page = scan.new_page()
    page.insert_image(page.rect, pixmap=source[0].get_pixmap(dpi=150))
    # Document transmis en mémoire, et aucun téléchargement permis.
    result = tasks.run(None, "Essai", "ocr", [{
        "path": "numerise.pdf", "data": scan.tobytes()}], download=False).results[0]
    assert result["status"] == "done", result["error"]
    text = document.open_bytes(result["data"])[0].get_text()
    assert "contrat" in text and "commercial" in text, f"texte lu : {text!r}"
    assert result["language"] == "fra", f"langue détectée : {result['language']}"
    return " ".join(text.split())


def _window(folder: str) -> str:
    """Ouvre la fenêtre principale sur un document et la dessine."""
    from PySide6.QtWidgets import QApplication
    from . import main
    from .ui import icons
    from .ui.library import LibraryWindow
    app = QApplication.instance() or QApplication(sys.argv[:1])
    main.configure(app)
    assert not app.windowIcon().isNull(), "icône de l'application absente"
    for name in icons._ICONS:
        assert not icons.icon(name).isNull(), f"icône « {name} » vide"
    window = LibraryWindow()
    window.show()
    window.open_files([os.path.join(folder, "essai.pdf")])
    app.processEvents()
    assert window.tabs.count() == 1, "document non ouvert"
    shown = window.grab()
    window.close()
    return f"{shown.width()} x {shown.height()} points, {len(icons._ICONS)} icônes"


def _printing(folder: str) -> str:
    import pymupdf
    from PySide6.QtPrintSupport import QPrinter
    from .ui import printing
    path = os.path.join(folder, "imprime.pdf")
    printer = QPrinter(QPrinter.HighResolution)
    printer.setOutputFormat(QPrinter.PdfFormat)
    printer.setOutputFileName(path)
    with pymupdf.open(os.path.join(folder, "essai.pdf")) as doc:
        assert printing._paint(printer, printing.pages_of(doc)) == 2, "pages"
    with pymupdf.open(path) as printed:
        assert printed.page_count == 2, "sortie imprimée"
    return "2 pages"


CHECKS = [("Versions", _versions), ("Document", _document),
          ("Traitement", _process), ("OCR", _recognition),
          ("Fenêtre", _window), ("Impression", _printing)]


def run(report_path: str = "") -> int:
    """Exécute les contrôles. Renvoie 0 si tout va bien, 1 sinon."""
    os.environ["QT_QPA_PLATFORM"] = "offscreen"
    lines, failed = [], 0
    with tempfile.TemporaryDirectory(ignore_cleanup_errors=True) as folder:
        os.environ["LOCALAPPDATA"] = folder     # modèles de langue de l'essai
        for name, check in CHECKS:
            start = time.monotonic()
            try:
                state, detail = "ok", check(folder)
            except Exception:
                failed += 1
                state, detail = "ÉCHEC", traceback.format_exc().strip()
            lines.append(f"{state:6}{name:14}{time.monotonic() - start:5.1f} s  {detail}")
    lines.append("Autotest réussi." if not failed else f"{failed} contrôle(s) en échec.")
    report = "\n".join(lines) + "\n"
    if report_path:
        with open(report_path, "w", encoding="utf-8") as f:
            f.write(report)
    elif sys.stdout is not None:
        print(report)
    return 1 if failed else 0
