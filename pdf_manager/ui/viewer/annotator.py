"""
annotator.py
============
Du geste sur la page à l'annotation dans le document.

Un seul outil est actif à la fois. Sans outil, les clics sélectionnent les pages.
"""

from __future__ import annotations

from typing import Iterable, List, Optional

import pymupdf
from PySide6.QtCore import QObject, Signal
from PySide6.QtWidgets import QApplication, QDialog

from ...core import annotations, forms, text_layer
from .. import dialogs
from . import tools
from .continuous import ContinuousView
from .dialogs import ShapeDialog, TextDialog
from .session import Session

#: Famille d'annotation : nom, désignation, et nom courant dans les effacements.
FAMILIES = {
    "highlight": ("Surlignage", "ce surlignage", "surlignage"),
    "draw": ("Tracé", "ce tracé", "dessin"),
    "text": ("Texte", "ce texte", "texte"),
}


class Annotator(QObject):
    toolChanged = Signal(object)             # outil actif, ou None
    message = Signal(str)

    def __init__(self, session: Session, view: ContinuousView,
                 settings: tools.ToolSettings):
        super().__init__(view)
        self._session, self._view, self._settings = session, view, settings
        self.tool: Optional[str] = None
        self.picked: Optional[dict] = None           # annotation reprise, et sa page
        self.selection: Optional[dict] = None        # texte du document sélectionné
        self._lines: list = []                       # texte de la page, pendant le geste
        self._uses = {
            tools.PICK: self._move_picked,
            tools.TEXT_SELECT: self._announce_selection,
            tools.HIGHLIGHT: self._highlight,
            tools.MARKER: self._mark,
            tools.TEXT: self._use_text,
            tools.CHECK: self._check,
            **dict.fromkeys(tools.DRAWINGS, self._draw),
        }
        view.strokeStarted.connect(self._start)
        view.strokeMoved.connect(self._move)
        view.strokeEnded.connect(self._end)
        view.doubleClicked.connect(self._edit_at)
        view.menuRequested.connect(self._show_menu)
        settings.changed.connect(self._refresh_tool)
        session.replaced.connect(self.release)       # numéros d'objets périmés

    # ----------------------------------------------------------- outils --
    def set_tool(self, tool: Optional[str]):
        self.tool = tool
        # Une sélection n'a de sens que dans l'outil qui l'a produite.
        if tool != tools.PICK:
            self.picked = None
        if tool != tools.TEXT_SELECT:
            self.selection = None
        self._show_marks()
        self._refresh_tool()
        self.toolChanged.emit(tool)
        if tool:
            self.message.emit(tools.HINTS[tool] + "   (Échap : quitter l'outil)")

    def _refresh_tool(self):
        self._view.set_tool(self.tool, self._settings.pen(self.tool))

    def release(self) -> bool:
        """Lâche l'annotation reprise et le texte sélectionné. Renvoie False s'il
        n'y en avait pas."""
        held = bool(self.picked or self.selection)
        self.picked = self.selection = None
        self._show_marks()
        return held

    def _show_marks(self):
        marks = {}
        if self.picked:
            marks[self.picked["page"]] = self.picked["rect"], ()
        if self.selection:
            marks[self.selection["page"]] = None, self.selection["rects"]
        self._view.set_marks(marks)

    # ----------------------------------------------------------- gestes --
    def _start(self, page: int, point):
        if self.tool == tools.PICK:
            self._pick(page, point)
        elif self.tool == tools.TEXT_SELECT:
            self.release()
            self._lines = text_layer.lines(self._session.doc[page])

    def _move(self, page: int, start, point):
        if self.tool == tools.TEXT_SELECT:           # montrée au fil du geste
            self.selection = {"page": page,
                              **text_layer.select(self._lines, start, point)}
            self._show_marks()

    def _end(self, page: int, points: List["pymupdf.Point"]):
        shift = points[-1] - points[0]
        self._uses[self.tool](page, points, max(abs(shift.x), abs(shift.y)))

    def _annotate(self, page: int, message: str, action, *args, tip: str = "",
                  **options):
        """Applique `action(doc, page, …)` et l'annonce, avec un conseil éventuel."""
        if self._session.edit(lambda doc: action(doc, page, *args, **options), page):
            self.message.emit(f"{message} (page {page + 1}).{tip}")

    # ----------------------------------------------- surligner et dessiner --
    def _highlight(self, page: int, points, _moved):
        zone = pymupdf.Rect(points[0], points[-1]).normalize()
        if zone.width >= 2 and zone.height >= 2:
            kind = self._session.edit(lambda doc: annotations.highlight_zone(
                doc, page, zone, self._settings.highlight_color), page)
            done = "Texte surligné" if kind == "texte" else "Zone surlignée"
            self.message.emit(f"{done} (page {page + 1}).")

    def _mark(self, page: int, points, moved: float):
        if moved >= 2:
            self._annotate(page, "Trait de marqueur ajouté",
                           annotations.highlight_stroke, points,
                           self._settings.highlight_color, self._settings.marker_width)

    def _draw(self, page: int, points, moved: float):
        if moved >= 2:
            self._annotate(page, tools.SHAPES[self.tool][1], annotations.add_drawing,
                           self.tool, points, color=self._settings.color,
                           width=self._settings.width, fill=self._settings.fill)

    def _check(self, page: int, points, moved: float):
        """Bascule une case de formulaire, ou coche une case imprimée."""
        doc, start = self._session.doc, points[0]
        box = forms.checkbox_at(doc, page, start) if moved < 3 else None
        if box:
            name = f" « {box['name']} »" if box["name"] else ""
            self._annotate(
                page, f"Case{name} {'décochée' if box['checked'] else 'cochée'}",
                forms.set_checkbox, box["xref"], not box["checked"])
            return
        area = pymupdf.Rect(start, points[-1]).normalize()
        if area.width < 4 or area.height < 4:        # simple clic : taille courante
            area = pymupdf.Rect(start - (8, 8), start + (8, 8))
        tip = ("" if forms.count_checkboxes(doc, page) else
               "  (aucune case de formulaire sur cette page : la coche est un tracé, "
               "déplaçable et effaçable)")
        self._annotate(page, "Coche posée", annotations.add_check_mark, area, tip=tip,
                       color=self._settings.color, width=max(1.5, self._settings.width))

    # ------------------------------------------------------------ texte --
    def _use_text(self, page: int, points, moved: float):
        """Clic sur un texte : le modifier ; glisser : le déplacer ; ailleurs : en
        poser un nouveau."""
        hit = annotations.annot_at(self._session.doc, page, points[0], ("text",))
        if hit is None:
            self._create_text(page, points[0])
        elif moved < 3:
            self._edit_text(page, hit)
        else:
            style = {name: hit[name] for name in annotations.TEXT_STYLE}
            self._annotate(page, "Texte déplacé", annotations.update_text_box,
                           hit["xref"], hit["text"],
                           origin=hit["rect"].tl + (points[-1] - points[0]), **style)

    def _create_text(self, page: int, origin):
        dialog = TextDialog(self._view, self._settings.text_style)
        if dialog.exec() != QDialog.Accepted or not dialog.text().strip():
            return
        self._settings.update(text_style=dialog.style_values())
        self._annotate(
            page, "Texte ajouté", annotations.add_text_box, origin, dialog.text(),
            tip=" Double-cliquez dessus pour le modifier, glissez-le avec l'outil texte "
                "pour le déplacer.", **self._settings.text_style)

    def _edit_text(self, page: int, info: dict):
        dialog = TextDialog(self._view, info, info["text"], editing=True)
        if dialog.exec() != QDialog.Accepted:
            return
        if dialog.deleted or not dialog.text().strip():
            self._delete(page, info)
            return
        self._settings.update(text_style=dialog.style_values())
        self._annotate(page, "Texte modifié", annotations.update_text_box,
                       info["xref"], dialog.text(), **self._settings.text_style)

    # ----------------------------------------------- annotation existante --
    def _edit_at(self, page: int, point):
        """Double-clic : modifie l'annotation visée, quel que soit l'outil."""
        hit = annotations.annot_at(self._session.doc, page, point)
        if hit:
            self._edit(page, hit)

    def _edit(self, page: int, info: dict):
        (self._edit_text if info["family"] == "text" else self._edit_shape)(page, info)

    def _edit_shape(self, page: int, info: dict):
        style = annotations.annot_style(self._session.doc, page, info["xref"])
        dialog = ShapeDialog(self._view, style, info["family"])
        if dialog.exec() != QDialog.Accepted:
            return
        if dialog.deleted:
            self._delete(page, info)
            return
        style = dialog.style_values()
        self._annotate(page, f"{FAMILIES[info['family']][0]} modifié",
                       annotations.set_annot_style, info["xref"], **style)
        # Les prochains tracés reprennent les réglages choisis ici.
        if info["family"] == "draw":
            self._settings.update(**style)
        else:
            self._settings.update(highlight_color=style["color"])

    def _pick(self, page: int, point):
        hit = annotations.annot_at(self._session.doc, page, point)
        self.picked = hit and {"page": page, **hit}
        self._show_marks()
        if hit:
            self.message.emit(
                f"{FAMILIES[hit['family']][0]} sélectionné : glissez pour déplacer "
                "• double-clic : attributs • Suppr : effacer.")
        else:
            self.message.emit(
                "Aucune annotation à cet endroit — cliquez sur un texte, un tracé ou "
                "un surlignage pour le reprendre.")

    def _move_picked(self, page: int, points, moved: float):
        if not self.picked or moved < 3:             # simple clic : elle est reprise
            return
        shift = points[-1] - points[0]
        fresh = self._session.edit(lambda doc: annotations.move_annot(
            doc, page, self.picked["xref"], shift.x, shift.y), page)
        if not fresh:
            dialogs.inform(self._view, "Déplacement",
                           "Cette annotation ne peut pas être déplacée.")
            return
        self.picked = {"page": page, **fresh}        # refaite, sous un autre numéro
        self._show_marks()
        self.message.emit(f"{FAMILIES[fresh['family']][0]} déplacé (page {page + 1}).")

    def delete_picked(self) -> bool:
        """Efface l'annotation reprise. Renvoie False s'il n'y en a pas."""
        picked = self.picked
        if picked:
            self._delete(picked["page"], picked)
        return bool(picked)

    def _delete(self, page: int, info: dict):
        self._annotate(page, f"{FAMILIES[info['family']][0]} supprimé",
                       annotations.delete_annot, info["xref"])
        if self.picked and self.picked["xref"] == info["xref"]:
            self.release()

    def clear(self, family: str, pages: Iterable[int], scope: str):
        """Efface de ces pages toutes les annotations d'une famille."""
        pages, name = list(pages), FAMILIES[family][2]
        count = self._session.edit(
            lambda doc: annotations.remove_annots(doc, pages, (family,)))
        self.release()
        self.message.emit(f"{count} {name}(s) effacé(s) ({scope})." if count
                          else f"Aucun {name} à effacer ({scope}).")

    # --------------------------------------------- texte du document --
    def _has_text(self) -> bool:
        return bool(self.selection and self.selection["text"].strip())

    def _announce_selection(self, page: int, _points, _moved):
        if self._has_text():
            count = len(self.selection["text"].strip())
            self.message.emit(f"{count} caractères sélectionnés — Ctrl+C : copier • "
                              "clic droit : copier ou surligner la sélection.")
            return
        self.release()
        if self._lines:
            self.message.emit("Aucun texte sélectionné.")
        else:
            self.message.emit(
                f"La page {page + 1} n'a pas de couche de texte (PDF image) : lancez "
                "l'OCR pour pouvoir y sélectionner du texte, ou utilisez le marqueur "
                "pour surligner.")

    def copy_text(self) -> bool:
        """Copie le texte sélectionné. Renvoie False s'il n'y en a pas."""
        if not self._has_text():
            self.message.emit("Aucun texte sélectionné : activez l'outil de sélection "
                              "de texte puis glissez sur le document.")
            return False
        text = self.selection["text"]
        QApplication.clipboard().setText(text)
        self.message.emit(f"{len(text)} caractères copiés dans le presse-papiers.")
        return True

    def highlight_text(self):
        if not self._has_text():
            self.message.emit("Aucun texte sélectionné à surligner : activez l'outil de "
                              "sélection de texte puis glissez sur le document.")
            return
        page, rects = self.selection["page"], self.selection["rects"]
        self._session.edit(lambda doc: annotations.highlight_lines(
            doc, page, rects, self._settings.highlight_color), page)
        self.release()
        self.message.emit(f"{len(rects)} ligne(s) surlignée(s) (page {page + 1}).")

    # ------------------------------------------------------- clic droit --
    def _show_menu(self, page: int, point, position):
        entries: list = []
        if self._has_text() and self.selection["page"] == page:
            entries += [("Copier le texte sélectionné", "copy", self.copy_text),
                        ("Surligner le texte sélectionné", "highlight",
                         self.highlight_text), None]
        hit = annotations.annot_at(self._session.doc, page, point)
        if hit:
            what = FAMILIES[hit["family"]][1]
            detail = "" if hit["family"] == "text" else " (couleur, épaisseur)"
            entries += [
                (f"Modifier {what}{detail}…", "edit", lambda: self._edit(page, hit)),
                (f"Sélectionner {what} (pour le déplacer)", "pointer",
                 lambda: self._take(page, point)),
                (f"Supprimer {what}", "trash", lambda: self._delete(page, hit)), None]
        entries += [
            (f"Effacer les {FAMILIES[family][2]}s de cette page", "",
             lambda family=family: self.clear(family, [page], f"page {page + 1}"))
            for family in FAMILIES]
        dialogs.popup(self._view, position, entries)

    def _take(self, page: int, point):
        """Passe à l'outil de reprise, annotation déjà sélectionnée."""
        self.set_tool(tools.PICK)
        self._pick(page, point)
