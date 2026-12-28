"""Decide which text of a Word document is hidden, and put the pieces of one passage together.

Text can be hidden by the formatting on it or by any of the styles that apply
to it. Word cancels the setting when two styles have it. We do not: text that
is shown and reported does less harm than hidden text that is not.
"""

from collections.abc import Iterable
from dataclasses import dataclass, field
from enum import StrEnum
from typing import Final, NamedTuple


@dataclass(slots=True)
class Style:
    """One definition of a style. `is_hidden` is None where it says nothing."""

    name: str = ""
    type: str = "paragraph"
    based_on: str = ""
    is_default: bool = False
    is_hidden: bool | None = None


@dataclass(slots=True)
class StyleSheet:
    """The styles of a document and of its building blocks, together.

    Where two define one name, or are the default of one type, the hidden one wins.
    """

    # The formatting of all text that no style changes.
    hides_by_default: bool = False
    _names: set[str] = field(default_factory=set[str])
    _hidden: set[str] = field(default_factory=set[str])
    # The styles that take the setting from another, by the name of that other.
    _based_on: dict[str, list[str]] = field(default_factory=dict[str, list[str]])
    _defaults: dict[str, set[str]] = field(default_factory=dict[str, set[str]])

    def add(self, style: Style) -> None:
        self._names.add(style.name)
        if style.is_default:
            self._defaults.setdefault(style.type, set()).add(style.name)
        if style.is_hidden:
            self._hide(style.name)
        elif style.is_hidden is None and style.based_on:
            if style.based_on in self._hidden:
                self._hide(style.name)
            else:
                self._based_on.setdefault(style.based_on, []).append(style.name)

    def _hide(self, name: str) -> None:
        """Hide a style and every one that takes the setting from it, each once."""
        waiting = [name]
        while waiting:
            hidden = waiting.pop()
            self._hidden.add(hidden)
            waiting += self._based_on.pop(hidden, [])

    def hides(self, name: str, style_type: str) -> bool:
        """Whether a style hides text. Without one, the default style of its type counts.

        Word takes the default too when no style has the name.
        """
        if name in self._names:
            return name in self._hidden
        return not self._hidden.isdisjoint(self._defaults.get(style_type, ()))


class PassageField(StrEnum):
    """Why a passage is not on the page, by the name its field has in the report."""

    DELETED = "w:delText"
    MOVED = "w:moveFrom"
    HIDDEN = "w:vanish"
    BUILDING_BLOCK = "w:docPart"


class Piece(NamedTuple):
    """The text of one run. `field` is None for text that is shown."""

    field: PassageField | None
    text: str


# Shown text only ends a passage, so its words need not be kept.
SHOWN: Final = Piece(None, "")


def passages(pieces: Iterable[Piece]) -> list[Piece]:
    """Join the pieces that follow each other and are missing from the page for one reason.

    A passage of nothing but blanks is left out: Word leaves them everywhere.
    """
    joined: list[tuple[PassageField, list[str]]] = []
    last: PassageField | None = None
    for piece in pieces:
        if piece.field is not None:
            if piece.field is not last:
                joined.append((piece.field, []))
            joined[-1][1].append(piece.text)
        last = piece.field
    texts = [Piece(field, "".join(parts)) for field, parts in joined]
    return [passage for passage in texts if passage.text.strip()]
