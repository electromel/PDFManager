"""
ocr_layer.py
============
Texte invisible posé sur une page numérisée, pour la rendre cherchable.

Chaque mot est écrit à sa place exacte avec la police sans dessin de Tesseract
(`assets/glyphless.ttf`) : tout caractère Unicode y existe, avec la même largeur,
qu'une matrice étire pour couvrir le mot. Aucun alphabet n'est donc perdu, et le
surlignage tombe juste, même sur une page numérisée de travers.
"""

from __future__ import annotations

import os
import unicodedata
from typing import List, NamedTuple, Tuple

import pymupdf

from . import coords, files

_NAME = "PDFManagerOCR"                  # nom de la police dans les pages

#: Chaque code de deux octets est le caractère Unicode de même numéro.
_TO_UNICODE = b"""/CIDInit /ProcSet findresource begin
12 dict begin
begincmap
/CIDSystemInfo << /Registry (Adobe) /Ordering (UCS) /Supplement 0 >> def
/CMapName /Adobe-Identity-UCS def
/CMapType 2 def
1 begincodespacerange
<0000> <FFFF>
endcodespacerange
1 beginbfrange
<0000> <FFFF> <0000>
endbfrange
endcmap
CMapName currentdict /CMap defineresource pop
end
end
"""


class Line(NamedTuple):
    """Une ligne lue : ses mots, repérés le long de la ligne (texte, début, fin)."""
    words: List[Tuple[str, float, float]]
    height: float
    place: "pymupdf.Matrix"              # du repère de la ligne à la page affichée


class Layer:
    """Écrit le texte lu dans les pages d'un document."""

    def __init__(self, doc: "pymupdf.Document"):
        self._doc = doc
        self._font = 0

    def add(self, page: "pymupdf.Page", lines: List[Line]) -> None:
        to_content = coords.matrix_to_content(page)
        text = "\n".join(_write(line, to_content) for line in lines)
        self._font = self._font or self._make_font()
        self._register(page)
        page.wrap_contents()
        content = self._add_object("<<>>", f"q BT 3 Tr /{_NAME} 1 Tf\n{text}\nET Q".encode())
        parts = " ".join(f"{xref} 0 R" for xref in (*page.get_contents(), content))
        self._doc.xref_set_key(page.xref, "Contents", f"[{parts}]")

    def _add_object(self, description: str, stream: bytes = b"") -> int:
        xref = self._doc.get_new_xref()
        self._doc.update_object(xref, description)
        if stream:
            self._doc.update_stream(xref, stream)
        return xref

    def _make_font(self) -> int:
        """La police, telle que Tesseract la décrit dans ses propres PDF."""
        with open(os.path.join(files.app_folder(), "assets", "glyphless.ttf"), "rb") as f:
            program = self._add_object("<<>>", f.read())
        same_glyph = self._add_object("<<>>", b"\0\1" * 65536)
        to_unicode = self._add_object("<<>>", _TO_UNICODE)
        about = self._add_object(
            "<</Type/FontDescriptor/FontName/GlyphLessFont/Flags 5/ItalicAngle 0"
            "/Ascent 1000/Descent -1/CapHeight 1000/StemV 80/FontBBox[0 0 500 1000]"
            f"/FontFile2 {program} 0 R>>")
        glyphs = self._add_object(
            "<</Type/Font/Subtype/CIDFontType2/BaseFont/GlyphLessFont/DW 500"
            "/CIDSystemInfo<</Registry(Adobe)/Ordering(Identity)/Supplement 0>>"
            f"/CIDToGIDMap {same_glyph} 0 R/FontDescriptor {about} 0 R>>")
        return self._add_object(
            "<</Type/Font/Subtype/Type0/BaseFont/GlyphLessFont/Encoding/Identity-H"
            f"/DescendantFonts[{glyphs} 0 R]/ToUnicode {to_unicode} 0 R>>")

    def _register(self, page: "pymupdf.Page") -> None:
        """Déclare la police dans les ressources de la page, où qu'elles soient :
        dans la page, dans un objet à part, ou héritées d'un groupe de pages."""
        owner, (kind, value) = page.xref, self._doc.xref_get_key(page.xref, "Resources")
        while kind == "null":
            parent, reference = self._doc.xref_get_key(owner, "Parent")
            if parent != "xref":
                break
            owner = int(reference.split()[0])
            kind, value = self._doc.xref_get_key(owner, "Resources")
        if owner != page.xref and kind != "null":
            self._doc.xref_set_key(page.xref, "Resources", value)
        owner, path = page.xref, ""
        for key in ("Resources", "Font"):
            kind, value = self._doc.xref_get_key(owner, path + key)
            owner, path = ((int(value.split()[0]), "") if kind == "xref"
                           else (owner, f"{path}{key}/"))
        self._doc.xref_set_key(owner, path + _NAME, f"{self._font} 0 R")


def _write(line: Line, to_content: "pymupdf.Matrix") -> str:
    """Les mots d'une ligne et, entre eux, une espace qui va de l'un à l'autre."""
    pieces, before = [], None
    for text, start, end in sorted(line.words, key=lambda word: word[1]):
        if before is not None:
            pieces.append((" ", before, max(start, before + 0.1)))
        if any(unicodedata.bidirectional(letter) in ("R", "AL") for letter in text):
            text = text[::-1]            # un PDF range les lettres de gauche à droite
        pieces.append((text, start, end))
        before = end
    place = line.place * to_content
    return "\n".join(_show(*piece, line.height, place) for piece in pieces)


def _show(text: str, start: float, end: float, height: float,
          place: "pymupdf.Matrix") -> str:
    code = text.encode("utf-16-be")
    # Un caractère (deux octets) est large d'un demi-cadratin.
    matrix = pymupdf.Matrix(4 * (end - start) / len(code), 0, 0, height, start, 0) * place
    return " ".join(f"{value:.4f}" for value in matrix) + f" Tm <{code.hex()}> Tj"
