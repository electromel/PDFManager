"""
inspection.py
=============
Contrôle d'un PDF : état de sa structure et inventaire de ce qu'il contient. Le
fichier n'est jamais modifié.
"""

from __future__ import annotations

from typing import Callable, List, Optional, Sequence

import pymupdf

from . import document

#: Emplacements, dans le catalogue, du code exécuté à l'échelle du document.
_JAVASCRIPT = ("Names/JavaScript", "OpenAction/JS", "AA")


def _blank_report() -> dict:
    return {
        "readable": False,
        "locked": False,          # mot de passe manquant : contenu inaccessible
        "error": "",              # cause d'un contrôle interrompu
        "issues": [],             # constats lisibles, en français
        "repaired": False,        # MuPDF a dû reconstruire la table des objets
        "broken_pages": [],       # numéros à partir de 1
        "signed": False,
        "page_count": 0,
        "text_pages": 0,
        "images": 0,
        "fonts": 0,               # polices incorporées
        "links": 0,
        "fields": 0,              # champs de formulaire
        "thumbnails": 0,          # pages portant leur propre vignette
        "embedded_files": 0,
        "metadata_fields": 0,     # titre, auteur… renseignés
        "xml_metadata": False,
        "javascript": False,
    }


def inspect_file(path: str, deep: bool = False,
                 progress: Optional[Callable[[str], None]] = None,
                 password: str = "") -> dict:
    """Contrôle un fichier et renvoie un rapport ; n'échoue jamais.

    `deep` dessine aussi chaque page en tout petit : c'est plus lent, mais c'est
    ce qui révèle un contenu corrompu."""
    report = _blank_report()
    issues = report["issues"]
    try:
        doc = pymupdf.open(path)
    except Exception as error:
        report["error"] = str(error)
        issues.append("Fichier illisible : format non reconnu ou document endommagé.")
        return report
    with doc:
        report["readable"] = True
        if doc.needs_pass and not doc.authenticate(password):
            report["locked"] = True
            issues.append("Document protégé par un mot de passe : contenu inaccessible.")
            return report
        try:
            _inspect_document(doc, report)
            _inspect_pages(doc, report, deep, progress or (lambda _message: None))
        except Exception as error:
            report["error"] = str(error)
            issues.append(f"Contrôle interrompu : {error}")
    return report


def needs_repair(report: dict) -> bool:
    """Le contrôle a-t-il trouvé quelque chose à reconstruire ?"""
    return bool(report["repaired"] or report["broken_pages"]
                or report["readable"] and report["error"])


def is_page(doc: "pymupdf.Document", index: int) -> bool:
    """Un document endommagé peut annoncer une page qui n'existe plus."""
    return doc.xref_object(doc.page_xref(index)).startswith("<<")


def javascript_keys(doc: "pymupdf.Document") -> List[str]:
    """Où se trouve le code JavaScript du document, s'il en a."""
    catalog = doc.pdf_catalog()
    return [key for key in _JAVASCRIPT
            if doc.xref_get_key(catalog, key)[0] != "null"]


def page_list(numbers: Sequence[int], limit: int = 8) -> str:
    """Numéros de page, abrégés au-delà de `limit` : « 3, 7, 12… (+2) »."""
    head = ", ".join(str(number) for number in numbers[:limit])
    more = len(numbers) - limit
    return f"{head}… (+{more})" if more > 0 else head


def _inspect_document(doc: "pymupdf.Document", report: dict) -> None:
    issues = report["issues"]
    report["repaired"] = doc.is_repaired
    if report["repaired"]:
        issues.append("Structure endommagée : la table des objets a dû être "
                      "reconstruite à l'ouverture.")
    report["page_count"] = doc.page_count
    if not doc.page_count:
        issues.append("Document sans aucune page.")
    report["signed"] = document.is_signed(doc)
    if report["signed"]:
        issues.append("Document signé électroniquement : toute modification rend la "
                      "signature invalide.")
    report["metadata_fields"] = sum(
        bool((doc.metadata.get(name) or "").strip())
        for name in ("title", "author", "subject", "keywords", "creator", "producer"))
    report["xml_metadata"] = bool(doc.xref_xml_metadata())
    report["javascript"] = bool(javascript_keys(doc))
    if report["javascript"]:
        issues.append("Le document embarque du code JavaScript.")
    report["embedded_files"] = doc.embfile_count()
    if report["embedded_files"]:
        issues.append(f"{report['embedded_files']} fichier(s) joint(s) incorporé(s).")


def _inspect_page(doc: "pymupdf.Document", index: int, report: dict, fonts: set,
                  deep: bool) -> None:
    """Ajoute au rapport ce que contient cette page. Échoue si elle est illisible."""
    if not is_page(doc, index):
        raise ValueError("page absente du fichier")
    page = doc[index]
    fonts.update(font[0] for font in page.get_fonts()
                 if font[0] > 0 and font[1] != "n/a")
    report["thumbnails"] += doc.xref_get_key(page.xref, "Thumb")[0] != "null"
    report["fields"] += sum(1 for _ in page.widgets())
    report["text_pages"] += bool(page.get_text().strip())
    report["images"] += len(page.get_images(full=True))
    report["links"] += len(page.get_links())
    if deep:
        page.get_pixmap(matrix=pymupdf.Matrix(0.1, 0.1), alpha=False)


def _inspect_pages(doc: "pymupdf.Document", report: dict, deep: bool,
                   progress: Callable[[str], None]) -> None:
    fonts = set()
    for index in range(doc.page_count):
        if deep or index % 25 == 0:
            progress(f"contrôle de la page {index + 1}/{doc.page_count}")
        try:
            _inspect_page(doc, index, report, fonts, deep)
        except Exception:                    # le rapport dit quelle page
            report["broken_pages"].append(index + 1)
    report["fonts"] = len(fonts)
    if report["broken_pages"]:
        report["issues"].append(
            f"Page(s) illisible(s) : {page_list(report['broken_pages'])}.")
    if doc.page_count and not report["text_pages"]:
        report["issues"].append(
            "Aucune couche de texte : document probablement scanné "
            "(un passage OCR le rendrait cherchable).")
