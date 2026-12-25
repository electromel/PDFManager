"""
document.py
===========
Ouverture et enregistrement d'un PDF en cours de modification.

Le fichier est lu en entier à l'ouverture, puis tout se passe en mémoire :
l'application ne verrouille jamais le fichier de l'utilisateur, et un
enregistrement impossible laisse le travail en cours intact.
"""

from __future__ import annotations

import pymupdf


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
    "encryption": pymupdf.PDF_ENCRYPT_KEEP,
}


def open_bytes(data: bytes, password: str = "") -> "pymupdf.Document":
    """Ouvre un PDF contenu en mémoire. Lève `PasswordError` si besoin."""
    doc = pymupdf.open(stream=data, filetype="pdf")
    if doc.needs_pass and not doc.authenticate(password):
        doc.close()
        raise PasswordError("Mot de passe manquant ou incorrect.")
    return doc


def open_file(path: str, password: str = "") -> "pymupdf.Document":
    """Ouvre un fichier PDF sans le verrouiller."""
    with open(path, "rb") as f:
        return open_bytes(f.read(), password)


def snapshot(doc: "pymupdf.Document") -> bytes:
    """Copie fidèle et rapide de l'état courant, sans rien changer à `doc`."""
    return doc.tobytes(encryption=pymupdf.PDF_ENCRYPT_KEEP)


def save_snapshot(doc: "pymupdf.Document", path: str) -> None:
    """La même copie, dans un fichier : cinq à dix fois plus rapide, ce qui compte pour
    un gros document quand la fenêtre attend."""
    doc.save(path, encryption=pymupdf.PDF_ENCRYPT_KEEP)


def to_bytes(doc: "pymupdf.Document") -> bytes:
    """Le document entier, compressé, avec tout ce qu'il porte : signets,
    liens, champs, pièces jointes, étiquettes de page et protection.

    La compaction renumérote les objets de `doc` : après l'appel, il faut
    travailler sur un document rouvert depuis le résultat (`open_bytes`)."""
    try:
        return doc.tobytes(**SAVE_OPTIONS)
    except Exception:
        # Un document endommagé peut s'ouvrir et refuser la compaction : mieux
        # vaut l'enregistrer tel quel que perdre le travail.
        return snapshot(doc)


def is_signed(doc: "pymupdf.Document") -> bool:
    """Le document porte-t-il une signature électronique ? La réécriture d'un
    document signé rend sa signature invalide."""
    flags = doc.get_sigflags()               # -1 : pas de formulaire
    return flags > 0 and bool(flags & 2)     # « ajouts seulement »
