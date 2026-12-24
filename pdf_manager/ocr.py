"""
ocr.py
======
Reconnaissance de texte par **Tesseract**, dont le moteur (tesseract.exe) est
livré avec l'application. Les images de pages lui sont transmises par son entrée
standard : aucune copie d'un document n'est écrite sur le disque.

Robustesse :
- Les modèles de langue sont gérés dans un dossier ACCESSIBLE EN ÉCRITURE
  (sous %LOCALAPPDATA%). Au besoin, eng/fra y sont copiés depuis l'installation
  Tesseract trouvée, ou téléchargés depuis le dépôt officiel tessdata_fast.
- La couche de texte cherchable est construite par l'application (via PyMuPDF)
  à partir des positions de mots renvoyées par Tesseract : aucune dépendance à
  pdf.ttf ni aux fichiers configs d'une installation complète.

API : `is_available()` et `recognise()`.
"""

from __future__ import annotations

import os
import shutil
import subprocess
import sys
import urllib.request
from typing import Callable, List, Optional

import fitz  # PyMuPDF

from . import files

DEFAULT_LANGS = ["eng", "fra"]

MISSING_ENGINE = ("Moteur Tesseract introuvable. Placez-le dans le dossier "
                  "« tesseract » (voir README) ou installez Tesseract-OCR.")

_TESSDATA_URLS = [
    "https://cdn.jsdelivr.net/gh/tesseract-ocr/tessdata_fast@main/{lang}.traineddata",
    "https://raw.githubusercontent.com/tesseract-ocr/tessdata_fast/main/{lang}.traineddata",
    "https://github.com/tesseract-ocr/tessdata_fast/raw/main/{lang}.traineddata",
]

_LANGDETECT_TO_TESS = {
    "en": "eng", "fr": "fra", "de": "deu", "es": "spa", "it": "ita",
    "pt": "por", "nl": "nld", "ca": "cat", "ro": "ron", "id": "ind",
    "vi": "vie", "tr": "tur", "pl": "pol", "cs": "ces", "sk": "slk",
    "hu": "hun", "da": "dan", "sv": "swe", "no": "nor", "nb": "nor",
    "fi": "fin", "hr": "hrv", "sl": "slv", "et": "est", "lt": "lit",
    "lv": "lav", "ru": "rus", "uk": "ukr", "bg": "bul", "el": "ell",
    "ar": "ara", "fa": "fas", "ur": "urd", "hi": "hin", "th": "tha",
    "ja": "jpn", "ko": "kor", "zh-cn": "chi_sim", "zh-tw": "chi_tra",
}


# --------------------------------------------------------------------------- #
#  Localisation du moteur Tesseract
# --------------------------------------------------------------------------- #
def _app_root() -> str:
    if getattr(sys, "frozen", False):
        return getattr(sys, "_MEIPASS", os.path.dirname(sys.executable))
    return os.path.dirname(os.path.dirname(os.path.abspath(__file__)))


def _find_tesseract() -> Optional[str]:
    """Chemin de l'exécutable tesseract (embarqué, installé, ou dans le PATH)."""
    root = _app_root()
    candidates = [
        os.path.join(root, "tesseract", "tesseract.exe"),
        os.path.join(root, "tesseract", "tesseract"),
        r"C:\Program Files\Tesseract-OCR\tesseract.exe",
        r"C:\Program Files (x86)\Tesseract-OCR\tesseract.exe",
    ]
    for c in candidates:
        if os.path.isfile(c):
            return c
    return shutil.which("tesseract")


def is_available() -> bool:
    return _find_tesseract() is not None


# --------------------------------------------------------------------------- #
#  Dossier de langues accessible en écriture
# --------------------------------------------------------------------------- #
def _has_models(d: Optional[str]) -> bool:
    try:
        return bool(d) and os.path.isdir(d) and any(
            f.endswith(".traineddata") for f in os.listdir(d)
        )
    except OSError:
        return False


def _valid_model(path: str) -> bool:
    """Un .traineddata valide pèse au moins ~100 Ko (évite les fichiers vides,
    partiels ou les espaces réservés OneDrive non synchronisés)."""
    try:
        return os.path.isfile(path) and os.path.getsize(path) > 100000
    except OSError:
        return False


def _work_tessdata() -> str:
    """Dossier tessdata persistant et accessible en écriture."""
    d = os.path.join(files.data_folder(), "tessdata")
    os.makedirs(d, exist_ok=True)
    return d


def _source_tessdatas(tess_cmd: Optional[str]) -> List[str]:
    """Dossiers tessdata existants où piocher des modèles déjà présents."""
    dirs: List[str] = []
    if tess_cmd:
        dirs.append(os.path.join(os.path.dirname(tess_cmd), "tessdata"))
    dirs.append(os.path.join(_app_root(), "tessdata"))
    env = os.environ.get("TESSDATA_PREFIX")
    if env:
        dirs.append(env)
        dirs.append(os.path.join(env, "tessdata"))
    dirs += [
        r"C:\Program Files\Tesseract-OCR\tessdata",
        r"C:\Program Files (x86)\Tesseract-OCR\tessdata",
    ]
    import glob
    dirs += glob.glob("/usr/share/tesseract-ocr/*/tessdata")
    # dédoublonne en conservant l'ordre
    seen, out = set(), []
    for d in dirs:
        if d and d not in seen:
            seen.add(d); out.append(d)
    return out


def _download_lang(lang: str, dest_dir: str,
                   progress: Optional[Callable] = None) -> bool:
    target = os.path.join(dest_dir, f"{lang}.traineddata")
    if progress:
        progress(0.0, f"Téléchargement du modèle « {lang} »…")
    for url in _TESSDATA_URLS:
        try:
            req = urllib.request.Request(
                url.format(lang=lang), headers={"User-Agent": "Mozilla/5.0"}
            )
            with urllib.request.urlopen(req, timeout=120) as r, open(target, "wb") as f:
                shutil.copyfileobj(r, f)
            if os.path.getsize(target) > 300000:
                return True
        except Exception:
            continue
    if os.path.isfile(target):
        try:
            os.remove(target)
        except OSError:
            pass
    return False


def _prepare_langs(tess_cmd: Optional[str], langs: List[str],
                   progress: Optional[Callable] = None,
                   download: bool = True) -> str:
    """S'assure que chaque langue demandée est disponible dans le dossier de
    travail (copie depuis une install existante, sinon téléchargement).
    Renvoie le dossier tessdata de travail."""
    work = _work_tessdata()
    sources = [d for d in _source_tessdatas(tess_cmd) if _has_models(d)]
    for lang in langs:
        tgt = os.path.join(work, f"{lang}.traineddata")

        # Cherche un modèle VALIDE dans une source (priorité au modèle embarqué).
        src_model = None
        for s in sources:
            sp = os.path.join(s, f"{lang}.traineddata")
            if _valid_model(sp):
                src_model = sp
                break

        if src_model:
            # (Re)copie si la cible est absente OU de taille differente :
            # cela remplace tout fichier local invalide/corrompu.
            try:
                need = (not os.path.isfile(tgt)) or \
                    os.path.getsize(tgt) != os.path.getsize(src_model)
            except OSError:
                need = True
            if need:
                try:
                    if os.path.isfile(tgt):
                        os.remove(tgt)
                    shutil.copyfile(src_model, tgt)
                except OSError:
                    pass
            continue

        # Pas de source valide : si la cible est deja bonne on garde, sinon
        # on supprime un eventuel fichier invalide puis on telecharge.
        if _valid_model(tgt):
            continue
        if os.path.isfile(tgt):
            try:
                os.remove(tgt)
            except OSError:
                pass
        if download:
            _download_lang(lang, work, progress)
    return work


def _available(work: str, langs: List[str]) -> List[str]:
    """Sous-ensemble des langues réellement présentes dans le dossier work."""
    return [l for l in langs if _valid_model(os.path.join(work, f"{l}.traineddata"))]


def _detect_language(text: str) -> Optional[str]:
    text = (text or "").strip()
    if len(text) < 12:
        return None
    try:
        from langdetect import detect
        return _LANGDETECT_TO_TESS.get(detect(text))
    except Exception:
        return None


# --------------------------------------------------------------------------- #
#  Moteur
# --------------------------------------------------------------------------- #
def _page_image(doc: "fitz.Document", index: int, zoom: float) -> bytes:
    return doc[index].get_pixmap(matrix=fitz.Matrix(zoom, zoom),
                                 alpha=False).tobytes("png")


def _run_engine(engine: str, models: str, image: bytes, languages: str,
                *options: str) -> str:
    """Ce que Tesseract lit dans une image."""
    done = subprocess.run(
        [engine, "stdin", "stdout", "-l", languages, *options],
        input=image, capture_output=True,
        env={**os.environ, "TESSDATA_PREFIX": models},
        creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
    if done.returncode:
        detail = done.stderr.decode("utf-8", "replace").strip()
        raise RuntimeError(f"Le moteur OCR a échoué : {detail[-300:]}")
    return done.stdout.decode("utf-8", "replace")


def _columns(tsv: str) -> dict:
    """Tableau de Tesseract, par colonne : {"text": […], "left": […], …}."""
    header, *rows = [line.rstrip("\r").split("\t") for line in tsv.split("\n") if line]
    columns: dict = {name: [] for name in header}
    for row in rows:
        row += [""] * (len(header) - len(row))
        for name, value in zip(header, row):
            columns[name].append(value if name == "text" else float(value))
    return columns


# --------------------------------------------------------------------------- #
#  Couche de texte (construite par nous -> indépendante de pdf.ttf)
# --------------------------------------------------------------------------- #
def _insert_text_layer(page: "fitz.Page", data: dict, zoom: float) -> None:
    """Écrit une couche de texte invisible, regroupée par LIGNE, à partir de la
    sortie image_to_data (recherche de phrases possible)."""
    n = len(data.get("text", []))
    lines: dict = {}
    for i in range(n):
        txt = (data["text"][i] or "").strip()
        if not txt:
            continue
        try:
            conf = float(data["conf"][i])
        except (ValueError, TypeError):
            conf = -1
        if conf < 30:
            continue
        key = (data["block_num"][i], data["par_num"][i], data["line_num"][i])
        left = data["left"][i]
        top = data["top"][i]
        right = left + data["width"][i]
        bottom = top + data["height"][i]
        entry = lines.get(key)
        if entry is None:
            lines[key] = [txt, left, top, right, bottom]
        else:
            entry[0] += " " + txt
            entry[1] = min(entry[1], left)
            entry[2] = min(entry[2], top)
            entry[3] = max(entry[3], right)
            entry[4] = max(entry[4], bottom)

    for txt, left, top, right, bottom in lines.values():
        x0 = left / zoom
        y0 = top / zoom
        h = (bottom - top) / zoom
        if h <= 0:
            continue
        fontsize = max(4.0, h * 0.85)
        try:
            # Tesseract travaille sur l'image de la page affichée : on revient
            # aux coordonnées internes (page pivotée) et on tourne le texte
            # avec elle, sinon la couche cherchable est décalée.
            page.insert_text(
                fitz.Point(x0, y0 + h * 0.85) * page.derotation_matrix,
                txt, fontsize=fontsize, render_mode=3, fontname="helv",
                rotate=page.rotation,
            )
        except Exception:
            continue


def recognise(doc: "fitz.Document",
              progress: Optional[Callable[[float, str], None]] = None,
              zoom: float = 2.5, download: bool = True) -> str:
    """Ajoute au document le texte reconnu sur chaque page. Renvoie la langue.

    `progress` reçoit la part de travail faite (0 à 1) et un message. Un modèle
    de langue manquant est téléchargé, sauf si `download` est faux."""
    engine = _find_tesseract()
    if not engine:
        raise RuntimeError(MISSING_ENGINE)
    report = progress or (lambda _done, _message: None)

    # Langues par défaut prêtes (copiées ou téléchargées) dans un dossier writable.
    report(0.0, "Préparation des langues…")
    models = _prepare_langs(engine, DEFAULT_LANGS, report, download)
    base = _available(models, DEFAULT_LANGS)
    if not base:
        # repli : un dossier tessdata existant contient peut-être déjà eng/fra
        for source in _source_tessdatas(engine):
            base = _available(source, DEFAULT_LANGS)
            if base:
                models = source
                break
    if not base:
        raise RuntimeError(
            "Aucun modèle de langue disponible.\n"
            "Placez eng.traineddata (et fra.traineddata) dans :\n"
            f"{_work_tessdata()}\n"
            "puis relancez l'OCR."
        )
    languages = "+".join(base)               # ex. "eng+fra" ou "eng"
    total = doc.page_count

    # 1) Détection de la langue.
    report(0.0, "Détection de la langue…")
    detected = None
    for index in range(min(total, 3)):
        detected = _detect_language(_run_engine(
            engine, models, _page_image(doc, index, zoom), languages))
        if detected:
            break
    label = detected or f"{languages} (par défaut)"
    if detected and detected not in DEFAULT_LANGS:
        _prepare_langs(engine, [detected], report, download)
        if _available(models, [detected]):
            languages = f"{detected}+{base[0]}"
        else:
            label = f"{languages} (langue {detected} indisponible)"

    # 2) OCR page par page + couche de texte.
    for index in range(total):
        report(index / total, f"Reconnaissance de la page {index + 1} sur {total}…")
        table = _run_engine(engine, models, _page_image(doc, index, zoom),
                            languages, "-c", "tessedit_create_tsv=1")
        _insert_text_layer(doc[index], _columns(table), zoom)
    return label
