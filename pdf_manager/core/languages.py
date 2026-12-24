"""
languages.py
============
Langues de l'OCR : reconnaître celle d'un texte, et fournir le modèle qui la lit.

L'application est livrée avec l'anglais et le français. Les autres modèles sont
téléchargés à la demande, dans le dossier de données de l'application, depuis une
version figée du dépôt officiel de Tesseract. Un modèle dont l'empreinte n'est
pas celle attendue est refusé.

Les scripts de compilation s'en servent aussi pour remplir un dossier :

    python -m pdf_manager.core.languages tessdata eng fra
"""

from __future__ import annotations

import hashlib
import http.client
import os
import sys
import urllib.request
from typing import Callable, Iterable, List, NamedTuple, Optional

from . import files
from .log import logger

DEFAULT = ("eng", "fra")                 # livrés avec l'application

_ADDRESSES = [
    "https://cdn.jsdelivr.net/gh/tesseract-ocr/tessdata_fast@4.1.0/",
    "https://raw.githubusercontent.com/tesseract-ocr/tessdata_fast/4.1.0/",
]


class Language(NamedTuple):
    name: str
    detected: str                        # code donné par langdetect
    digest: str                          # empreinte Git du modèle


LANGUAGES = {
    "ara": Language("arabe", "ar", "c8d129c67821c1592cac46836686b057ecc203dc"),
    "bul": Language("bulgare", "bg", "1e65588d127d918ef3ba95b785b446f15827d60f"),
    "cat": Language("catalan", "ca", "3fcd350dd2bb76503de90249111fff4e3c6aa0f0"),
    "ces": Language("tchèque", "cs", "dd6fc79a62f9fcd1c7c6da06b31bb4fdb10dc173"),
    "chi_sim": Language("chinois simplifié", "zh-cn",
                        "388bac276d033d06e5ed5ba7a7ad14ae58f97dab"),
    "chi_tra": Language("chinois traditionnel", "zh-tw",
                        "1955cd8b8d076b898616e9c2c1ace65b43105356"),
    "dan": Language("danois", "da", "85501b582937493f9ae6a64ccd0a6bb0a2ea33d5"),
    "deu": Language("allemand", "de", "97ed7b2b60f2771c07040660ef0f6daf596dc7bf"),
    "ell": Language("grec", "el", "ed98ae1a88d84414da316e6eeab3232f2c68639b"),
    "eng": Language("anglais", "en", "bbef4675053b5b468cdb477053e28b1c698ba08e"),
    "est": Language("estonien", "et", "a2b52c3388358e6dfc4eb8d64d8fc6afbb3630ea"),
    "fas": Language("persan", "fa", "1a17ee02076107e73abd15d2038389150c8f824f"),
    "fin": Language("finnois", "fi", "73f92402f1891b9066e0e145f245145a2402105c"),
    "fra": Language("français", "fr", "d9e2b2160be0d1ca3b8f1bf2730fae476ef3b4a6"),
    "hin": Language("hindi", "hi", "a8f0aaec09378115b12a2c6287c57695d082aea2"),
    "hrv": Language("croate", "hr", "6dd4f8638a58eb0663e8f9a80a355c505dcf01a6"),
    "hun": Language("hongrois", "hu", "5d24fa8e922d6b57853dcb0cc490060c76643cab"),
    "ind": Language("indonésien", "id", "3013f50cd2af9aceca00e865ed889144865f0848"),
    "ita": Language("italien", "it", "edbffbe0e51892b240630b5eeabededa7e7c9c4f"),
    "jpn": Language("japonais", "ja", "c4178f89991bde90b7fdc647e3e1901868423bd0"),
    "kor": Language("coréen", "ko", "60986d44497689f3abace0b148199476d93292e1"),
    "lav": Language("letton", "lv", "71d925c8b6c73980157fd0128412b46e6e8396b5"),
    "lit": Language("lituanien", "lt", "af9e2b3cd6a65650206b7d89f1b93b51683b9692"),
    "nld": Language("néerlandais", "nl", "53ce95a9c2488a9a0228939944a184157373d0ae"),
    "nor": Language("norvégien", "no", "9209df2c9904c127437c07e16c287cdefd024e7c"),
    "pol": Language("polonais", "pl", "2382f568f0ce0c4c0a7f4380a291255514e5e97f"),
    "por": Language("portugais", "pt", "e9f373e95c66b4bf557c263721ef31f78e5bc301"),
    "ron": Language("roumain", "ro", "04cd2bc7b471431354e9446e973f3472f442e189"),
    "rus": Language("russe", "ru", "b146cb2263acbc6383f8e92ea0ce759537687bb8"),
    "slk": Language("slovaque", "sk", "ca99e3e82f69a0e16b48cdfec3c4e706758269f2"),
    "slv": Language("slovène", "sl", "835954e891897d3c8b63db48cb5c2712ef2e6b11"),
    "spa": Language("espagnol", "es", "72e901f13ca52cfe34cf239a368b9ed3c0ddaf26"),
    "swe": Language("suédois", "sv", "684e1fa66e4a55b983febf5f9ed04f26ad946e59"),
    "tha": Language("thaï", "th", "ea28de3985668cac00d261c5b91f023ea66e19cd"),
    "tur": Language("turc", "tr", "1f0b331ef29f50ceb7c44da58e38c7ec42314d0a"),
    "ukr": Language("ukrainien", "uk", "d02cf90b2911a3da66dac6ae380bcefb18dd7663"),
    "urd": Language("ourdou", "ur", "715a159d4abea25294c82971be28be215b3d1c4a"),
    "vie": Language("vietnamien", "vi", "e54a5912fb634c581c4a45ae9f37cbc021ec7140"),
}


def detect(text: str) -> Optional[str]:
    """Langue de ce texte. None si elle est inconnue, douteuse, ou le texte trop
    court pour en juger."""
    text = " ".join(text.split())
    if len(text) < 40:
        return None
    from langdetect import DetectorFactory, LangDetectException, detect_langs
    DetectorFactory.seed = 0                 # même texte, même réponse
    try:
        best = detect_langs(text)[0]
    except LangDetectException:              # ni lettres ni mots
        return None
    return next((code for code, language in LANGUAGES.items()
                 if best.prob > 0.95 and language.detected == best.lang), None)


# --------------------------------------------------------------------------- #
#  Modèles
# --------------------------------------------------------------------------- #
def own_folder() -> str:
    """Dossier des modèles ajoutés après l'installation, créé au besoin."""
    folder = os.path.join(files.data_folder(), "tessdata")
    os.makedirs(folder, exist_ok=True)
    return folder


def _folders() -> List[str]:
    """Dossiers où un modèle peut déjà se trouver, les nôtres d'abord."""
    root = files.app_folder()
    return [os.path.join(root, "tessdata"), os.path.join(root, "tesseract", "tessdata"),
            own_folder(), r"C:\Program Files\Tesseract-OCR\tessdata"]


def _model(folder: str, code: str) -> str:
    return os.path.join(folder, f"{code}.traineddata")


def present(folder: str, codes: Iterable[str]) -> List[str]:
    """Ceux de ces modèles qui sont dans ce dossier. Un vrai modèle pèse des
    centaines de Ko : plus petit, c'est le reste d'une copie interrompue."""
    paths = {code: _model(folder, code) for code in codes}
    return [code for code, path in paths.items()
            if os.path.isfile(path) and os.path.getsize(path) > 100_000]


def prepare(codes: Iterable[str], report: Callable[[float, str], None],
            download: bool = True) -> str:
    """Un dossier où se trouvent tous ces modèles (Tesseract n'en lit qu'un seul).
    L'un d'eux peut y manquer si son téléchargement a échoué : voir `present`."""
    codes = list(codes)
    for folder in _folders():
        if present(folder, codes) == codes:
            return folder
    own = own_folder()
    for code in codes:
        if present(own, [code]):
            continue
        source = next((each for each in _folders() if present(each, [code])), None)
        if source:
            with open(_model(source, code), "rb") as f:
                files.write_bytes(_model(own, code), f.read())
        elif download:
            report(0.0, f"Téléchargement du modèle « {LANGUAGES[code].name} »…")
            fetch(code, own)
    return own


def fetch(code: str, folder: str) -> bool:
    """Télécharge un modèle, et ne l'installe que s'il est authentique."""
    for address in _ADDRESSES:
        request = urllib.request.Request(f"{address}{code}.traineddata",
                                         headers={"User-Agent": "Mozilla/5.0"})
        try:
            with urllib.request.urlopen(request, timeout=60) as answer:
                data = answer.read()
        except (OSError, http.client.HTTPException) as error:
            logger.warning("Modèle %s non téléchargé de %s : %s", code, address, error)
            continue
        if digest(data) == LANGUAGES[code].digest:
            files.write_bytes(_model(folder, code), data)
            return True
        logger.warning("Modèle %s refusé, empreinte inattendue : %s", code, address)
    return False


def digest(data: bytes) -> str:
    """Empreinte d'un fichier selon Git, celle que publie le dépôt officiel."""
    return hashlib.sha1(b"blob %d\0" % len(data) + data).hexdigest()


def main(folder: str, codes: List[str]) -> int:
    """Complète un dossier de modèles. Renvoie 0 si tous s'y trouvent."""
    os.makedirs(folder, exist_ok=True)
    failed = [code for code in codes if not present(folder, [code])
              and not (code in LANGUAGES and fetch(code, folder))]
    for code in failed:
        print(f"ERREUR : modele {code} non telecharge "
              f"({'connexion ?' if code in LANGUAGES else 'code inconnu'}).")
    return 1 if failed else 0


if __name__ == "__main__":
    raise SystemExit(main(sys.argv[1], sys.argv[2:]))
