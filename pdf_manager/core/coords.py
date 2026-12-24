"""
coords.py
=========
Coordonnées affichées et coordonnées internes d'une page.

L'interface raisonne sur la page telle qu'elle s'affiche, rotation comprise. Le
PDF, lui, range textes et annotations dans le repère de la page non pivotée. La
conversion se fait ici, une fois pour toutes.
"""

from __future__ import annotations

import pymupdf


def to_pdf(page: "pymupdf.Page", point) -> "pymupdf.Point":
    """Point affiché, en coordonnées internes."""
    return pymupdf.Point(point) * page.derotation_matrix


def rect_to_pdf(page: "pymupdf.Page", rect) -> "pymupdf.Rect":
    """Rectangle affiché, en coordonnées internes."""
    return (pymupdf.Rect(rect) * page.derotation_matrix).normalize()


def rect_to_view(page: "pymupdf.Page", rect) -> "pymupdf.Rect":
    """Rectangle interne, tel qu'il s'affiche."""
    return (pymupdf.Rect(rect) * page.rotation_matrix).normalize()


def shift_to_pdf(page: "pymupdf.Page", dx: float, dy: float) -> "pymupdf.Point":
    """Déplacement à l'écran, en coordonnées internes : la rotation de la page
    échange et inverse les axes."""
    return to_pdf(page, (dx, dy)) - to_pdf(page, (0, 0))


def matrix_to_content(page: "pymupdf.Page") -> "pymupdf.Matrix":
    """De la page affichée au repère de son contenu, pour y écrire directement."""
    turn, rotation = page.derotation_matrix, page.rotation
    # PyMuPDF oublie le rognage de la page quand elle est aussi pivotée.
    page.set_rotation(0)
    try:
        return turn * ~page.transformation_matrix
    finally:
        page.set_rotation(rotation)
