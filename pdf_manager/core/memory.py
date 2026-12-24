"""
memory.py
=========
Ce que l'application retient d'une fois à l'autre : la dernière liste de documents,
la place de la fenêtre. Le fichier reste sur le poste.

Rien d'indispensable : s'il est absent ou abîmé, c'est comme un premier démarrage.
"""

from __future__ import annotations

import json
import os

from . import files
from .log import logger

_KINDS = {"documents": list, "geometry": str, "list_width": int}


def _path() -> str:
    return os.path.join(files.data_folder(), "memoire.json")


def load() -> dict:
    """Valeurs retenues ; celles qui manquent n'y sont pas."""
    try:
        with open(_path(), encoding="utf-8") as f:
            kept = dict(json.load(f))
    except (OSError, ValueError, TypeError):
        return {}
    return {name: kept[name] for name, kind in _KINDS.items()
            if isinstance(kept.get(name), kind)}


def save(**values) -> None:
    """Retient ces valeurs, en plus de celles qui l'étaient déjà."""
    try:
        text = json.dumps({**load(), **values}, ensure_ascii=False, indent=1)
        files.write_bytes(_path(), text.encode("utf-8"))
    except OSError as error:
        logger.warning("Liste et fenêtre non retenues : %s", error)
