"""The categories a metadata field can have, and how a table of fields is written."""

import re
from collections.abc import Mapping
from enum import StrEnum
from typing import Final


class FileCategoryKey(StrEnum):
    """The kinds of detail that metadata can give away, in the order the report lists them."""

    POSITION = "position"
    PLACE = "place"
    PERSON = "person"
    CONTACT = "contact"
    SERIAL_NUMBER = "serial_number"
    DEVICE = "device"
    SOFTWARE = "software"
    TIME = "time"
    LANGUAGE = "language"
    IDENTIFIER = "identifier"
    EDIT_HISTORY = "edit_history"
    DELETED_TEXT = "deleted_text"
    HIDDEN_TEXT = "hidden_text"
    FILE_NAME = "file_name"
    FREE_TEXT = "free_text"
    PREVIEW = "preview"


_EMPTY: Final = re.compile(r"")


def words(text: str) -> frozenset[str]:
    """The names in a list that is written with spaces between them."""
    return frozenset(text.split())


type FieldTable = dict[str, FileCategoryKey | None]


def table(
    harmless: str, categories: Mapping[FileCategoryKey, str], *, prefix: str = ""
) -> FieldTable:
    """A table from names separated by spaces. A name given twice is a mistake here."""
    rows: list[tuple[str, FileCategoryKey | None]] = [(name, None) for name in harmless.split()]
    rows += [(name, key) for key, names in categories.items() for name in names.split()]
    fields = {f"{prefix}{name}": key for name, key in rows}
    if len(fields) != len(rows):
        message = f"A field is in the table twice (prefix {prefix!r})."
        raise ValueError(message)
    return fields


def containers(names: str) -> tuple[FieldTable, dict[str, re.Pattern[str]]]:
    """Elements that only hold other elements, with the shape that says they are empty."""
    return table(names, {}), dict.fromkeys(names.split(), _EMPTY)
