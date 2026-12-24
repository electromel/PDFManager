"""
document.py
===========
Ouverture et enregistrement d'un PDF en cours de modification.

Le fichier est lu en entier à l'ouverture, puis tout se passe en mémoire :
l'application ne verrouille jamais le fichier de l'utilisateur, et un
enregistrement impossible laisse le travail en cours intact.
"""

from __future__ import annotations

import fitz  # PyMuPDF


class PasswordError(ValueError):
    """Le document demande un mot de passe, absent ou incorrect."""


#: Compression maximale sans perte ; la protection du document (mot de passe,
#: restrictions) est conservée : ce n'est pas à un enregistrement de la lever.
SAVE_OPTIONS = {
    "garbage": 4,                 # objets inutilisés supprimés, doublons réunis
    "deflate": True,
    "deflate_images": True,
    "deflate_fonts": True,
    "clean": True,
    "encryption": fitz.PDF_ENCRYPT_KEEP,
}


def open_bytes(data: bytes, password: str = "") -> "fitz.Document":
    """Ouvre un PDF contenu en mémoire. Lève `PasswordError` si besoin."""
    doc = fitz.open(stream=data, filetype="pdf")
    if doc.needs_pass and not doc.authenticate(password):
        doc.close()
        raise PasswordError("Mot de passe manquant ou incorrect.")
    return doc


def open_file(path: str, password: str = "") -> "fitz.Document":
    """Ouvre un fichier PDF sans le verrouiller."""
    with open(path, "rb") as f:
        return open_bytes(f.read(), password)


def to_bytes(doc: "fitz.Document") -> bytes:
    """Le document entier, compressé, avec tout ce qu'il porte : signets,
    liens, champs, pièces jointes, étiquettes de page et protection.

    La compaction renumérote les objets de `doc` : après l'appel, il faut
    travailler sur un document rouvert depuis le résultat (`open_bytes`)."""
    return doc.tobytes(**SAVE_OPTIONS)
