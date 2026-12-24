"""
annotations.py
==============
Surlignages, tracés et textes posés sur une page.

Ce sont de vraies annotations PDF : conservées à l'enregistrement, relues par
n'importe quel lecteur. Un marqueur dans leur champ /Subj permet de les
retrouver pour les modifier, les déplacer ou les effacer, une par une ou par
famille, sans toucher à celles d'un autre logiciel.

Toutes les coordonnées reçues et rendues sont celles de la page affichée,
rotation comprise (voir `coords.py`). Les fonctions qui modifient le document
renvoient une valeur fausse lorsqu'elles n'ont rien changé.
"""

from __future__ import annotations

from typing import Iterable, List, Optional

import pymupdf

from . import coords

SUBJECT_HIGHLIGHT = "PDFM:highlight"
SUBJECT_DRAW = "PDFM:draw"
SUBJECT_TEXT = "PDFM:text"

YELLOW = (1.0, 0.85, 0.0)
RED = (0.85, 0.12, 0.12)
BLACK = (0.0, 0.0, 0.0)

#: Polices de base du PDF : aucun fichier à embarquer, rendu identique partout.
TEXT_FONTS = {
    "Helvetica":          "helv",
    "Helvetica gras":     "hebo",
    "Helvetica italique": "heit",
    "Times":              "tiro",
    "Times gras":         "tibo",
    "Times italique":     "tiit",
    "Courier":            "cour",
    "Courier gras":       "cobo",
}

#: Mise en forme d'un texte, sauf indication contraire.
TEXT_STYLE = {"font": "helv", "size": 12.0, "color": BLACK, "fill": None}


# --------------------------------------------------------------------------- #
#  Reconnaître une annotation
# --------------------------------------------------------------------------- #
def family(annot: "pymupdf.Annot") -> Optional[str]:
    """« highlight », « draw » ou « text », None pour l'annotation d'un autre
    logiciel."""
    subject = annot.info.get("subject") or ""
    if subject.startswith(SUBJECT_TEXT):
        return "text"
    if subject == SUBJECT_DRAW:
        return "draw"
    if subject == SUBJECT_HIGHLIGHT:
        return "highlight"
    # Premières versions de l'application : des surlignages, sans marqueur.
    if not subject and annot.type[0] in (pymupdf.PDF_ANNOT_HIGHLIGHT,
                                         pymupdf.PDF_ANNOT_SQUARE):
        return "highlight"
    return None


def _find(page: "pymupdf.Page", xref: int) -> Optional["pymupdf.Annot"]:
    """Annotation de cette page portant ce numéro d'objet, ou None."""
    try:
        return page.load_annot(xref)
    except Exception:                        # PyMuPDF n'a pas d'erreur dédiée
        return None


def _describe(page: "pymupdf.Page", annot: "pymupdf.Annot") -> Optional[dict]:
    """Ce que l'interface a besoin de savoir d'une annotation : numéro, famille,
    cadre affiché, et pour un texte son contenu et sa mise en forme."""
    kind = family(annot)
    if kind is None:
        return None
    info = {"xref": annot.xref, "family": kind,
            "rect": coords.rect_to_view(page, annot.rect), "text": "", **TEXT_STYLE}
    if kind == "text":
        info["text"] = annot.info.get("content") or ""
        info.update(_text_style(annot))
    return info


def annot_at(doc: "pymupdf.Document", index: int, point,
             families: Iterable[str] = ("text", "draw", "highlight")
             ) -> Optional[dict]:
    """Annotation de l'application sous ce point, la dernière posée s'il y en a
    plusieurs."""
    page = doc[index]
    point = coords.to_pdf(page, point)
    found = None
    for annot in page.annots():
        if point in annot.rect and family(annot) in families:
            found = _describe(page, annot)
    return found


# --------------------------------------------------------------------------- #
#  Surlignage et dessin
# --------------------------------------------------------------------------- #
def _finish(annot: "pymupdf.Annot", subject: str, color, fill=None,
            width: Optional[float] = None, wash: bool = False) -> bool:
    """Termine une annotation neuve. `wash` teinte le fond sans masquer ce qu'il
    y a dessous, comme un vrai surligneur."""
    annot.set_colors(stroke=color, fill=fill)
    if width is not None:
        annot.set_border(width=width)
    annot.set_info(subject=subject)
    if wash:
        annot.update(blend_mode=pymupdf.PDF_BM_Multiply, opacity=1.0)
    else:
        annot.update()
    return True


def highlight_zone(doc: "pymupdf.Document", index: int, rect, color=YELLOW) -> str:
    """Surligne les mots de cette zone ou, s'il n'y a pas de texte (image, page
    numérisée), la zone elle-même. Renvoie « texte » ou « zone »."""
    page = doc[index]
    zone = coords.rect_to_pdf(page, rect)
    quads = []
    for word in page.get_text("words"):
        box = pymupdf.Rect(word[:4])
        common = box & zone
        # Un mot est retenu si la zone couvre la moitié de sa hauteur.
        if (not common.is_empty and common.height >= box.height * 0.5
                and common.width >= min(4.0, box.width)):
            quads.append(box.quad)
    if quads:
        _finish(page.add_highlight_annot(quads), SUBJECT_HIGHLIGHT, color)
        return "texte"
    _finish(page.add_rect_annot(zone), SUBJECT_HIGHLIGHT, color, fill=color,
            width=0, wash=True)
    return "zone"


def highlight_stroke(doc: "pymupdf.Document", index: int, points,
                     color=YELLOW, width: float = 14.0) -> bool:
    """Trait de marqueur à main levée : ne demande aucun texte, donc utilisable
    sur une page numérisée."""
    page = doc[index]
    path = _path(page, points)
    if len(path) < 2:
        path.append((path[0][0] + 0.5, path[0][1]))
    return _finish(page.add_ink_annot([path]), SUBJECT_HIGHLIGHT, color,
                   width=width, wash=True)


def highlight_lines(doc: "pymupdf.Document", index: int, rects, color=YELLOW) -> int:
    """Surligne ces zones de texte, une par ligne. Renvoie leur nombre."""
    page = doc[index]
    quads = [coords.rect_to_pdf(page, rect).quad for rect in rects]
    if quads:
        _finish(page.add_highlight_annot(quads), SUBJECT_HIGHLIGHT, color)
    return len(quads)


def add_drawing(doc: "pymupdf.Document", index: int, kind: str, points,
                color=RED, width: float = 2.0, fill=None) -> bool:
    """Tracé : « ink » (main levée), « line », « arrow », « rect » ou
    « ellipse ». `fill` remplit les formes fermées et la pointe des flèches."""
    page = doc[index]
    path = _path(page, points)
    if kind == "ink":
        annot, fill = page.add_ink_annot([path]), None
    elif kind in ("line", "arrow"):
        annot = page.add_line_annot(path[0], path[-1])
        if kind == "arrow":
            annot.set_line_ends(pymupdf.PDF_ANNOT_LE_NONE,
                                pymupdf.PDF_ANNOT_LE_CLOSED_ARROW)
        else:
            fill = None
    else:
        rect = pymupdf.Rect(path[0], path[-1]).normalize()
        if rect.width < 1 or rect.height < 1:
            return False
        annot = (page.add_circle_annot(rect) if kind == "ellipse"
                 else page.add_rect_annot(rect))
    return _finish(annot, SUBJECT_DRAW, color, fill=fill, width=max(0.5, width))


def add_check_mark(doc: "pymupdf.Document", index: int, rect, color=RED,
                   width: float = 2.0) -> bool:
    """Coche dessinée dans ce rectangle, pour une case imprimée. C'est un tracé
    ordinaire, déplaçable et effaçable comme les autres."""
    page = doc[index]
    box = coords.rect_to_pdf(page, rect)
    if box.width < 3 or box.height < 3:
        box = pymupdf.Rect(box.x0, box.y0, box.x0 + 14, box.y0 + 14) & page.rect
    path = [(box.x0 + box.width * x, box.y0 + box.height * y)
            for x, y in ((0.12, 0.55), (0.40, 0.86), (0.90, 0.14))]
    return _finish(page.add_ink_annot([path]), SUBJECT_DRAW, color,
                   width=max(1.0, width))


def _path(page: "pymupdf.Page", points) -> List[tuple]:
    """Points affichés en coordonnées internes, sans ceux qui se confondent :
    même rendu, fichier plus léger."""
    path: List[tuple] = []
    for point in points:
        x, y = coords.to_pdf(page, point)
        if not path or abs(x - path[-1][0]) > 0.4 or abs(y - path[-1][1]) > 0.4:
            path.append((x, y))
    return path


# --------------------------------------------------------------------------- #
#  Texte
# --------------------------------------------------------------------------- #
def add_text_box(doc: "pymupdf.Document", index: int, origin, text: str,
                 **style) -> Optional[dict]:
    """Pose un texte dont `origin` est le coin haut gauche. Son cadre s'ajuste au
    contenu et reste dans la page. `style` : font, size, color, fill (voir
    `TEXT_STYLE`). Renvoie la description de l'annotation."""
    text = text.strip("\n")
    if not text.strip():
        return None
    page, style = doc[index], {**TEXT_STYLE, **style}
    width, height = _text_size(text, style["font"], style["size"])
    sheet = page.rect
    x = min(max(origin[0], sheet.x0), max(sheet.x0, sheet.x1 - width))
    y = min(max(origin[1], sheet.y0), max(sheet.y0, sheet.y1 - height))
    rect = coords.rect_to_pdf(page, (x, y, x + width, y + height))
    return _describe(page, _write_text(page, rect, text, style))


def update_text_box(doc: "pymupdf.Document", index: int, xref: int, text: str,
                    origin=None, **style) -> Optional[dict]:
    """Remplace un texte, au même endroit sauf si `origin` en donne un autre.
    L'annotation est refaite, son numéro change."""
    page = doc[index]
    annot = _find(page, xref)
    if annot is None:
        return None
    origin = origin or coords.rect_to_view(page, annot.rect).tl
    page.delete_annot(annot)
    return add_text_box(doc, index, origin, text, **style)


def _text_size(text: str, font: str, size: float) -> tuple:
    """Largeur et hauteur du cadre qu'il faut à un texte."""
    lines = text.splitlines()
    width = max(pymupdf.get_text_length(line or " ", fontname=font, fontsize=size)
                for line in lines)
    return width + size * 1.2, len(lines) * size * 1.3 + size * 0.7


def _write_text(page: "pymupdf.Page", rect, text: str, style: dict
                ) -> "pymupdf.Annot":
    """Annotation de texte, dont le marqueur retient la mise en forme : c'est ce
    qui permet de la modifier plus tard sans rien perdre."""
    annot = page.add_freetext_annot(
        rect, text, fontname=style["font"], fontsize=style["size"],
        text_color=style["color"], fill_color=style["fill"], border_width=0,
        rotate=page.rotation)
    colors = ["-" if color is None else ",".join(f"{part:.3f}" for part in color)
              for color in (style["color"], style["fill"])]
    annot.set_info(subject="|".join(
        [SUBJECT_TEXT, style["font"], f"{style['size']:g}", *colors]))
    annot.update()
    return annot


def _text_style(annot: "pymupdf.Annot") -> dict:
    """Mise en forme retenue par le marqueur, celle par défaut s'il est abîmé."""
    def color(raw: str) -> Optional[tuple]:
        return None if raw == "-" else tuple(float(part) for part in raw.split(","))
    try:
        _marker, font, size, ink, fill = annot.info["subject"].split("|")
        style = {"font": font, "size": float(size), "color": color(ink),
                 "fill": color(fill)}
    except ValueError:
        return dict(TEXT_STYLE)
    return style if font in TEXT_FONTS.values() else {**style, "font": "helv"}


# --------------------------------------------------------------------------- #
#  Déplacer, modifier, effacer
# --------------------------------------------------------------------------- #
def move_annot(doc: "pymupdf.Document", index: int, xref: int,
               dx: float, dy: float) -> Optional[dict]:
    """Déplace une annotation. Elle est refaite plus loin, son numéro change :
    la description renvoyée est celle de la nouvelle. None si elle ne peut pas
    être déplacée."""
    page = doc[index]
    annot = _find(page, xref)
    copy = annot and _shifted_copy(page, annot, coords.shift_to_pdf(page, dx, dy))
    if not copy:
        return None
    page.delete_annot(annot)
    return _describe(page, copy)


def _shifted_copy(page: "pymupdf.Page", annot: "pymupdf.Annot", shift
                  ) -> Optional["pymupdf.Annot"]:
    """Copie décalée, ou None pour une annotation d'une autre sorte."""
    if annot.type[0] == pymupdf.PDF_ANNOT_FREE_TEXT:
        return _write_text(page, annot.rect + (*shift, *shift), annot.info["content"],
                           _text_style(annot))
    copy = _shifted_shape(page, annot, shift)
    if copy:
        copy.set_colors(stroke=annot.colors["stroke"] or None,
                        fill=annot.colors["fill"] or None)
        copy.set_border(width=_width(annot))
        copy.set_info(subject=annot.info["subject"])
        copy.update(blend_mode=annot.blendmode, opacity=_opacity(annot))
    return copy


def _shifted_shape(page: "pymupdf.Page", annot: "pymupdf.Annot", shift
                   ) -> Optional["pymupdf.Annot"]:
    """La même forme, décalée. Un tracé ou un surlignage n'a pas de rectangle que
    l'on pourrait simplement déplacer, seulement des sommets."""
    kind, points = annot.type[0], annot.vertices or []

    def moved(point) -> tuple:
        return point[0] + shift.x, point[1] + shift.y

    if kind == pymupdf.PDF_ANNOT_INK:
        return page.add_ink_annot([[moved(p) for p in stroke] for stroke in points])
    if kind == pymupdf.PDF_ANNOT_LINE:
        copy = page.add_line_annot(moved(points[0]), moved(points[-1]))
        if annot.line_ends:
            copy.set_line_ends(*annot.line_ends)
        return copy
    if kind == pymupdf.PDF_ANNOT_HIGHLIGHT:
        return page.add_highlight_annot(
            [pymupdf.Quad([moved(p) for p in points[i:i + 4]])
             for i in range(0, len(points), 4)])
    draw = {pymupdf.PDF_ANNOT_CIRCLE: page.add_circle_annot,
            pymupdf.PDF_ANNOT_SQUARE: page.add_rect_annot}.get(kind)
    return draw and draw(annot.rect + (*shift, *shift))


def _width(annot: "pymupdf.Annot") -> float:
    """Épaisseur du trait. Un surlignage de texte n'en a pas."""
    return max(0.0, annot.border.get("width", 0.0))


def _opacity(annot: "pymupdf.Annot") -> float:
    return 1.0 if annot.opacity is None or annot.opacity < 0 else annot.opacity


def annot_style(doc: "pymupdf.Document", index: int, xref: int) -> Optional[dict]:
    """Couleur, remplissage et épaisseur d'un tracé ou d'un surlignage."""
    page = doc[index]
    annot = _find(page, xref)
    if annot is None:
        return None

    def rounded(color) -> Optional[tuple]:
        # Le PDF arrondit : 0,85 se relit 0,8500000238, qui ne correspondrait
        # plus à la couleur proposée dans les menus.
        return tuple(round(part, 3) for part in color) if color else None

    return {"color": rounded(annot.colors["stroke"]),
            "fill": rounded(annot.colors["fill"]),
            "width": round(_width(annot), 2)}


def set_annot_style(doc: "pymupdf.Document", index: int, xref: int, color=None,
                    width: Optional[float] = None, fill=False) -> bool:
    """Change les attributs d'un tracé ou d'un surlignage. `fill` : une couleur,
    None pour retirer le remplissage, False pour ne pas y toucher."""
    page = doc[index]
    annot = _find(page, xref)
    if annot is None:
        return False
    # Pour PyMuPDF, None veut dire « ne rien changer » et [] « aucune couleur ».
    annot.set_colors(stroke=color, fill=None if fill is False else fill or [])
    if width is not None:
        annot.set_border(width=width)
    annot.update(blend_mode=annot.blendmode, opacity=_opacity(annot))
    return True


def delete_annot(doc: "pymupdf.Document", index: int, xref: int) -> bool:
    page = doc[index]
    annot = _find(page, xref)
    if annot is None:
        return False
    page.delete_annot(annot)
    return True


def remove_annots(doc: "pymupdf.Document", indices: Iterable[int],
                  families: Iterable[str]) -> int:
    """Efface de ces pages les annotations de ces familles. Renvoie leur nombre."""
    removed = 0
    for index in indices:
        page = doc[index]
        annot = page.first_annot
        while annot:
            if family(annot) in families:
                annot = page.delete_annot(annot)     # renvoie la suivante
                removed += 1
            else:
                annot = annot.next
    return removed
