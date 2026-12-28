"""Follow the text of a Word document through its paragraphs, runs and tables.

A run is text with one formatting. What the page does not show of it, because
it was deleted, moved or hidden, is put together into passages. All of these
nest: a run can hold a text box with paragraphs, and a cell another table.
"""

from collections.abc import Callable
from dataclasses import dataclass, field

from exposure_check.core.word_names import is_placeholder
from exposure_check.core.word_styles import SHOWN, PassageField, Piece, StyleSheet, passages

type Report = Callable[[str, str], None]


@dataclass(slots=True)
class _Paragraph:
    style: str = ""
    pieces: list[Piece] = field(default_factory=list[Piece])

    def add(self, piece: Piece) -> None:
        # A document is mostly shown text, of which one piece is as good as many.
        if piece is not SHOWN or (self.pieces and self.pieces[-1] is not SHOWN):
            self.pieces.append(piece)


@dataclass(slots=True)
class _Run:
    """What is in a run. Its formatting is known only when it ends."""

    is_in_hidden_run: bool = False
    style: str = ""
    is_hidden: bool | None = None
    pieces: list[Piece] = field(default_factory=list[Piece])


@dataclass(slots=True)
class _Table:
    """An open table, with what it takes over from the one around it."""

    is_in_hidden_table: bool
    is_in_deleted_cell: bool
    is_hidden: bool
    is_row_deleted: bool = False
    is_cell_deleted: bool = False

    @property
    def is_deleted(self) -> bool:
        return self.is_in_deleted_cell or self.is_row_deleted or self.is_cell_deleted


class Layout:
    """The open paragraphs, runs and tables of one part.

    `usual` is what text is that the page would show if this part were a page.
    `report` gets each passage, and `show` each piece of text that is shown.
    """

    def __init__(
        self,
        styles: StyleSheet,
        usual: PassageField | None,
        report: Report,
        show: Callable[[str], None],
    ) -> None:
        self._styles = styles
        self._usual = usual
        self._report = report
        self._show = show
        # Text outside any paragraph is damage, and counts as one of its own.
        self._paragraphs = [_Paragraph()]
        self._runs: list[_Run] = []
        self._tables: list[_Table] = []
        self._removed: list[PassageField] = []
        # Whether each open phantom of an equation is invisible: it keeps the room of its text.
        self._phantoms: list[bool] = []

    # --- Text ---

    def open_removed(self, why: PassageField) -> None:
        self._removed.append(why)

    def close_removed(self) -> None:
        self._removed.pop()

    def add_text(self, text: str, *, is_deleted: bool = False) -> None:
        piece = Piece(self._why_removed(is_deleted=is_deleted), text)
        if self._runs:
            self._runs[-1].pieces.append(piece)
        else:
            self._add_run(_Run(pieces=[piece]))

    def _why_removed(self, *, is_deleted: bool) -> PassageField | None:
        if self._removed:
            return self._removed[-1]
        if is_deleted or (self._tables and self._tables[-1].is_deleted):
            return PassageField.DELETED
        return None

    # --- Runs ---

    def open_run(self) -> None:
        self._runs.append(_Run(bool(self._runs) and self._hides(self._runs[-1])))

    def close_run(self) -> None:
        self._add_run(self._runs.pop())

    def set_run_style(self, style: str) -> None:
        if self._runs:
            self._runs[-1].style = style

    def set_hidden(self, *, is_hidden: bool) -> None:
        if self._runs:
            # Two settings can hide a run, and either is enough.
            self._runs[-1].is_hidden = is_hidden or self._runs[-1].is_hidden is True

    def _add_run(self, run: _Run) -> None:
        if not run.pieces:
            return
        usual = PassageField.HIDDEN if self._hides(run) else self._usual
        paragraph = self._paragraphs[-1]
        for piece in run.pieces:
            if piece.field is not None:
                paragraph.add(piece)
            elif usual is not None:
                paragraph.add(Piece(usual, piece.text))
            else:
                paragraph.add(SHOWN)
                self._show(piece.text)

    def _hides(self, run: _Run) -> bool:
        """Whether the page leaves out the text of a run, as its formatting and styles say."""
        if run.is_in_hidden_run or any(self._phantoms[-1:]):
            return True
        if run.is_hidden is not None:
            return run.is_hidden
        return (
            self._styles.hides_by_default
            or self._styles.hides(run.style, "character")
            or self._styles.hides(self._paragraphs[-1].style, "paragraph")
            or (bool(self._tables) and self._tables[-1].is_hidden)
        )

    # --- Equations ---

    def open_phantom(self) -> None:
        self._phantoms.append(any(self._phantoms[-1:]))

    def hide_phantom(self) -> None:
        if self._phantoms:
            self._phantoms[-1] = True

    def close_phantom(self) -> None:
        self._phantoms.pop()

    # --- Paragraphs ---

    def open_paragraph(self) -> None:
        self._paragraphs.append(_Paragraph())

    def close_paragraph(self) -> None:
        for passage in passages(self._paragraphs.pop().pieces):
            is_example = passage.field is PassageField.BUILDING_BLOCK and is_placeholder(
                passage.text
            )
            if passage.field is not None and not is_example:
                self._report(passage.field, passage.text)

    def set_paragraph_style(self, style: str) -> None:
        self._paragraphs[-1].style = style

    # --- Tables ---

    def open_table(self) -> None:
        is_in_hidden = bool(self._tables) and self._tables[-1].is_hidden
        is_in_deleted = bool(self._tables) and self._tables[-1].is_deleted
        is_hidden = is_in_hidden or self._styles.hides("", "table")
        self._tables.append(_Table(is_in_hidden, is_in_deleted, is_hidden))

    def close_table(self) -> None:
        self._tables.pop()

    def set_table_style(self, style: str) -> None:
        if self._tables:
            table = self._tables[-1]
            table.is_hidden = table.is_in_hidden_table or self._styles.hides(style, "table")

    def open_row(self) -> None:
        if self._tables:
            self._tables[-1].is_row_deleted = False

    def open_cell(self) -> None:
        if self._tables:
            self._tables[-1].is_cell_deleted = False

    def delete_row(self) -> None:
        if self._tables:
            self._tables[-1].is_row_deleted = True

    def delete_cell(self) -> None:
        if self._tables:
            self._tables[-1].is_cell_deleted = True
