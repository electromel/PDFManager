"""
optimize.py
===========
Contrôle, réparation, nettoyage et compression d'un PDF, en un passage.

Le passage enchaîne cinq étapes, toutes consignées dans son compte rendu :
contrôle, réparation, nettoyage, compression, écriture. Le fichier d'origine
n'est touché qu'à la dernière, et seulement s'il y a quelque chose à y gagner.
"""

from __future__ import annotations

import os
from typing import Callable, Dict, List, Optional

import pymupdf

from . import document, files, inspection, pages
from .inspection import page_list
from .log import logger

# --------------------------------------------------------------------------- #
#  Réglages proposés à l'utilisateur
# --------------------------------------------------------------------------- #
#: Niveaux de compression, du plus prudent au plus agressif.
COMPRESS_LABELS: Dict[str, str] = {
    "none":     "Aucune — ne pas recompresser",
    "light":    "Légère — structure seulement (sans perte)",
    "standard": "Standard — structure + polices (sans perte)",
    "strong":   "Forte — images ré-échantillonnées à 110 ppp",
    "max":      "Maximale — images à 96 ppp, qualité réduite",
}

#: Options de nettoyage : (clé, libellé, explication, cochée par défaut).
#: Par défaut, on ne retire que ce qui n'est jamais du contenu utile.
CLEAN_OPTIONS: List[tuple] = [
    ("metadata", "Métadonnées",
     "Titre, auteur, producteur, dates, et les métadonnées XMP.", True),
    ("javascript", "Scripts JavaScript",
     "Code exécuté à l'ouverture du document ou depuis un champ.", True),
    ("thumbnails", "Vignettes incorporées",
     "Aperçus de page stockés dans le fichier, recalculés à l'affichage.", True),
    ("clean_pages", "Flux de contenu",
     "Réécrit la syntaxe des pages en écartant ce qui ne sert à rien.", True),
    ("embedded_files", "Fichiers joints",
     "Pièces jointes incorporées au document.", False),
    ("hidden_text", "Texte masqué",
     "Texte présent dans le fichier mais invisible à l'écran.", False),
    ("remove_links", "Liens hypertexte",
     "Liens cliquables vers une page du document ou une adresse web.", False),
    ("reset_fields", "Champs de formulaire",
     "Remet les champs de saisie à leur valeur par défaut.", False),
    ("annotations", "Annotations",
     "Surlignages, dessins et textes ajoutés au document.", False),
]

#: Suffixe des copies, quand l'original n'est pas remplacé.
COPY_SUFFIX = "_optimise"
_NOISE = 16                      # octets : l'identifiant d'un PDF, tiré au hasard à
                                 # chaque écriture, n'a pas toujours la même longueur

#: Rééchantillonnage des images, pour les niveaux qui y touchent.
_IMAGES = {
    "strong": {"dpi_threshold": 150, "dpi_target": 110, "quality": 70},
    "max":    {"dpi_threshold": 110, "dpi_target": 96,  "quality": 55},
}

#: Objets regroupés et compressés au mieux, en plus de l'enregistrement courant.
_COMPACT = {**document.SAVE_OPTIONS, "use_objstms": 1, "compression_effort": 100}


def human_size(count: int) -> str:
    """Taille lisible : 1234567 donne « 1,2 Mo »."""
    if count < 1024:
        return f"{count} o"
    value, units = count / 1024, ["Ko", "Mo", "Go"]
    while value >= 1024 and len(units) > 1:
        value /= 1024
        units.pop(0)
    return f"{value:.1f} {units[0]}".replace(".", ",")


def _count(number: int, singular: str, plural: str) -> str:
    return f"{number} {singular if number < 2 else plural}"


# --------------------------------------------------------------------------- #
#  Nettoyage
# --------------------------------------------------------------------------- #
#: Ce que le nettoyage peut chiffrer : option, mesure du contrôle, nom, suite.
_REMOVED = [
    ("thumbnails", "thumbnails",
     ("vignette incorporée", "vignettes incorporées"), "retirée(s)"),
    ("embedded_files", "embedded_files",
     ("fichier joint", "fichiers joints"), "retiré(s)"),
    ("remove_links", "links",
     ("lien hypertexte", "liens hypertextes"), "retiré(s)"),
    ("reset_fields", "fields",
     ("champ de formulaire", "champs de formulaire"), "réinitialisé(s)"),
]


def _clean(doc: "pymupdf.Document", wanted: List[str], report: dict) -> List[str]:
    """Retire les données visées et dit lesquelles."""
    annotations = _drop_annotations(doc) if "annotations" in wanted else 0
    scripts = inspection.javascript_keys(doc) if "javascript" in wanted else []
    if wanted != ["annotations"]:
        doc.scrub(
            attached_files="embedded_files" in wanted, redactions=False,
            reset_responses=False, xml_metadata="metadata" in wanted,
            **{name: name in wanted for name in (
                "metadata", "javascript", "thumbnails", "clean_pages", "embedded_files",
                "hidden_text", "remove_links", "reset_fields")})
        for key in scripts:                  # `scrub` vide le code, sans l'entrée
            _forget(doc, key)
    return _describe_cleaning(wanted, report, annotations, bool(scripts))


def _describe_cleaning(wanted: List[str], report: dict, annotations: int, scripts: bool
                       ) -> List[str]:
    """Ce qui a été retiré, d'après ce que le contrôle avait trouvé : rien n'est
    annoncé pour une option qui n'avait rien à retirer."""
    done = []
    if annotations:
        done.append(_count(annotations, "annotation", "annotations") + " supprimée(s)")
    if "metadata" in wanted and (report["metadata_fields"] or report["xml_metadata"]):
        parts = []
        if report["metadata_fields"]:
            parts.append(_count(report["metadata_fields"], "champ d'information",
                                "champs d'information"))
        if report["xml_metadata"]:
            parts.append("métadonnées XMP")
        done.append("Métadonnées retirées : " + ", ".join(parts))
    if scripts:
        done.append("Code JavaScript retiré")
    return done + [f"{_count(report[measure], *names)} {verb}"
                   for option, measure, names, verb in _REMOVED
                   if option in wanted and report[measure]]


def _drop_annotations(doc: "pymupdf.Document") -> int:
    count = 0
    for page in doc:
        annot = page.first_annot
        while annot:
            annot = page.delete_annot(annot)
            count += 1
    return count


def _forget(doc: "pymupdf.Document", key: str) -> None:
    """Efface une entrée du catalogue, même tenue par un objet séparé."""
    catalog = doc.pdf_catalog()
    parent, _slash, name = key.rpartition("/")
    kind, value = doc.xref_get_key(catalog, parent) if parent else ("", "")
    if kind == "xref":
        doc.xref_set_key(int(value.split()[0]), name, "null")
    else:
        doc.xref_set_key(catalog, key, "null")


# --------------------------------------------------------------------------- #
#  Compression
# --------------------------------------------------------------------------- #
def _pack(doc: "pymupdf.Document", level: str) -> bytes:
    """Le document compressé sans perte, images laissées telles quelles."""
    if level == "none":
        return doc.tobytes(garbage=1, deflate=True, encryption=pymupdf.PDF_ENCRYPT_KEEP)
    if level == "light":
        return doc.tobytes(**document.SAVE_OPTIONS)
    try:
        doc.subset_fonts()
    except Exception as error:               # police abîmée : elle reste entière
        logger.warning("Polices non réduites : %s", error)
    return doc.tobytes(**_COMPACT)


def _shrink_images(data: bytes, password: str, level: str) -> tuple:
    """Rééchantillonne les images. Renvoie le document, le nombre d'images
    recompressées et leur nombre total."""
    with document.open_bytes(data, password) as doc:
        before = _images(doc)
        doc.rewrite_images(lossy=True, lossless=True, color=True, gray=True,
                           bitonal=False, **_IMAGES[level])
        after = _images(doc)
        changed = sum(after.get(xref) != state for xref, state in before.items())
        return doc.tobytes(**_COMPACT), changed, len(before)


def _images(doc: "pymupdf.Document") -> Dict[int, tuple]:
    """Largeur, hauteur et poids de chaque image du document."""
    return {image[0]: (image[2], image[3], len(doc.xref_stream_raw(image[0]) or b""))
            for page in doc for image in page.get_images(full=True)}


# --------------------------------------------------------------------------- #
#  Déroulement
# --------------------------------------------------------------------------- #
STEP_LABELS: Dict[str, str] = {
    "check":    "contrôle",
    "repair":   "réparation",
    "clean":    "nettoyage",
    "compress": "compression",
    "write":    "écriture",
}


class _Stopped(Exception):
    """Le traitement ne peut pas continuer : la raison, puis des conseils."""


class _Pass:
    """Un passage sur un document. Chaque étape est une méthode, qui renvoie la
    nuance à porter au compte rendu (« effectuée », « rien à réparer »…)."""

    def __init__(self, result: dict, password: str, deep_check: bool, repair: bool,
                 clean: List[str], level: str, progress: Callable[[str], None]):
        self.result, self.password, self.level = result, password, level
        self.deep_check, self.repair_allowed, self.wanted = deep_check, repair, clean
        self._progress = progress
        self._name = os.path.basename(result["path"])
        self.doc: Optional[pymupdf.Document] = None
        self.data = b""

    def run(self) -> None:
        result = self.result
        try:
            for key, label in STEP_LABELS.items():
                try:
                    state = getattr(self, key)()
                except _Stopped as stop:
                    _fail(result, key, *stop.args)
                    return
                except Exception as error:
                    logger.exception("Échec de l'étape « %s » : %s", label, self._name)
                    _fail(result, key, f"Erreur pendant l'étape : {error}")
                    return
                result["steps"].append((label, state))
        finally:
            if self.doc:
                self.doc.close()

    def _say(self, message: str) -> None:
        self._progress(f"{self._name} — {message}")

    def check(self) -> str:
        self._say("contrôle…")
        report = self.result["report"] = inspection.inspect_file(
            self.result["path"], self.deep_check, self._say, self.password)
        if report["locked"]:
            raise _Stopped("Le document est protégé par un mot de passe.",
                           "Son contenu est inaccessible sans le mot de passe.")
        if not report["readable"]:
            raise _Stopped("Fichier illisible : ce n'est pas un PDF exploitable.",
                           "Format non reconnu, ou document trop endommagé pour "
                           "s'ouvrir.")
        self.doc = document.open_file(self.result["path"], self.password)
        issues = len(report["issues"])
        return f"{issues} constat(s)" if issues else "aucun problème"

    def repair(self) -> str:
        """Écarte les pages qui n'existent plus ; le reste de la structure est
        reconstruit par l'ouverture et la réécriture."""
        report, result = self.result["report"], self.result
        if not inspection.needs_repair(report):
            return "rien à réparer"
        if not self.repair_allowed:
            return "désactivée alors qu'elle était nécessaire"
        self._say("réparation…")
        lost = [number for number in report["broken_pages"]
                if not inspection.is_page(self.doc, number - 1)]
        if len(lost) == self.doc.page_count:
            raise _Stopped("Aucune page n'est récupérable.")
        message = "Structure reconstruite"
        if lost:
            pages.delete(self.doc, [number - 1 for number in lost])
            message += (f" — {len(lost)} page(s) irrécupérable(s) écartée(s) : "
                        + page_list(lost))
        result["repaired"], result["dropped_pages"] = True, lost
        result["actions"].append(message)
        return "effectuée"

    def clean(self) -> str:
        if not self.wanted:
            return "désactivé"
        self._say("nettoyage…")
        done = _clean(self.doc, self.wanted, self.result["report"])
        self.result["cleaned"] = done
        self.result["actions"] += done
        return "effectué" if done else "rien à retirer"

    def compress(self) -> str:
        self._say("compression…")
        self.data, self.shrunk = _pack(self.doc, self.level), ""
        if len(self.data) > self.result["size_before"]:
            # L'original regroupait déjà ses objets : on en fait autant.
            self.data = min(self.data, self.doc.tobytes(**_COMPACT), key=len)
        if self.level == "none":
            return "désactivée"
        label = COMPRESS_LABELS[self.level].split(" — ")[0].lower()
        if self.level not in _IMAGES:
            return label
        self._say("recompression des images…")
        try:
            data, changed, total = _shrink_images(self.data, self.password, self.level)
        except Exception as error:           # image abîmée : version sans perte
            logger.warning("Images non recompressées : %s", error)
            data = self.data
        if len(data) >= len(self.data):
            return "sans perte — ré-échantillonner les images n'aurait rien gagné"
        saved = human_size(len(self.data) - len(data))
        self.shrunk = (f"{_count(changed, 'image', 'images')} recompressée(s) sur "
                       f"{total} — {saved} économisés")
        self.data = data
        return label

    def write(self) -> str:
        result, size = self.result, len(self.data)
        in_place = os.path.abspath(result["out_path"]) == os.path.abspath(result["path"])
        if in_place and size > result["size_before"] - _NOISE \
                and not result["repaired"] and not result["cleaned"]:
            result.update(
                status="unchanged", size_after=result["size_before"],
                summary="Terminé — fichier d'origine conservé tel quel.",
                notes=self._reasons(size))
            return "original conservé"
        try:
            files.write_bytes(result["out_path"], self.data)
        except OSError as error:
            raise _Stopped(str(error), "Fermez-le puis relancez l'optimisation.") \
                from error
        result["actions"] += self._compression()
        result.update(status="done", size_after=size)
        result["summary"] = f"Terminé — {_size_change(result)}."
        if in_place and size > result["size_before"]:
            result["notes"] = ["Plus gros que l'original, mais réparé ou nettoyé "
                               "comme demandé."]
        return "fichier écrit"

    def _compression(self) -> List[str]:
        """Ce que la compression a fait, pour le rapport."""
        if self.level == "none":
            return []
        done = [f"Compression « {COMPRESS_LABELS[self.level].split(' — ')[0]} »"]
        if self.shrunk:
            done.append(self.shrunk)
        fonts = self.result["report"]["fonts"]
        if fonts and self.level != "light":
            done.append(_count(fonts, "police incorporée", "polices incorporées")
                        + " réduite(s) aux caractères utilisés")
        return done

    def _reasons(self, size: int) -> List[str]:
        """Pourquoi l'original est conservé : une raison courte par ligne."""
        damaged = inspection.needs_repair(self.result["report"])
        return [
            "Réparation nécessaire, mais elle était désactivée." if damaged
            else "Rien à réparer : le contrôle n'a signalé aucun défaut.",
            "Rien à retirer : les données visées étaient absentes." if self.wanted
            else "Nettoyage : aucune option n'était cochée.",
            "Compression : désactivée." if self.level == "none"
            else f"Aucun gain : {human_size(self.result['size_before'])} avant, "
                 f"{human_size(size)} après recompression."]


def optimize_file(path: str, out_path: Optional[str] = None, *, password: str = "",
                  deep_check: bool = False, repair: bool = True,
                  clean: Optional[Dict[str, bool]] = None, compress: str = "standard",
                  progress: Optional[Callable[[str], None]] = None) -> dict:
    """Contrôle, répare au besoin, nettoie et compresse un PDF, sur place ou dans
    `out_path`. Aucune erreur n'est levée : le compte rendu dit tout."""
    result = _blank_result(path, out_path or path)
    wanted = [option for option, chosen in (clean or {}).items() if chosen]
    _Pass(result, password, deep_check, repair, wanted, compress,
          progress or (lambda _message: None)).run()
    return result


# --------------------------------------------------------------------------- #
#  Compte rendu
# --------------------------------------------------------------------------- #
def _blank_result(path: str, out_path: Optional[str] = None) -> dict:
    return {
        "path": path,
        "out_path": out_path,
        "status": "failed",        # done | unchanged | failed | cancelled
        "error": "",
        "summary": "",             # le verdict, en une phrase
        "notes": [],               # ses raisons, une par ligne
        "steps": [],               # [(étape, nuance), …]
        "stopped_at": None,        # étape qui a échoué
        "report": None,            # rapport du contrôle
        "repaired": False,
        "dropped_pages": [],
        "cleaned": [],             # ce que le nettoyage a retiré
        "actions": [],             # tout ce qui a été fait
        "size_before": os.path.getsize(path) if os.path.exists(path) else 0,
        "size_after": 0,
    }


def _fail(result: dict, key: str, reason: str, *advice: str) -> dict:
    """Note où et pourquoi le traitement s'est arrêté."""
    result["steps"].append((STEP_LABELS[key], "échec"))
    result.update(
        status="failed", stopped_at=key, error=reason,
        summary=f"Échec à l'étape « {STEP_LABELS[key]} ».",
        notes=[reason, *advice, "Le fichier d'origine n'a pas été modifié."])
    return result


def failed_result(path: str, reason: str) -> dict:
    """Compte rendu d'un document dont le traitement s'est arrêté net."""
    return _fail(_blank_result(path), "check", reason)


def cancelled_result(path: str) -> dict:
    """Compte rendu d'un document que l'annulation a laissé de côté."""
    result = _blank_result(path)
    result.update(status="cancelled", size_after=result["size_before"],
                  summary="Annulé — ce document n'a pas été traité.",
                  notes=["Le traitement s'est arrêté avant d'arriver à ce document.",
                         "Le fichier n'a pas été modifié."])
    return result


def steps_text(result: dict) -> str:
    """Le parcours en entier : « contrôle (aucun problème) · réparation (…) »."""
    return " · ".join(f"{label} ({state})" for label, state in result["steps"])


def steps_headline(result: dict) -> str:
    """Une ligne qui dit si le traitement est allé jusqu'au bout."""
    total = len(STEP_LABELS)
    if result["status"] == "cancelled":
        return "Étapes : aucune, le document n'a pas été traité"
    if result["stopped_at"]:
        return (f"Étapes : arrêt à « {STEP_LABELS[result['stopped_at']]} » "
                f"({len(result['steps'])} sur {total})")
    return f"Étapes : les {total} ont été exécutées"


def improvement_count(result: dict) -> int:
    """Nombre d'améliorations réellement appliquées à ce document."""
    return len(result["actions"]) if result["status"] == "done" else 0


def gain_percent(result: dict) -> int:
    """Gain de place en pourcentage, négatif si le fichier a grossi."""
    before, after = result["size_before"], result["size_after"]
    return round((before - after) * 100 / before) if before else 0


def _size_change(result: dict) -> str:
    before, after = human_size(result["size_before"]), human_size(result["size_after"])
    percent = gain_percent(result)
    if not percent:
        return f"taille inchangée ({after})"
    return (f"{before} → {after}, soit {abs(percent)} % de "
            f"{'moins' if percent > 0 else 'plus'}")
