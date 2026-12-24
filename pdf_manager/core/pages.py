"""
pages.py
========
Pages d'un document : pivoter, déplacer, supprimer, copier, découper, fusionner.

Ces opérations agissent dans le document lui-même au lieu d'en reconstruire un
autre avec ses pages : signets, liens, champs, pièces jointes, étiquettes et
métadonnées restent donc en place.
"""

from __future__ import annotations

import os
import re
from typing import Iterable, List, Optional, Sequence, Tuple

import pymupdf

from . import document


def rotate(doc: "pymupdf.Document", indices: Iterable[int], angle: int) -> int:
    """Pivote ces pages (positions à partir de 0) de 90, 180 ou 270 degrés
    dans le sens horaire, en plus de leur rotation actuelle. Renvoie leur
    nombre."""
    indices = list(indices)
    for index in indices:
        page = doc[index]
        page.set_rotation((page.rotation + angle) % 360)
    return len(indices)


def move(doc: "pymupdf.Document", indices: Iterable[int], position: int) -> List[int]:
    """Déplace ces pages, dans leur ordre, juste avant `position` (le nombre de
    pages pour la fin). Renvoie leurs nouvelles positions, ou une liste vide si
    le document est déjà dans cet ordre."""
    count = doc.page_count
    moving = sorted({i for i in indices if 0 <= i < count})
    position = max(0, min(position, count))
    first = position - sum(1 for i in moving if i < position)
    target = list(range(first, first + len(moving)))
    if moving == target:
        return []
    ahead = [i for i in moving if i < position]
    for done, index in enumerate(ahead):
        doc.move_page(index - done, position if position < count else -1)
    for done, index in enumerate(moving[len(ahead):]):
        if index != position + done:
            doc.move_page(index, position + done)
    return target


def delete(doc: "pymupdf.Document", indices: Iterable[int]) -> int:
    """Supprime ces pages, sans rien laisser de leur contenu dans le fichier.
    Renvoie leur nombre.

    Une page retirée reste souvent désignée ailleurs (balisage d'accessibilité,
    destinations nommées, formulaire) : elle serait enregistrée, invisible mais
    lisible. La page et ses annotations sont donc vidées à la source."""
    count = doc.page_count
    doomed = sorted({i for i in indices if 0 <= i < count})
    if not doomed:
        return 0
    dead = [page - 1 in doomed for _level, _title, page in doc.get_toc()]
    # Un même objet sert parfois à plusieurs pages (un lien répété en en-tête) :
    # seul ce qui n'appartient qu'aux pages retirées est vidé.
    kept = {doc.page_xref(i) for i in range(count) if i not in doomed}
    sheets = {doc.page_xref(i) for i in doomed} - kept
    items = _annotations(doc, sheets) - _annotations(doc, kept)
    doc.delete_pages(doomed)
    catalog = doc.pdf_catalog()
    for key in ("AcroForm/Fields", "AcroForm/CO"):
        _prune_references(doc, catalog, key, items)
    for xref in _tagged_elements(doc, sheets):
        parent = doc.xref_get_key(xref, "P")[1]
        doc.update_object(xref, f"<</Type/StructElem/S/NonStruct/P {parent}>>")
    for xref in sheets | items:
        doc.update_object(xref, "<<>>")
    if any(dead):
        _prune_bookmarks(doc, dead)
    return len(doomed)


def _references(text: str) -> List[int]:
    """Numéros des objets cités par « [12 0 R 15 0 R] »."""
    return [int(number) for number in re.findall(r"(\d+) \d+ R", text)]


def _listed(doc: "pymupdf.Document", owner: int, key: str) -> Optional[List[int]]:
    """Objets d'une liste, qu'elle soit écrite sur place ou rangée dans son
    propre objet. None s'il n'y a pas de liste."""
    kind, value = doc.xref_get_key(owner, key)
    if kind == "xref":
        value = doc.xref_object(_references(value)[0], compressed=True)
    elif kind != "array":
        return None
    return _references(value)


def _annotations(doc: "pymupdf.Document", sheets: set) -> set:
    """Annotations, liens et champs portés par ces pages."""
    return {xref for sheet in sheets for xref in _listed(doc, sheet, "Annots") or ()}


def _prune_references(doc: "pymupdf.Document", owner: int, key: str, gone: set) -> bool:
    """Retire d'une liste de champs, et de leurs sous-champs, ceux de `gone`.
    Renvoie False si la liste est devenue vide."""
    listed = _listed(doc, owner, key)
    if listed is None:
        return True                          # champ sans sous-champ
    kept = [xref for xref in listed
            if xref not in gone and _prune_references(doc, xref, "Kids", gone)]
    if kept != listed:
        doc.xref_set_key(owner, key, "[" + " ".join(f"{x} 0 R" for x in kept) + "]")
    return bool(kept)


def _tagged_elements(doc: "pymupdf.Document", sheets: set) -> List[int]:
    """Éléments du balisage d'accessibilité qui décrivent ces pages : leur texte
    de remplacement répète parfois le contenu."""
    if doc.xref_get_key(doc.pdf_catalog(), "StructTreeRoot")[0] == "null":
        return []
    found = []
    for xref in range(1, doc.xref_length()):
        kind, value = doc.xref_get_key(xref, "Pg")
        if kind == "xref" and _references(value)[0] in sheets:
            if doc.xref_get_key(xref, "P")[0] == "xref":
                found.append(xref)
    return found


def _prune_bookmarks(doc: "pymupdf.Document", dead: Sequence[bool]) -> None:
    """Retire les signets devenus sans page. Celui qui chapeaute encore des
    pages présentes reste, et mène à la première d'entre elles."""
    kept: list = []                      # de la fin vers le début
    for (level, title, page, target), lost in zip(
            reversed(doc.get_toc(simple=False)), reversed(dead)):
        if lost:
            if not kept or kept[-1][0] <= level:
                continue
            page = kept[-1][2]
            target = {"kind": pymupdf.LINK_GOTO, "page": page - 1,
                      "to": pymupdf.Point(0, 0), "zoom": 0,
                      "collapse": target.get("collapse", False)}
        kept.append([level, title, page, target])
    doc.set_toc(kept[::-1])


def copy(doc: "pymupdf.Document", indices: Iterable[int]) -> bytes:
    """Ces pages, dans l'ordre donné, en un document autonome."""
    with pymupdf.open() as out:
        for index in indices:
            out.insert_pdf(doc, from_page=index, to_page=index)
        return out.tobytes(garbage=2, deflate=True)


def paste(doc: "pymupdf.Document", data: bytes, position: int) -> int:
    """Insère des pages copiées avant `position`. Renvoie leur nombre."""
    with pymupdf.open(stream=data, filetype="pdf") as source:
        doc.insert_pdf(source, start_at=position)
        return source.page_count


def split(doc: "pymupdf.Document", cut: int, password: str = "") -> List[bytes]:
    """Deux documents : les pages avant `cut`, puis les suivantes. Chacun garde
    la protection, les métadonnées, les pièces jointes et ses signets."""
    data = document.snapshot(doc)
    parts = []
    for removed in (range(cut, doc.page_count), range(cut)):
        with document.open_bytes(data, password) as part:
            delete(part, removed)
            parts.append(document.to_bytes(part))
    return parts


# --------------------------------------------------------------------------- #
#  Fusion
# --------------------------------------------------------------------------- #
def merge(sources: Sequence[Tuple[str, "pymupdf.Document"]]) -> bytes:
    """Réunit des documents nommés en un seul, dans l'ordre donné.

    Chaque document devient un signet qui porte son nom et contient ses propres
    signets. Pièces jointes et étiquettes de pages suivent ; titre et auteur
    sont ceux du premier."""
    with pymupdf.open() as merged:
        bookmarks: list = []
        labels: list = []
        for name, source in sources:
            offset = merged.page_count
            merged.insert_pdf(source)
            bookmarks.append([1, name, offset + 1])
            bookmarks += _shifted_bookmarks(source, offset)
            labels.append((offset, source.get_page_labels()))
            _copy_attachments(source, merged)
        first = sources[0][1].metadata or {}
        merged.set_metadata({key: first.get(key) or ""
                             for key in ("title", "author", "subject", "keywords")})
        merged.set_toc(bookmarks)
        if any(rules for _offset, rules in labels):
            merged.set_page_labels(_shifted_labels(labels))
        return document.to_bytes(merged)


def _shifted_bookmarks(source: "pymupdf.Document", offset: int) -> list:
    """Signets d'un document fusionné, un niveau plus bas et décalés."""
    shifted, floor = [], 1
    for level, title, page, target in source.get_toc(simple=False):
        if target.get("kind") == pymupdf.LINK_GOTO and page > 0:
            page += offset
            target = {**target, "page": page - 1}
        # Un niveau sauté rendrait la table des signets invalide.
        floor = min(level + 1, floor + 1)
        shifted.append([floor, title, page, target])
    return shifted


def _shifted_labels(labels: list) -> list:
    """Étiquettes de pages réunies ; un document sans étiquettes est numéroté."""
    plain = {"startpage": 0, "prefix": "", "style": "D", "firstpagenum": 1}
    return [{**rule, "startpage": rule["startpage"] + offset}
            for offset, rules in labels for rule in (rules or [plain])]


def _copy_attachments(source: "pymupdf.Document", merged: "pymupdf.Document") -> None:
    """Pièces jointes, renommées « note (2).txt » si le nom est déjà pris."""
    for name in source.embfile_names():
        taken = merged.embfile_names()
        base, extension = os.path.splitext(name)
        free, number = name, 2
        while free in taken:
            free, number = f"{base} ({number}){extension}", number + 1
        info = source.embfile_info(name)
        merged.embfile_add(free, source.embfile_get(name),
                           filename=info.get("filename") or name,
                           ufilename=info.get("ufilename") or name,
                           desc=info.get("description") or "")
