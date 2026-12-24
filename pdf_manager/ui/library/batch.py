"""
batch.py
========
Traitements appliqués à plusieurs documents : OCR, optimisation, fusion, impression,
recherche. Chacun prépare les documents, montre sa progression, puis rend compte.
"""

from __future__ import annotations

import os
from typing import List, Optional, Tuple

import pymupdf
from PySide6.QtCore import QObject, Signal
from PySide6.QtWidgets import QDialog, QMessageBox, QWidget

from ...core import document, files, ocr, optimize
from ...core.log import logger
from .. import dialogs, printing, tasks
from .dialogs import OptimizeDialog, OptimizeReportDialog
from .tabs import UNSAVED, ViewerTabs


def _listed(paths: List[str]) -> str:
    return "\n".join(os.path.basename(path) for path in paths)


class Batch(QObject):
    message = Signal(str)                # pour la barre d'état
    fileWritten = Signal(str)            # document modifié ou créé
    finished = Signal()                  # juste avant le compte rendu

    def __init__(self, window: QWidget, tabs: ViewerTabs):
        super().__init__(window)
        self._window, self._tabs = window, tabs

    # ------------------------------------------------------ préparation --
    def _prepare(self, paths: List[str], in_place: bool = False) -> List[dict]:
        """Documents prêts à être traités, avec leur mot de passe.

        Le travail en cours dans les onglets est enregistré d'abord, et les
        documents signés sont écartés si l'utilisateur veut les laisser intacts.
        La liste est vide s'il renonce."""
        if not self._save_open_work(paths, in_place):
            return []
        items, signed = [], []
        for path in paths:
            password, has_signature = self._unlock(path)
            items.append({"path": path, "password": password})
            if has_signature:
                signed.append(path)
        if signed and in_place:
            choice = dialogs.choose(
                self._window, "Documents signés",
                "Ces documents portent une signature électronique, que le "
                "traitement rendrait invalide :\n\n" + _listed(signed),
                "Les laisser intacts", "Les traiter quand même")
            if choice is None:
                return []
            if choice == "Les laisser intacts":
                items = [item for item in items if item["path"] not in signed]
        return items

    def _prepare_outputs(self, paths: List[str], in_place: bool, suffix: str
                         ) -> List[dict]:
        """Comme `_prepare`, avec le fichier où écrire chaque résultat : sur place,
        ou dans une copie qui porte ce suffixe."""
        return [{**item, "out": item["path"] if in_place else
                 files.free_name(files.with_suffix(item["path"], suffix))}
                for item in self._prepare(paths, in_place)]

    def _save_open_work(self, paths: List[str], in_place: bool) -> bool:
        """Un traitement lit le fichier du disque : que faire des modifications
        encore à l'écran ? Renvoie False si l'utilisateur renonce."""
        panels = [panel for panel in map(self._tabs.find, paths)
                  if panel and panel.session.modified]
        if not panels:
            return True
        choices = ["Enregistrer et continuer"]
        if not in_place:                     # sinon elles seraient perdues
            choices.append("Continuer sans elles")
        choice = dialogs.choose(
            self._window, UNSAVED,
            "Ces documents ont des modifications non enregistrées :\n\n"
            + _listed([panel.session.path for panel in panels]),
            *choices, icon=QMessageBox.Warning)
        if choice == "Enregistrer et continuer":
            return all(panel.save() for panel in panels)
        return choice is not None

    def _unlock(self, path: str) -> Tuple[Optional[str], bool]:
        """Mot de passe d'un document, demandé au besoin (None s'il n'a pas été
        donné), et s'il porte une signature."""
        panel = self._tabs.find(path)
        password = panel.session.password if panel else ""
        try:
            with pymupdf.open(path) as doc:
                if doc.needs_pass and not doc.authenticate(password):
                    password = dialogs.ask_password(self._window, path)
                    doc.authenticate(password or "")
                return password, not doc.is_encrypted and document.is_signed(doc)
        except Exception as error:           # illisible : le traitement le dira
            logger.info("%s non examiné : %s", path, error)
            return password, False

    def _publish(self, results: List[dict]):
        """Montre les fichiers écrits : onglets, vignettes, liste."""
        for result in results:
            if result.get("out_path"):
                panel = self._tabs.find(result["out_path"])
                if panel:
                    panel.session.reload()
                self.fileWritten.emit(result["out_path"])
        self.finished.emit()

    # --------------------------------------------------------------- OCR --
    def recognise(self, paths: List[str]):
        """Rend des documents cherchables, sur place ou en copie."""
        if not ocr.is_available():
            dialogs.warn(self._window, "OCR indisponible", ocr.MISSING_ENGINE)
            return
        choice = dialogs.choose(
            self._window, "OCR", f"Rendre {len(paths)} document(s) cherchable(s) par "
            "reconnaissance du texte.", "Remplacer les originaux", "Créer des copies")
        if choice is None:
            return
        items = self._prepare_outputs(paths, choice == "Remplacer les originaux", "_ocr")
        if not items:
            return
        outcome = tasks.run(self._window, "OCR en cours", "ocr", items)
        self._publish(outcome.results)
        lines = self._ocr_report(items, outcome.results)
        if outcome.cancelled:
            lines.append("Les documents restants n'ont pas été traités.")
        report = dialogs.inform if len(lines) == 1 else dialogs.warn
        report(self._window, "OCR interrompu" if outcome.cancelled else "OCR terminé",
               "\n\n".join(lines))

    @staticmethod
    def _ocr_report(items: List[dict], results: List[dict]) -> List[str]:
        """Le bilan, puis ce qui ne s'est pas passé comme prévu."""
        added, ready, notes = 0, 0, []
        for item, result in zip(items, results):
            name = os.path.basename(item["path"])
            if result["status"] != "done":
                notes.append(f"« {name} » : {result['error']}")
            elif not result["pages"]:
                ready += 1
            else:
                added += bool(result["words"])
                if ocr.remark(result):
                    notes.append(f"« {name} » : {ocr.remark(result)}")
                elif result["out_path"] != item["out"]:
                    notes.append(f"« {name} » est verrouillé par un autre programme : "
                                 "sa version cherchable est dans "
                                 f"« {os.path.basename(result['out_path'])} ».")
        already = f", dont {ready} qui l'étai(en)t déjà" if ready else ""
        return [f"{added + ready} document(s) cherchable(s) sur {len(items)}{already}.",
                *notes]

    # ------------------------------------------------------ optimisation --
    def optimise(self, paths: List[str]):
        """Contrôle, répare, nettoie et compresse des documents."""
        dialog = OptimizeDialog(len(paths), self._window)
        if dialog.exec() != QDialog.Accepted:
            return
        items = self._prepare_outputs(paths, dialog.in_place(), optimize.COPY_SUFFIX)
        if not items:
            return
        outcome = tasks.run(self._window, "Optimisation en cours", "optimise", items,
                            **dialog.options())
        # Un traitement arrêté net n'a pas pu rédiger son compte rendu, et les
        # documents annulés y figurent aussi : aucun ne disparaît sans raison.
        results = [result if "steps" in result
                   else optimize.failed_result(result["path"], result["error"])
                   for result in outcome.results]
        results += [optimize.cancelled_result(item["path"])
                    for item in items[len(results):]]
        self._publish(results)
        changed = [result for result in results if result["status"] == "done"]
        saved = sum(max(0, result["size_before"] - result["size_after"])
                    for result in changed)
        stuck = sum(result["status"] in ("failed", "cancelled") for result in results)
        self.message.emit(
            f"Optimisation terminée — {len(changed)}/{len(results)} document(s) "
            f"modifié(s), {optimize.human_size(saved)} récupéré(s)."
            + (f" {stuck} n'ont pas abouti (voir le rapport)." if stuck else ""))
        OptimizeReportDialog(results, self._window).exec()

    # ------------------------------------------------------------ fusion --
    def merge(self, paths: List[str]) -> List[str]:
        """Réunit des documents en un seul, dans cet ordre. Renvoie ceux d'origine
        si l'utilisateur ne veut pas les garder."""
        items = self._prepare(paths)
        locked = [item["path"] for item in items if item["password"] is None]
        if locked:
            dialogs.warn(self._window, "Fusion", "Sans leur mot de passe, ces documents "
                         "ne peuvent pas être fusionnés :\n\n" + _listed(locked))
        if locked or not items:
            return []
        out_path = dialogs.ask_save_path(
            self._window, "Enregistrer le document fusionné",
            files.free_name(files.with_suffix(items[0]["path"], "_fusion")))
        if not out_path:
            return []
        out_path = files.canonical(out_path)
        outcome = tasks.run(self._window, "Fusion en cours", "merge",
                            [{"path": out_path, "out": out_path, "sources": items}])
        if outcome.cancelled:
            self.message.emit("Fusion annulée.")
            return []
        result = outcome.results[0]
        if result["status"] != "done":
            dialogs.fail(self._window, "Fusion",
                         f"Échec de la fusion :\n{result['error']}")
            return []
        self._publish(outcome.results)
        if self._keep_originals(out_path, items):
            return []
        return [path for path in paths if path != out_path]

    def _keep_originals(self, out_path: str, items: List[dict]) -> bool:
        """Rend compte de la fusion, et demande que faire des documents d'origine."""
        text = f"« {os.path.basename(out_path)} » réunit {len(items)} documents."
        if any(item["password"] for item in items):
            text += ("\n\nIl n'est pas protégé par un mot de passe, contrairement à "
                     "certains documents d'origine.")
        choice = dialogs.choose(
            self._window, "Fusion terminée",
            text + "\n\nQue faire des documents d'origine ?",
            "Les garder", "Les mettre à la corbeille",
            icon=QMessageBox.Information, cancel="")
        return choice != "Les mettre à la corbeille"

    # -------------------------------------------------------- impression --
    def print(self, paths: List[str]):
        """Imprime des documents à la suite, en un seul travail."""
        if not printing.ready(self._window):
            return
        items = self._prepare(paths)
        if not items:
            return
        title = os.path.basename(paths[0]) if len(paths) == 1 \
            else f"{len(paths)} documents"
        printed, failed = printing.print_files(self._window, items, title=title)
        if failed:
            dialogs.warn(self._window, "Documents ignorés",
                         "Ces documents n'ont pas pu être lus (illisibles ou protégés "
                         "par un mot de passe) :\n\n" + "\n".join(failed))
        self.message.emit(printing.summary(printed))

    # ------------------------------------------------------- recherche --
    def search(self, paths: List[str], query: str) -> Optional[List[dict]]:
        """Cherche un texte dans des documents, tels qu'ils sont à l'écran s'ils sont
        ouverts. Renvoie None si l'utilisateur renonce."""
        items = []
        for path in paths:
            item, panel = {"path": path}, self._tabs.find(path)
            if panel:
                item["password"] = panel.session.password
                if panel.session.modified:
                    item["data"] = document.snapshot(panel.session.doc)
            items.append(item)
        outcome = tasks.run(self._window, "Recherche", "search", items, query=query)
        return None if outcome.cancelled else outcome.results
