"""
forms.py
========
Cases à cocher des formulaires PDF.
"""

from __future__ import annotations

from typing import Iterator, Optional

import pymupdf

from . import coords


def _checkboxes(page: "pymupdf.Page") -> Iterator["pymupdf.Widget"]:
    return page.widgets(types=[pymupdf.PDF_WIDGET_TYPE_CHECKBOX])


def _is_checked(widget: "pymupdf.Widget") -> bool:
    value = widget.field_value
    if isinstance(value, bool):
        return value
    return str(value).strip().lower() not in ("", "off", "false", "0", "none")


def checkbox_at(doc: "pymupdf.Document", index: int, point) -> Optional[dict]:
    """Case à cocher sous ce point affiché, ou None."""
    page = doc[index]
    point = coords.to_pdf(page, point)
    for widget in _checkboxes(page):
        if point in widget.rect:
            return {"xref": widget.xref, "name": widget.field_name or "",
                    "checked": _is_checked(widget)}
    return None


def set_checkbox(doc: "pymupdf.Document", index: int, xref: int, checked: bool) -> bool:
    """Coche ou décoche une case de cette page."""
    page = doc[index]                    # à garder : le champ en dépend
    widget = page.load_widget(xref)
    widget.field_value = checked
    widget.update()
    return True


def count_checkboxes(doc: "pymupdf.Document", index: int) -> int:
    return sum(1 for _widget in _checkboxes(doc[index]))
