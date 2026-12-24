"""Processus de traitement des tests : le vrai déroulement, sans Tesseract.

Le nom du document commande ce qui lui arrive :

    bloque*.pdf    le traitement n'aboutit jamais, il faut l'annuler
    plante*.pdf    le processus s'arrête net, comme dans un plantage natif
    echec*.pdf     le traitement lève une erreur
    fait*.pdf      toutes les pages ont déjà du texte
    vide*.pdf      l'OCR ne reconnaît rien
    averti*.pdf    un avertissement est émis en chemin

L'OCR des autres écrit « TEXTE RECONNU » sur leur première page.
"""

import os
import sys
import time

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from pdf_manager.core import files, jobs, languages, ocr  # noqa: E402


RECOGNISED = {"pages": 1, "words": 2, "language": "français", "missing": ""}


def recognise(doc, progress, **_options):
    progress(0.5, "Reconnaissance de la page 1")
    doc[0].insert_text((72, 500), "TEXTE RECONNU")
    return RECOGNISED


def obedient(work):
    def run(item, options, progress):
        name = os.path.basename(item["path"])
        if name.startswith("bloque"):
            if "out" in item:                # interrompu en pleine écriture
                files.temporary_beside(item["out"])
            progress(0.5, "bloqué")
            time.sleep(60)
        if name.startswith("plante"):
            os._exit(3)
        if name.startswith("echec"):
            raise ValueError("moteur en panne")
        if name.startswith("averti"):
            languages.logger.warning("modèle refusé")
        if name.startswith(("fait", "vide")):
            return {**RECOGNISED, "pages": int(name.startswith("vide")), "words": 0}
        return work(item, options, progress)
    return run


ocr.recognise = recognise
jobs.KINDS.update({kind: obedient(work) for kind, work in jobs.KINDS.items()})
raise SystemExit(jobs.main())
