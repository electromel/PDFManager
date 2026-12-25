"""
history.py
==========
États successifs d'un document, pour annuler et rétablir.

Un état est une copie complète du document : revenir en arrière rend exactement ce
qui s'y trouvait, quelle qu'ait été la modification. Deux états voisins ont presque
tout en commun, et ce qu'ils partagent n'est gardé qu'une fois : après une
annotation, un état de plus pèse quelques kilo-octets, même pour un long document.
"""

from __future__ import annotations

from typing import Dict, List, NamedTuple, Optional, Tuple

_MEMORY = 256 * 1024 * 1024      # en plus d'une copie du document ; au-delà, les
                                 # états les plus anciens sont oubliés
_CUT = b"endobj"                 # fin de chaque objet d'un PDF


class _State(NamedTuple):
    parts: List[bytes]
    weight: int                  # octets que l'état voisin n'avait pas
    revision: int
    page: Optional[int]          # seule page qui change d'un état à l'autre, ou None


class History:
    def __init__(self, saved: bool = True):
        """`saved` : le document est-il, au départ, ce que contient le fichier ?"""
        self._past: List[_State] = []
        self._future: List[_State] = []
        self._known: Dict[bytes, bytes] = {}         # morceaux du dernier état gardé
        self._revision = self._last = 0
        self._saved: Optional[int] = 0 if saved else None    # révision du fichier

    @property
    def modified(self) -> bool:
        """Le document diffère-t-il de ce qui est enregistré ?"""
        return self._revision != self._saved

    def mark_saved(self) -> None:
        self._saved = self._revision

    @property
    def can_undo(self) -> bool:
        return bool(self._past)

    @property
    def can_redo(self) -> bool:
        return bool(self._future)

    def record(self, before: bytes, page: Optional[int] = None) -> None:
        """Une modification vient d'avoir lieu ; `before` est l'état d'avant."""
        self._past.append(self._state(before, page))
        self._future.clear()
        self._last += 1
        self._revision = self._last
        while sum(state.weight for state in self._past[1:]) > _MEMORY:
            del self._past[0]

    def undo(self, current: bytes) -> Tuple[bytes, Optional[int]]:
        """État précédent, et la seule page qui change s'il n'y en a qu'une.
        `current` est l'état actuel, à retrouver par `redo`."""
        return self._move(self._past, self._future, current)

    def redo(self, current: bytes) -> Tuple[bytes, Optional[int]]:
        return self._move(self._future, self._past, current)

    def _move(self, source: List[_State], target: List[_State], current: bytes):
        state = source.pop()
        target.append(self._state(current, state.page))
        self._revision = state.revision
        return _CUT.join(state.parts), state.page

    def _state(self, data: bytes, page: Optional[int]) -> _State:
        """L'état actuel, coupé en morceaux ; ceux du dernier état gardé sont repris."""
        parts, weight = [], 0
        for part in data.split(_CUT):
            known = self._known.get(part)
            weight += 0 if known is not None else len(part)
            parts.append(part if known is None else known)
        self._known = {part: part for part in parts}
        return _State(parts, weight, self._revision, page)
