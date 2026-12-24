"""Decide what each field an inspector found gives away.

The inspector gives plain facts. Here each field is looked up in a strict table
that gives one of our categories, or says that the field is known to be
harmless. A field that is not in the table is neither: it is counted and named,
and the file is not fully checked.
"""

from collections.abc import Iterable, Mapping
from dataclasses import dataclass
from types import MappingProxyType
from typing import Final

from exposure_check.core.field_tables import FIELDS, SETTINGS_PREFIXES, FileCategoryKey
from exposure_check.core.file_read import MetadataKind, Observation

# What is shown for each category, and how many unknown fields are named. The
# report gives the total too.
MAX_FIELDS_SHOWN: Final = 20
MAX_UNKNOWN_NAMED: Final = 10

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
        FileCategoryKey.IDENTIFIER: (
            "Gives an identifier that can link this file to other copies of it"
            " or to the file it was made from."
        ),
        FileCategoryKey.EDIT_HISTORY: "Records how the file was edited.",
        FileCategoryKey.FILE_NAME: (
            "Gives the name or folder of a file, which can hold a person's or a project's name."
        ),
        FileCategoryKey.FREE_TEXT: "Holds text that a person or a program added.",
        FileCategoryKey.PREVIEW: (
            "Holds another picture, which can show the image as it was"
            " before it was cropped or blurred."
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
    """The fields of one category: the first ones, and how many there are in all."""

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
    """Fields that are not in the table: the first names, and how many there are in all."""

    names: tuple[FieldName, ...]
    total: int

    @property
    def names_left_out(self) -> int:
        return self.total - len(self.names)


def category_of(kind: MetadataKind, field: str) -> FileCategory | None:
    """What a field gives away, or None when it is known to be harmless.

    Raises `UnknownFieldError` for a field that is not in the table.
    """
    table = FIELDS[kind]
    if field in table:
        key = table[field]
        return None if key is None else FILE_CATEGORIES[key]
    if kind is MetadataKind.XMP and field.startswith(SETTINGS_PREFIXES):
        return None
    raise UnknownFieldError


def judge(
    observations: Iterable[Observation],
) -> tuple[tuple[FileFinding, ...], UnknownFields | None]:
    """The findings, by category, and the fields we do not know."""
    # Dictionaries, to keep the order of the file and drop what comes again.
    found: dict[FileCategoryKey, dict[Observation, None]] = {}
    unknown: dict[FieldName, None] = {}
    for observation in observations:
        # Many cameras write a blank owner's name.
        if observation.value.is_empty:
            continue
        try:
            category = category_of(observation.kind, observation.field)
        except UnknownFieldError:
            unknown[FieldName(observation.kind, observation.field)] = None
            continue
        if category is not None:
            found.setdefault(category.key, {})[observation] = None
    findings = tuple(
        FileFinding(
            category=FILE_CATEGORIES[key],
            fields=tuple(found[key])[:MAX_FIELDS_SHOWN],
            total_fields=len(found[key]),
        )
        for key in FileCategoryKey
        if key in found
    )
    names = tuple(unknown)
    return findings, UnknownFields(names[:MAX_UNKNOWN_NAMED], len(names)) if names else None
