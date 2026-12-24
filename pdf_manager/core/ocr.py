"""
ocr.py
======
Reconnaissance de texte par Tesseract, livré avec l'application.

Les pages sont lues plusieurs à la fois, chacune par son propre moteur. Leur
image passe par l'entrée standard : aucune copie d'un document n'est écrite sur
le disque. Le texte lu est ensuite posé sur la page par `ocr_layer.py`.

API : `is_available()`, `recognise()` et `remark()`.
"""

from __future__ import annotations

import math
import os
import shutil
import subprocess
from collections import deque
from concurrent.futures import ThreadPoolExecutor
from itertools import chain
from typing import Callable, Dict, Iterable, Iterator, List, NamedTuple, Optional, Tuple
from xml.etree import ElementTree

import pymupdf

from . import files, languages
from .ocr_layer import Layer, Line

MISSING_ENGINE = ("Moteur Tesseract introuvable. Placez-le dans le dossier "
                  "« tesseract » (voir README) ou installez Tesseract-OCR.")

_ZOOM = 2.5                              # 180 points par pouce : plus n'apporte rien
_MAX_PIXELS = 40_000_000                 # un plan A0 est lu un peu moins finement
_ENGINES = max(1, min(8, (os.cpu_count() or 2) // 2))    # moteurs en même temps
_SAMPLE = 3                              # pages lues pour trouver la langue
_SURE = 30                               # sur 100 : en dessous, le mot est écarté
_WELL_READ = 60                          # sur 100 : en dessous, essayer d'autres sens


def find_engine() -> Optional[str]:
    """Chemin de tesseract.exe : celui livré avec l'application, sinon celui qui
    est installé sur le poste."""
    for path in (os.path.join(files.app_folder(), "tesseract", "tesseract.exe"),
                 r"C:\Program Files\Tesseract-OCR\tesseract.exe"):
        if os.path.isfile(path):
            return path
    return shutil.which("tesseract")


def is_available() -> bool:
    return find_engine() is not None


# --------------------------------------------------------------------------- #
#  Pages à lire
# --------------------------------------------------------------------------- #
def _printed_words(page: "pymupdf.Page") -> List["pymupdf.Rect"]:
    """Emplacement des mots déjà présents dans la page, hors annotations."""
    content = page.get_displaylist(annots=False).get_textpage(0)
    return [pymupdf.Rect(word[:4]) for word in pymupdf.TextPage(content).extractWORDS()]


def _is_unread(page: "pymupdf.Page") -> bool:
    """La page porte-t-elle du texte qui n'existe qu'en image ? C'est le cas si elle
    n'a aucun mot, ou si c'est un scan auquel on a seulement ajouté un tampon ou un
    numéro. Un scan qui a déjà du texte invisible est passé par un OCR."""
    if not _printed_words(page):
        return True
    images = sum(abs(pymupdf.Rect(image["bbox"])) for image in page.get_image_info())
    return images > abs(page.rect) / 2 and not any(
        span["type"] == 3 for span in page.get_texttrace())


def lacks_text(doc: "pymupdf.Document") -> bool:
    """Le document est-il à passer à l'OCR ? D'après trois pages, au début, au milieu
    et à la fin : tout lire serait long, et une couverture n'est souvent qu'une image."""
    return all(_is_unread(doc[number])
               for number in {0, doc.page_count // 2, doc.page_count - 1})


def _photograph(page: "pymupdf.Page", angle: int) -> Tuple[bytes, "pymupdf.Matrix"]:
    """Image de la page tournée de cet angle, et comment revenir de ses pixels à la
    page affichée. Les mots déjà présents y sont effacés : ils seraient doublés."""
    scale = min(_ZOOM, math.sqrt(_MAX_PIXELS / abs(page.rect)))
    zoom = pymupdf.Matrix(scale, scale).prerotate(angle)
    image = page.get_displaylist(annots=False).get_pixmap(
        matrix=zoom, colorspace=pymupdf.csGRAY, alpha=False)
    for box in _printed_words(page):
        image.set_rect((box * zoom).irect, (255,))
    # Non compressée : préparer une image compressée prendrait dix fois plus de
    # temps, et une seule page à la fois peut l'être.
    return image.tobytes("pgm"), pymupdf.Matrix(1, 0, 0, 1, image.x, image.y) * ~zoom


# --------------------------------------------------------------------------- #
#  Lecture
# --------------------------------------------------------------------------- #
class _Reading(NamedTuple):
    """Ce que le moteur a lu sur une page."""
    page: int
    lines: List[Line]
    quality: float                       # confiance moyenne, sur 100

    def text(self) -> str:
        return " ".join(word[0] for line in self.lines for word in line.words)


class _Reader:
    """Lit les pages d'un document. Le document n'est touché que par le fil qui
    appelle `read` : seuls les moteurs travaillent en parallèle."""

    def __init__(self, doc: "pymupdf.Document", pool: ThreadPoolExecutor,
                 models: str, codes: List[str]):
        self._doc = doc
        self._pool = pool
        self._command = [find_engine(), "stdin", "stdout", "-l", "+".join(codes),
                         "--dpi", str(round(72 * _ZOOM)),
                         "-c", "tessedit_create_hocr=1"]
        # Un fil par moteur : ils sont plusieurs à se partager les processeurs.
        self._environment = {**os.environ, "TESSDATA_PREFIX": models,
                             "OMP_THREAD_LIMIT": "1"}

    def read(self, pages: Iterable[int]) -> Iterator[_Reading]:
        """Texte de ces pages, dans l'ordre. Une page mal lue a peut-être été
        numérisée à l'envers ou de côté : le meilleur des quatre sens est gardé."""
        for reading in self._scan((page, 0) for page in pages):
            if reading.quality < _WELL_READ:
                turned = self._scan((reading.page, angle) for angle in (90, 180, 270))
                reading = max([reading, *turned], key=lambda each: each.quality)
            yield reading

    def _scan(self, views: Iterable[Tuple[int, int]]) -> Iterator[_Reading]:
        waiting: deque = deque()
        for page, angle in views:
            image, to_page = _photograph(self._doc[page], angle)
            waiting.append((page, to_page, self._pool.submit(self._run, image)))
            if len(waiting) > _ENGINES:      # sans garder trop d'images en mémoire
                yield self._result(*waiting.popleft())
        while waiting:
            yield self._result(*waiting.popleft())

    def _run(self, image: bytes) -> str:
        done = subprocess.run(self._command, input=image, capture_output=True,
                              env=self._environment,
                              creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
        if done.returncode:
            detail = done.stderr.decode("utf-8", "replace").strip()
            raise RuntimeError(f"Le moteur OCR a échoué : {detail[-300:]}")
        return done.stdout.decode("utf-8", "replace")

    @staticmethod
    def _result(page: int, to_page: "pymupdf.Matrix", job) -> _Reading:
        return _Reading(page, *_parse(job.result(), to_page))


def _facts(element) -> Dict[str, List[float]]:
    """Mesures d'un élément : « bbox 10 20 95 40; x_wconf 96 »."""
    fields = [field.split() for field in element.get("title").split(";")]
    return {name: [float(value) for value in values] for name, *values in fields}


def _parse(hocr: str, to_page: "pymupdf.Matrix") -> Tuple[List[Line], float]:
    """Lignes décrites par Tesseract (format hOCR), et confiance moyenne par lettre."""
    lines, letters, trust = [], 0, 0.0
    for span in ElementTree.fromstring(hocr).iter("{http://www.w3.org/1999/xhtml}span"):
        if span.get("class") != "ocrx_word":
            words = [("".join(word.itertext()).strip(), _facts(word)) for word in span]
            letters += sum(len(text) for text, _word in words)
            line, sure = _parse_line(_facts(span), words, to_page)
            trust += sure
            if line:
                lines.append(line)
    return lines, trust / letters if letters else 0.0


def _parse_line(line: Dict[str, List[float]], words: List[Tuple[str, dict]],
                to_page: "pymupdf.Matrix") -> Tuple[Optional[Line], float]:
    """Une ligne sans ses mots incertains, et la confiance cumulée de ses lettres.
    Plus haute que large, elle est écartée et ne vaut rien : la page est de côté."""
    # Texte écrit de bas en haut dans une marge : les mesures sont redressées.
    turn = pymupdf.Matrix(line.get("textangle", [0])[0])
    left, top, right, bottom = pymupdf.Rect(line["bbox"]) * turn
    height = line["x_size"][0]
    if not height > 0 or (bottom - top > right - left
                          and sum(len(text) for text, _word in words) > 2):
        return None, 0.0
    trust = sum(word["x_wconf"][0] * len(text) for text, word in words)
    boxes = [(text, pymupdf.Rect(word["bbox"]) * turn) for text, word in words
             if text and word["x_wconf"][0] >= _SURE]
    kept = [(text, box.x0 - left, box.x1 - left) for text, box in boxes if box.width > 0]
    if not kept:
        return None, trust
    # La ligne de base monte ou descend si la page est de travers. Le texte est posé
    # sous elle, à la profondeur des jambages (p, q, g).
    slope, offset = line.get("baseline", (0, 0))
    place = pymupdf.Matrix(1, slope, slope, -1, left,
                           bottom + offset + line["x_descenders"][0])
    return Line(kept, height, place * ~turn * to_page), trust


# --------------------------------------------------------------------------- #
#  Document entier
# --------------------------------------------------------------------------- #
def _delivered_models(report: Callable[[float, str], None], download: bool
                      ) -> Tuple[str, List[str]]:
    """Dossier des modèles livrés avec l'application, et leurs codes."""
    folder = languages.prepare(languages.DEFAULT, report, download)
    codes = languages.present(folder, languages.DEFAULT)
    if not codes:
        raise RuntimeError(
            "Aucun modèle de langue disponible.\nPlacez eng.traineddata et "
            f"fra.traineddata dans :\n{folder}\npuis relancez l'OCR.")
    return folder, codes


def _write_down(doc: "pymupdf.Document", readings: Iterable[_Reading], total: int,
                report: Callable[[float, str], None]) -> int:
    """Pose sur chaque page le texte qui y a été lu. Renvoie le nombre de mots."""
    layer, words = Layer(doc), 0
    for done, reading in enumerate(readings, 1):
        words += sum(len(line.words) for line in reading.lines)
        report(done / total, f"{done} page(s) lue(s) sur {total}…")
        if reading.lines:
            layer.add(doc[reading.page], reading.lines)
    return words


def recognise(doc: "pymupdf.Document",
              progress: Optional[Callable[[float, str], None]] = None,
              download: bool = True) -> dict:
    """Ajoute au document le texte de ses pages numérisées ; les autres restent
    telles quelles. `progress` reçoit la part faite (0 à 1) et un message. Un modèle
    de langue manquant est téléchargé, sauf si `download` est faux.

    Renvoie {"pages": pages lues, "words": mots ajoutés, "language": langue,
    "missing": langue dont le modèle n'a pas pu être obtenu}."""
    if not is_available():
        raise RuntimeError(MISSING_ENGINE)
    report = progress or (lambda _done, _message: None)
    pages = [page.number for page in doc if _is_unread(page)]
    result = {"pages": len(pages), "words": 0, "language": "", "missing": ""}
    if not pages:
        return result
    report(0.0, "Détection de la langue…")
    folder, codes = _delivered_models(report, download)
    with ThreadPoolExecutor(_ENGINES) as pool:
        reader = _Reader(doc, pool, folder, codes)
        sample = list(reader.read(pages[:_SAMPLE]))
        found = languages.detect(" ".join(reading.text() for reading in sample))
        if found:
            result["language"] = languages.LANGUAGES[found].name
        if found and found not in codes:
            folder = languages.prepare([found, *codes], report, download)
            if languages.present(folder, [found]):
                reader, sample = _Reader(doc, pool, folder, [found, codes[0]]), []
            else:
                result["missing"] = result["language"]
        readings = chain(sample, reader.read(pages[len(sample):]))
        result["words"] = _write_down(doc, readings, len(pages), report)
    return result


def remark(result: dict) -> str:
    """Ce qu'il faut dire à l'utilisateur d'un résultat de `recognise`. Vide si tout
    s'est passé comme prévu."""
    if not result["pages"]:
        return "déjà cherchable, toutes les pages contiennent du texte."
    if not result["words"]:
        return "aucun texte reconnu (pages vides, photos ou écriture manuscrite)."
    if result["missing"]:
        return (f"document en {result['missing']}, lu sans le modèle de cette langue, "
                "qui n'a pas pu être téléchargé. Le texte est moins fiable.")
    return ""
