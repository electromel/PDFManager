"""
jobs.py
=======
Traitements longs : OCR, optimisation, fusion, recherche. Partie exécutée à part.

L'application lance ce module dans un autre processus (voir `tasks.py`). Un PDF
qui ferait planter la bibliothèque n'emporte alors que son propre traitement,
la fenêtre reste fluide, et annuler revient à arrêter ce processus.

Échanges, une ligne JSON par message :

    entrée    {"kind": "ocr", "items": [{…}], "options": {…}, "first": 0}
    sortie    {"progress": [0.25, "contrat.pdf : page 3 sur 12"]}
              {"result": {"path": …, "status": "done" | "failed", …}}

Chaque élément donne un résultat, dans l'ordre ; un échec n'arrête pas les
suivants. Un document en mémoire (celui de la visionneuse) voyage sans passer
par le disque : sa clé « data » donne une longueur, et les octets suivent la
ligne qui l'annonce.
"""

from __future__ import annotations

import json
import logging
import os
import sys
import traceback
from typing import Callable, Dict

import pymupdf

from . import document, files, ocr, optimize, pages, text_layer

Progress = Callable[[float, str], None]      # part faite de l'élément, message


# --------------------------------------------------------------------------- #
#  Un traitement par fonction : (élément, options, progression) -> résultat
# --------------------------------------------------------------------------- #
def _open(item: dict) -> "pymupdf.Document":
    password = item.get("password") or ""
    if "data" in item:
        return document.open_bytes(item["data"], password)
    return document.open_file(item["path"], password)


def _recognise(item: dict, options: dict, progress: Progress) -> dict:
    """Rend un document cherchable. Il est écrit dans `out` ou, sans `out`,
    rendu tel quel à la visionneuse. S'il n'y a rien à y ajouter, rien n'est écrit."""
    with _open(item) as doc:
        result = ocr.recognise(doc, progress, **options)
        if not result["words"]:
            return result
        data = document.to_bytes(doc)
    if "out" not in item:
        return {**result, "data": data}
    out = item["out"]
    try:
        files.write_bytes(out, data)
    except files.FileLocked:
        # Le travail est fait : mieux vaut le garder à côté que le perdre.
        out = files.free_name(files.with_suffix(item["path"], "_ocr"))
        files.write_bytes(out, data)
    return {**result, "out_path": out}


def _optimise(item: dict, options: dict, progress: Progress) -> dict:
    return optimize.optimize_file(
        item["path"], item["out"], password=item.get("password") or "",
        progress=lambda message: progress(0.0, message), **options)


def _merge(item: dict, _options: dict, progress: Progress) -> dict:
    """Réunit les documents de `sources` dans `out`."""
    opened = []
    try:
        for source in item["sources"]:
            progress(len(opened) / len(item["sources"]) / 2, "Lecture des documents…")
            name = os.path.splitext(os.path.basename(source["path"]))[0]
            opened.append((name, _open(source)))
        progress(0.5, "Fusion et compression…")
        files.write_bytes(item["out"], pages.merge(opened))
    finally:
        for _name, doc in opened:
            doc.close()
    return {"out_path": item["out"]}


def _search(item: dict, options: dict, progress: Progress) -> dict:
    try:
        doc = _open(item)
    except document.PasswordError:
        raise document.PasswordError(
            "protégé par un mot de passe : ouvrez-le pour y chercher") from None
    with doc:
        return text_layer.search(doc, options["query"], progress)


KINDS: Dict[str, Callable[[dict, dict, Progress], dict]] = {
    "ocr": _recognise, "optimise": _optimise, "merge": _merge, "search": _search,
}


# --------------------------------------------------------------------------- #
#  Déroulement
# --------------------------------------------------------------------------- #
def explain(error: Exception) -> str:
    """Cause d'un échec, en français et sans jargon."""
    if isinstance(error, (document.PasswordError, files.FileLocked)):
        return str(error)
    if isinstance(error, FileNotFoundError):
        return "Fichier introuvable : il a été déplacé ou supprimé."
    if isinstance(error, PermissionError):
        return "Accès refusé par Windows à ce fichier ou à son dossier."
    if isinstance(error, (pymupdf.FileDataError, pymupdf.EmptyFileError)):
        return "Fichier illisible : format non reconnu ou document endommagé."
    return str(error) or type(error).__name__


def _weight(item: dict) -> int:
    """Part d'un élément dans la progression totale : son nombre de pages."""
    try:
        with _open(item) as doc:
            return max(1, doc.page_count)
    except Exception:                        # l'échec sera dit à son tour
        return 1


def run(request: dict, send: Callable[..., None]) -> None:
    """Traite les éléments à partir de `first`, un résultat envoyé pour chacun."""
    work, items = KINDS[request["kind"]], request["items"]
    options, first = request.get("options", {}), request.get("first", 0)
    weights = [_weight(item) for item in items] if len(items) > 1 else [1]
    for position in range(first, len(items)):
        item = items[position]
        before, share = sum(weights[:position]), weights[position]
        prefix = f"{os.path.basename(item['path'])} : " if len(items) > 1 else ""

        def progress(done: float, message: str) -> None:
            part = (before + min(max(done, 0.0), 1.0) * share) / sum(weights)
            send(progress=[part, prefix + message])

        try:
            result = {"status": "done", "error": "", **work(item, options, progress)}
        except Exception as error:
            if not isinstance(error, document.PasswordError):    # rien d'anormal
                traceback.print_exc()        # recopié dans le journal
            result = {"status": "failed", "error": explain(error), "out_path": None}
        send(result={"path": item["path"], **result})


def pack(message: dict, *carriers: dict) -> bytes:
    """Une ligne JSON, suivie des octets que portent ces éléments du message."""
    blobs = [carrier["data"] for carrier in carriers if "data" in carrier]
    line = json.dumps(message, default=len)  # des octets s'annoncent par leur longueur
    return b"\n".join([line.encode("ascii"), b"".join(blobs)])


def main() -> int:
    """Point d'entrée du processus : `PDFManager.exe --tache`."""
    # La sortie est réservée aux messages : tout ce que les bibliothèques
    # écriraient par ailleurs part vers le canal des erreurs, donc le journal.
    channel = os.fdopen(os.dup(1), "wb")
    os.dup2(2, 1)
    if sys.stderr is not None:
        sys.stderr.reconfigure(encoding="utf-8", errors="backslashreplace",
                               newline="\n")
    logging.basicConfig(format="%(levelname)s %(module)s : %(message)s")

    with os.fdopen(0, "rb", closefd=False) as stdin:
        request = json.loads(stdin.readline())
        for item in request["items"]:
            if "data" in item:
                item["data"] = stdin.read(item["data"])

    def send(**message) -> None:
        channel.write(pack(message, message.get("result", {})))
        channel.flush()

    run(request, send)
    return 0
