"""Decide what each field an inspector found gives away.

The inspector gives plain facts. Here each field is looked up in a strict table
that gives one of our categories, or says that the field is known to be
harmless. A field that is not in the table is neither: it is counted and named,
and the file is not fully checked. The same goes for a harmless field that
holds something else than the setting it is for.
"""

import re
from collections.abc import Iterable, Mapping
from dataclasses import dataclass
from types import MappingProxyType
from typing import Final

from exposure_check.core.field_table import FileCategoryKey
from exposure_check.core.field_tables import DATA_FIELDS, FIELDS, SETTING_WORDS
from exposure_check.core.file_read import (
    MAX_TEXT_LENGTH,
    MetadataKind,
    Observation,
    Value,
    ValueForm,
)
from exposure_check.core.office_fields import MADE_UP_NAMES, SHAPES

# What is shown for each category, and how many unknown fields are named. The
# report gives the total too. A name that is cut off is the worst to lose, so
# there is more room for people.
MAX_FIELDS_SHOWN: Final = 20
MAX_PERSONS_SHOWN: Final = 100
MAX_UNKNOWN_NAMED: Final = 10

_WORD: Final = re.compile(r"[^\W\d_]+")
# A code, such as the one for the source of the file.
_MAX_CODE_LENGTH: Final = 4

_DESCRIPTIONS: Final[Mapping[FileCategoryKey, str]] = MappingProxyType(
    {
        FileCategoryKey.POSITION: "Gives a position on the map.",
        FileCategoryKey.PLACE: "Names a place, or describes the conditions there.",
        FileCategoryKey.PERSON: "Names or describes a person or an organisation.",
        FileCategoryKey.CONTACT: (
            "Gives a way to reach someone, such as an address, a telephone number or a website."
        ),
        FileCategoryKey.SERIAL_NUMBER: (
            "Gives a serial number, which is the same in every photo from that camera or lens."
        ),
        FileCategoryKey.DEVICE: "Names a device, such as a camera, a lens, a phone or a computer.",
        FileCategoryKey.SOFTWARE: "Names the software that made or changed the file.",
        FileCategoryKey.TIME: "Gives a date, a time or a time zone.",
        FileCategoryKey.LANGUAGE: (
            "Gives the language that text is marked with, which usually follows the keyboard"
            " it was typed on."
        ),
        FileCategoryKey.IDENTIFIER: (
            "Gives an identifier that can link this file to a person, to other copies of it"
            " or to the file it was made from."
        ),
        FileCategoryKey.EDIT_HISTORY: "Records how the file was edited.",
        FileCategoryKey.DELETED_TEXT: (
            "Holds text that was deleted or moved in a tracked change and is still in the file."
        ),
        FileCategoryKey.HIDDEN_TEXT: "Holds text that the page does not show.",
        FileCategoryKey.FILE_NAME: (
            "Gives the name or folder of a file, which can hold a person's or a project's name."
        ),
        FileCategoryKey.FREE_TEXT: "Holds text that a person or a program added.",
        FileCategoryKey.PREVIEW: (
            "Holds another picture, which can show the image or page as it was"
            " before it was cropped, blurred or edited."
        ),
    }
)


@dataclass(frozen=True, slots=True)
class FileCategory:
    """One of our categories, with the description we show for it."""

    key: FileCategoryKey
    description: str


# Built from every member of FileCategoryKey, so a key added without a
# description fails when this module is imported.
FILE_CATEGORIES: Final[Mapping[FileCategoryKey, FileCategory]] = MappingProxyType(
    {key: FileCategory(key=key, description=_DESCRIPTIONS[key]) for key in FileCategoryKey}
)


class UnknownFieldError(LookupError):
    """The table does not have the field. The message is fixed: a file can make up a name."""

    def __init__(self) -> None:
        super().__init__("The field is not in the table.")


@dataclass(frozen=True, slots=True)
class FileFinding:
    """The fields of one category: those that are shown, and how many there are in all."""

    category: FileCategory
    fields: tuple[Observation, ...]
    total_fields: int

    @property
    def fields_left_out(self) -> int:
        return self.total_fields - len(self.fields)


@dataclass(frozen=True, slots=True)
class FieldName:
    kind: MetadataKind
    field: str


@dataclass(frozen=True, slots=True)
class UnknownFields:
    """Fields we cannot judge: the first names, and how many there are in all."""

    names: tuple[FieldName, ...]
    total: int

    @property
    def names_left_out(self) -> int:
        return self.total - len(self.names)


def category_of(kind: MetadataKind, field: str) -> FileCategory | None:
    """What a field gives away, or None when it is known to be harmless.

    Raises `UnknownFieldError` for a field that is not in the table.
    """
    if kind in MADE_UP_NAMES:
        return FILE_CATEGORIES[MADE_UP_NAMES[kind]]
    table = FIELDS[kind]
    if field in table:
        key = table[field]
        return None if key is None else FILE_CATEGORIES[key]
    raise UnknownFieldError


def judge(
    observations: Iterable[Observation],
) -> tuple[tuple[FileFinding, ...], UnknownFields | None]:
    """The findings, by category, and the fields we do not know."""
    found: dict[FileCategoryKey, list[Observation]] = {}
    unknown: list[FieldName] = []
    seen: set[Observation | FieldName] = set()
    for observation in observations:
        name = FieldName(observation.kind, observation.field)
        try:
            category = category_of(observation.kind, observation.field)
        except UnknownFieldError:
            is_known = False
            category = None
        else:
            # Many cameras write a blank owner's name.
            if observation.value.is_empty and observation.kind not in MADE_UP_NAMES:
                continue
            is_known = category is not None or _is_setting(observation)
        if not is_known:
            # Two names that were cut may differ in the part we do not have.
            if name not in seen or len(name.field) >= MAX_TEXT_LENGTH:
                unknown.append(name)
            seen.add(name)
        elif category is not None and not (
            observation in seen and _is_shown_in_full(observation.value)
        ):
            found.setdefault(category.key, []).append(observation)
            seen.add(observation)
    findings = tuple(
        FileFinding(
            category=FILE_CATEGORIES[key],
            fields=_shown(
                found[key],
                MAX_PERSONS_SHOWN if key is FileCategoryKey.PERSON else MAX_FIELDS_SHOWN,
            ),
            total_fields=len(found[key]),
        )
        for key in FileCategoryKey
        if key in found
    )
    names = tuple(unknown[:MAX_UNKNOWN_NAMED])
    return findings, UnknownFields(names, len(unknown)) if unknown else None


def _shown(fields: list[Observation], limit: int) -> tuple[Observation, ...]:
    """As many fields as may be shown, in the order of the file.

    One whose value is new comes before one that repeats a value under another name.
    """
    if len(fields) <= limit:
        return tuple(fields)
    new: list[int] = []
    repeated: list[int] = []
    values: set[tuple[str, Value]] = set()
    for index, each in enumerate(fields):
        # Where a user makes up the names of fields, the name says something too.
        value = (each.field if each.kind in MADE_UP_NAMES else "", each.value)
        (repeated if value in values else new).append(index)
        values.add(value)
    return tuple(fields[index] for index in sorted((new + repeated)[:limit]))


def gives_nothing_away(observation: Observation) -> bool:
    """Whether the report would not mention the field, so that it need not be handed on.

    A workbook with a thousand comments has thousands of harmless fields.
    """
    findings, unknown = judge([observation])
    return not findings and unknown is None


def _is_shown_in_full(value: Value) -> bool:
    """Whether two values that look the same are the same.

    A cut text, a length and the size of a picture leave out where they differ.
    """
    return value.form in {ValueForm.TEXT, ValueForm.NUMBERS} and not value.is_cut


def _is_setting(observation: Observation) -> bool:
    """Whether a harmless field holds a setting: numbers, a code, or words we know."""
    value = observation.value
    shape = SHAPES.get(observation.kind, {}).get(observation.field)
    if shape is not None:
        return (
            value.form is ValueForm.TEXT
            and not value.is_cut
            and shape.fullmatch(value.shown) is not None
        )
    match value.form:
        case ValueForm.TEXT:
            words = _WORD.findall(value.shown.lower())
            return not value.is_cut and SETTING_WORDS.issuperset(words)
        case ValueForm.BYTES:
            return value.length <= _MAX_CODE_LENGTH or observation.field in DATA_FIELDS
        case ValueForm.NUMBERS | ValueForm.PIXELS:
            return True
