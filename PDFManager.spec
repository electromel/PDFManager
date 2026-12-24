# -*- mode: python ; coding: utf-8 -*-
"""Recette PyInstaller de PDF Manager (appelée par build.bat).

N'embarque que ce dont l'application se sert : les modules Qt importés et leurs
extensions utiles, et de Tesseract le seul moteur de reconnaissance (pas ses
outils d'entraînement ni leurs bibliothèques).
"""
import os
import re

import pefile
from PyInstaller.utils.win32.versioninfo import (
    FixedFileInfo, StringFileInfo, StringStruct, StringTable, VarFileInfo,
    VarStruct, VSVersionInfo,
)

ROOT = SPECPATH
TESSERACT = os.path.join(ROOT, "tesseract")

with open(os.path.join(ROOT, "pdf_manager", "__init__.py"), encoding="utf-8") as f:
    VERSION = re.search(r'__version__ = "([^"]+)"', f.read()).group(1)


def tesseract_files():
    """tesseract.exe et les seules DLL qu'il charge, directement ou non."""
    present = {name.lower(): name for name in os.listdir(TESSERACT)}
    todo, kept = ["tesseract.exe"], []
    while todo:
        name = todo.pop().lower()
        if name in kept or name not in present:      # déjà vu, ou DLL de Windows
            continue
        kept.append(name)
        pe = pefile.PE(os.path.join(TESSERACT, present[name]), fast_load=True)
        pe.parse_data_directories(directories=[
            pefile.DIRECTORY_ENTRY["IMAGE_DIRECTORY_ENTRY_IMPORT"],
            pefile.DIRECTORY_ENTRY["IMAGE_DIRECTORY_ENTRY_DELAY_IMPORT"],
        ])
        for table in ("DIRECTORY_ENTRY_IMPORT", "DIRECTORY_ENTRY_DELAY_IMPORT"):
            todo += [entry.dll.decode() for entry in getattr(pe, table, [])]
        pe.close()
    return [os.path.join(TESSERACT, present[name]) for name in kept]


def windows_version():
    """Propriétés du fichier .exe (clic droit > Propriétés > Détails)."""
    numbers = tuple(int(n) for n in (VERSION.split(".") + ["0"] * 4)[:4])
    strings = StringTable("040C04B0", [
        StringStruct("FileDescription", "PDF Manager"),
        StringStruct("FileVersion", VERSION),
        StringStruct("InternalName", "PDFManager"),
        StringStruct("OriginalFilename", "PDFManager.exe"),
        StringStruct("ProductName", "PDF Manager"),
        StringStruct("ProductVersion", VERSION),
    ])
    return VSVersionInfo(
        ffi=FixedFileInfo(filevers=numbers, prodvers=numbers),
        kids=[StringFileInfo([strings]),
              VarFileInfo([VarStruct("Translation", [0x040C, 1200])])],
    )


datas = [(path, "tesseract") for path in tesseract_files()]
datas += [(os.path.join(TESSERACT, "doc", "LICENSE"), "tesseract")]
datas += [(os.path.join(ROOT, "tessdata", "*.traineddata"), "tessdata"),
          (os.path.join(ROOT, "assets"), "assets")]

a = Analysis(
    [os.path.join(ROOT, "run.py")],
    pathex=[ROOT],
    datas=datas,
    excludes=["tkinter", "unittest", "pydoc", "numpy"],
)

# Les extensions de Qt entraînent des modules entiers dont l'application ne se
# sert pas : clavier virtuel (et avec lui QML et Quick), rendu OpenGL logiciel,
# lecteur PDF de Qt, réseau chiffré.
UNUSED = re.compile(
    r"Qt6(Qml|Quick|VirtualKeyboard|Pdf|OpenGL|ShaderTools)"
    r"|opengl32sw|qtvirtualkeyboard|qpdf\.dll|qtuiotouch|qdirect2d|qminimal"
    r"|plugins[\\/](tls|networkinformation)", re.IGNORECASE)
a.binaries = [entry for entry in a.binaries if not UNUSED.search(entry[0])]
# Traductions de Qt : le français suffit.
a.datas = [entry for entry in a.datas
           if "translations" not in entry[0]
           or os.path.basename(entry[0]) in ("qtbase_fr.qm", "qt_fr.qm")]

exe = EXE(
    PYZ(a.pure),
    a.scripts,
    exclude_binaries=True,
    name="PDFManager",
    icon=os.path.join(ROOT, "assets", "app_icon.ico"),
    version=windows_version(),
    console=False,
    upx=False,
)
coll = COLLECT(exe, a.binaries, a.datas, name="PDFManager", upx=False)
