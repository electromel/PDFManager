"""
text_layer.py
=============
Texte contenu dans les pages : sélection et recherche.

Une page numérisée n'en a pas : il faut d'abord la passer à l'OCR.
"""

from __future__ import annotations

import re
import unicodedata
from bisect import bisect_right
from itertools import accumulate
from typing import Callable, List, NamedTuple, Optional, Tuple

import pymupdf


# --------------------------------------------------------------------------- #
#  Sélection
# --------------------------------------------------------------------------- #
class Line(NamedTuple):
    """Une ligne de texte, telle que la page s'affiche."""
    letters: List[Tuple[str, "pymupdf.Rect"]]
    box: "pymupdf.Rect"
    paragraph: "pymupdf.Rect"
    axis: Tuple[float, float]            # sens de lecture

    def before(self, point) -> int:
        """Nombre de lettres qui précèdent ce point."""
        def along(x, y):
            return x * self.axis[0] + y * self.axis[1]
        return sum(along((box.x0 + box.x1) / 2, (box.y0 + box.y1) / 2) < along(*point)
                   for _letter, box in self.letters)

    def _gaps(self, box, point) -> Tuple[float, float]:
        """Distance d'un point à ce cadre : dans le sens de la ligne, en travers."""
        x, y = point
        gaps = max(box.x0 - x, 0, x - box.x1), max(box.y0 - y, 0, y - box.y1)
        return gaps if abs(self.axis[0]) >= abs(self.axis[1]) else gaps[::-1]

    def beside(self, point) -> bool:
        """Ce point est-il à la hauteur du paragraphe, dedans ou dans la marge ?"""
        height = min(self.box.width, self.box.height)
        return self._gaps(self.paragraph, point)[1] <= height / 2

    def distance(self, point) -> tuple:
        """Éloignement, du paragraphe puis de la ligne. Dans la marge d'un titre,
        c'est lui qui est visé, et non le paragraphe suivant, même plus proche."""
        aside, across = self._gaps(self.paragraph, point)
        return (not self.beside(point), aside + 10 * across,
                *self._gaps(self.box, point)[::-1])


def lines(page: "pymupdf.Page") -> List[Line]:
    """Lignes de texte de la page, dans l'ordre de lecture."""
    turn, found = page.rotation_matrix, []
    for block in page.get_text("rawdict", flags=pymupdf.TEXTFLAGS_TEXT)["blocks"]:
        paragraph = pymupdf.Rect(block["bbox"]) * turn
        for line in block["lines"]:
            letters = [(char["c"], pymupdf.Rect(char["bbox"]) * turn)
                       for span in line["spans"] for char in span["chars"]]
            if any(letter.strip() for letter, _box in letters):
                axis = pymupdf.Point(line["dir"]) * turn - pymupdf.Point(0, 0) * turn
                found.append(Line(letters, _around(letters), paragraph, tuple(axis)))
    return found


def _around(letters) -> "pymupdf.Rect":
    boxes = [box for _letter, box in letters]
    return pymupdf.Rect(min(b.x0 for b in boxes), min(b.y0 for b in boxes),
                        max(b.x1 for b in boxes), max(b.y1 for b in boxes))


def _is_near(found: List[Line], start, stop) -> bool:
    """Un geste entre ces deux points touche-t-il du texte ?"""
    area = pymupdf.Rect(start, stop).normalize() + (-1, -1, 1, 1)
    return any(line.beside(start) or line.beside(stop) or line.box.intersects(area)
               for line in found)


def _place(found: List[Line], point) -> Tuple[int, int]:
    """Endroit visé dans le texte : numéro de la ligne, rang de la lettre."""
    number = min(range(len(found)), key=lambda i: found[i].distance(point))
    return number, found[number].before(point)


def select(found: List[Line], start, stop) -> dict:
    """Texte entre deux points de la page, au fil de la lecture, quel que soit le
    sens du geste : {"text": texte, "rects": une zone par ligne}. Vide si le geste
    ne touche pas de texte."""
    start, stop = pymupdf.Point(start), pymupdf.Point(stop)
    if not _is_near(found, start, stop):
        return {"text": "", "rects": []}
    (first, begin), (last, end) = sorted(_place(found, point) for point in (start, stop))
    parts = [line.letters for line in found[first:last + 1]]
    parts[-1] = parts[-1][:end]
    parts[0] = parts[0][begin:]
    parts = [part for part in parts if any(letter.strip() for letter, _box in part)]
    return {"text": "\n".join("".join(letter for letter, _box in part)
                              for part in parts),
            "rects": [_around(part) for part in parts]}


# --------------------------------------------------------------------------- #
#  Recherche
# --------------------------------------------------------------------------- #
_BEFORE, _AFTER = 6, 9                   # mots cités autour de l'expression

#: Écritures différentes d'un même texte. Les traits d'union sont ignorés : celui
#: d'un mot coupé en fin de ligne ne se distingue pas des autres.
_SAME = str.maketrans({
    "’": "'", "‘": "'", "ʼ": "'", "œ": "oe", "Œ": "oe", "æ": "ae", "Æ": "ae",
    **dict.fromkeys("-‐‑‒–—\u00ad")})


def _plain(word: str) -> str:
    """Un mot réduit à ce qui compte pour la recherche : ni majuscule, ni accent,
    ni ligature."""
    letters = unicodedata.normalize("NFKD", word.translate(_SAME))
    return "".join(c for c in letters if not unicodedata.combining(c)).casefold()


class _Word(NamedTuple):
    text: str
    plain: str
    boxes: List[Tuple[tuple, "pymupdf.Rect"]]        # ligne, cadre


def _words(page: "pymupdf.Page") -> List[_Word]:
    """Mots de la page. Coupé en fin de ligne, un mot n'en fait qu'un."""
    words: List[_Word] = []
    for x0, y0, x1, y1, text, block, line, _number in page.get_text("words"):
        boxes = [((block, line), pymupdf.Rect(x0, y0, x1, y1))]
        if words and boxes[0][0] != words[-1].boxes[-1][0] \
                and re.search(r"\w[-‐\u00ad]$", words[-1].text) and re.match(r"\w", text):
            start = words.pop()
            text, boxes = start.text[:-1] + text, start.boxes + boxes
        words.append(_Word(text, _plain(text), boxes))
    return [word for word in words if word.plain]


def _find(words: List[_Word], query: str) -> List[Tuple[int, int]]:
    """Endroits où se trouve cette expression : premier et dernier mots. Les retours
    à la ligne ne comptent pas."""
    wanted = " ".join(filter(None, map(_plain, query.split())))
    text = " ".join(word.plain for word in words)
    at = text.find(wanted) if wanted else -1
    if at < 0:
        return []
    starts = list(accumulate((len(word.plain) + 1 for word in words), initial=0))
    found = []
    while at >= 0:
        end = at + len(wanted)
        found.append((bisect_right(starts, at) - 1, bisect_right(starts, end - 1) - 1))
        at = text.find(wanted, end)
    return found


def _extract(words: List[_Word], first: int, last: int) -> str:
    """Un passage, avec les mots qui l'entourent."""
    begin, end = max(0, first - _BEFORE), min(len(words), last + 1 + _AFTER)
    return ("… " * (begin > 0) + " ".join(word.text for word in words[begin:end])
            + " …" * (end < len(words)))


def locate(page: "pymupdf.Page", query: str) -> Optional[List[list]]:
    """Passages de la page où se trouve cette expression, dans l'ordre de lecture :
    pour chacun, une zone par ligne, telle que la page s'affiche. None si la page
    n'a pas de texte."""
    words, passages = _words(page), []
    if not words:
        return None
    for first, last in _find(words, query):
        zones: dict = {}
        for line, box in (each for word in words[first:last + 1] for each in word.boxes):
            zones[line] = zones[line] | box if line in zones else box
        passages.append([zone * page.rotation_matrix for zone in zones.values()])
    return passages


def search(doc: "pymupdf.Document", query: str,
           progress: Optional[Callable[[float, str], None]] = None) -> dict:
    """Pages où se trouve cette expression, sans égard aux majuscules, aux accents
    ni aux retours à la ligne : {"hits": [{"page", "count", "extract"}, …],
    "has_text": le document contient-il du texte ?}."""
    hits, has_text = [], False
    for page in doc:
        if progress:
            progress(page.number / doc.page_count,
                     f"Page {page.number + 1} sur {doc.page_count}…")
        words = _words(page)
        has_text = has_text or bool(words)
        found = _find(words, query)
        if found:
            hits.append({"page": page.number, "count": len(found),
                         "extract": _extract(words, *found[0])})
    return {"hits": hits, "has_text": has_text}
