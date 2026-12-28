"""Put the field codes of a Word document together, which are split over many runs of text.

A field begins, may separate its code from its result, and ends, each with a
mark of its own. Fields nest, and in a hostile file the marks do not match.
"""

from collections.abc import Callable
from dataclasses import dataclass, field

from exposure_check.core.field_codes import is_harmless_code
from exposure_check.core.word_fields import DELETED_CODE, FIELD_CODE

type Report = Callable[[str, str], None]


@dataclass(slots=True)
class _Field:
    """A field that has begun. Its code goes on until the mark that separates or ends it."""

    # The field around this one whose code is still going on.
    around: _Field | None
    is_code: bool = True
    is_deleted: bool = False
    texts: list[str] = field(default_factory=list[str])


class FieldCodes:
    """The open fields of one text, such as a text box. `report` gets every code that is not
    harmless, with the name of its field."""

    def __init__(self, report: Report) -> None:
        self._report = report
        self._open: list[_Field] = []

    def begin(self) -> None:
        self._open.append(_Field(self._around()))

    def separate(self) -> None:
        if self._open:
            self._open[-1].is_code = False

    def end(self) -> None:
        if self._open:
            closed = self._open.pop()
            self._judge("".join(closed.texts), is_deleted=closed.is_deleted)

    def add_code(self, text: str, *, is_deleted: bool) -> None:
        around = self._around()
        if around is None:
            self._judge(text, is_deleted=is_deleted)
        else:
            around.texts.append(text)
            around.is_deleted |= is_deleted

    def add_text(self, text: str) -> None:
        """The result of a field inside the code of another is part of that code, not shown."""
        around = self._around()
        if around is not None:
            around.texts.append(text)

    def close(self) -> None:
        """End every field that has no end."""
        while self._open:
            self.end()

    def _around(self) -> _Field | None:
        if not self._open:
            return None
        last = self._open[-1]
        return last if last.is_code else last.around

    def _judge(self, code: str, *, is_deleted: bool) -> None:
        if not is_harmless_code(code):
            self._report(DELETED_CODE if is_deleted else FIELD_CODE, code)
