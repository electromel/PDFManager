"""
text_layer.py
=============
Texte contenu dans les pages : présence, sélection, recherche.

Une page numérisée n'en a pas : il faut d'abord la passer à l'OCR.
"""

from __future__ import annotations

import pymupdf

from . import coords


def exists(doc: "pymupdf.Document", index: int) -> bool:
    """La page contient-elle du texte ?"""
    return bool(doc[index].get_text().strip())


def select(doc: "pymupdf.Document", index: int, start, stop) -> dict:
    """Texte entre deux points affichés, au fil de la lecture.

    Renvoie {"text": texte, "rects": rectangles affichés à mettre en évidence},
    vides si la page n'a pas de texte à cet endroit."""
    page = doc[index]
    start, stop = coords.to_pdf(page, start), coords.to_pdf(page, stop)
    quads = selection_quads(page, start, stop)
    text = ""
    if quads:
        text = page.get_text_selection(start, stop) or ""
        if not text.strip():
            text = page.get_text_selection(stop, start) or ""
    return {"text": text,
            "rects": [coords.rect_to_view(page, pymupdf.Rect(q)) for q in quads]}


def selection_quads(page: "pymupdf.Page", start, stop) -> list:
    """Contour de chaque ligne sélectionnée entre deux points internes. MuPDF
    suit le sens de lecture : un geste vers le haut se lit à l'envers."""
    return (pymupdf.get_highlight_selection(page, start=start, stop=stop)
            or pymupdf.get_highlight_selection(page, start=stop, stop=start)
            or [])


def search_file(path: str, query: str) -> dict:
    """Pages d'un fichier qui contiennent ce texte, sans tenir compte des
    majuscules : {"pages": numéros à partir de 1, "has_text": bool}."""
    query = query.lower().strip()
    pages, has_text = [], False
    try:
        with pymupdf.open(path) as doc:
            for page in doc:
                text = page.get_text().lower()
                has_text = has_text or bool(text.strip())
                if query and query in text:
                    pages.append(page.number + 1)
    except Exception:
        pass
    return {"pages": pages, "has_text": has_text}
