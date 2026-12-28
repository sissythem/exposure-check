"""What a worker process returns about one file, as JSON, and the strict parser for it.

A worker reads a hostile file, so its result is outside text too: a parser that
was taken over controls every byte of it. Any shape but the exact one fails
with a fixed message. A result in the right shape that lies cannot be caught
here.
"""

import json
import re
from dataclasses import dataclass
from enum import StrEnum
from typing import Final, cast

from exposure_check.core.file_type import FileType
from exposure_check.core.json_text import JsonTextError, parse_json

# Far more than names, dates and positions need, and a bound on what the main
# process holds for one file.
MAX_RESULT_BYTES: Final = 1024 * 1024

# How much of one text is kept. A field's name is cut there too, as a file can make one up.
MAX_TEXT_LENGTH: Final = 300

# Twenty numbers of up to 24 characters, with the ", " between them.
_MAX_NUMBERS_LENGTH: Final = 520

_NUMBER: Final = r"(?:-?[0-9]+(?:\.[0-9]+)?(?:e[+-]?[0-9]+)?|nan|-?inf)"
_NUMBERS: Final = re.compile(rf"{_NUMBER}(?:, {_NUMBER})*")
# BigTIFF has numbers of up to twenty digits.
_PIXELS: Final = re.compile(r"[1-9][0-9]{0,19}x[1-9][0-9]{0,19}")


class MetadataKind(StrEnum):
    """Where in a file a field was found. Together with its name this says what it means."""

    EXIF = "exif"
    GPS = "gps"
    XMP = "xmp"
    PNG_TEXT = "png_text"
    JPEG = "jpeg"
    PNG = "png"
    WEBP = "webp"
    PREVIEW = "preview"
    OFFICE_PROPERTY = "office_property"
    CUSTOM_PROPERTY = "custom_property"
    COMMENT = "comment"
    DOCUMENT = "document"
    SETTING = "setting"
    WORKBOOK = "workbook"
    SHEET = "sheet"
    PRESENTATION = "presentation"
    LINK = "link"
    PART = "part"
    PACKAGE = "package"
    ZIP = "zip"


class PreviewPlace(StrEnum):
    """The field names of `MetadataKind.PREVIEW`: where another picture was found."""

    EXIF = "Thumbnail in EXIF"
    JFIF = "Thumbnail in JFIF"
    XMP = "Thumbnail in XMP"
    TIFF = "Another picture in TIFF"
    AFTER_THE_FIRST = "Picture after the first"
    DOCUMENT = "Preview of the document"


# The one field of `MetadataKind.GPS`: latitude and longitude in decimal degrees.
GPS_POSITION: Final = "position"


class ValueForm(StrEnum):
    """How a value is to be read. `BYTES` has no value, only a length."""

    TEXT = "text"
    NUMBERS = "numbers"
    PIXELS = "pixels"
    BYTES = "bytes"


@dataclass(frozen=True, slots=True)
class Value:
    """A field's value. `length` is the full length: of a text that was cut, or in bytes."""

    form: ValueForm
    shown: str
    length: int

    @property
    def is_empty(self) -> bool:
        # Data of length 0 is a picture whose length we do not know.
        return self.form is ValueForm.TEXT and self.length == 0

    @property
    def is_cut(self) -> bool:
        return self.form is ValueForm.TEXT and self.length > len(self.shown)


@dataclass(frozen=True, slots=True)
class Observation:
    """One field that an inspector found. It says nothing about what the field gives away."""

    kind: MetadataKind
    field: str
    value: Value


class ReadGap(StrEnum):
    """What an inspector saw in a file and did not read."""

    DAMAGED = "damaged"
    MAKER_NOTES = "maker_notes"
    PHOTOSHOP_DATA = "photoshop_data"
    COLOUR_PROFILE = "colour_profile"
    SPLIT_XMP = "split_xmp"
    REFUSED_XMP = "refused_xmp"
    CONTENT_CREDENTIALS = "content_credentials"
    TOO_LARGE_PART = "too_large_part"
    TOO_MANY_PICTURES = "too_many_pictures"
    TOO_MUCH_METADATA = "too_much_metadata"
    DATA_AFTER_END = "data_after_end"
    UNUSED_DATA = "unused_data"
    # How a ZIP is put together.
    UNLISTED_DATA = "unlisted_data"
    PARTS_DISAGREE = "parts_disagree"
    REPEATED_PART = "repeated_part"
    ENCRYPTED_PART = "encrypted_part"
    UNKNOWN_COMPRESSION = "unknown_compression"
    TOO_MANY_PARTS = "too_many_parts"
    # What an Office file holds.
    REFUSED_XML = "refused_xml"
    MISSING_PART = "missing_part"
    UNREACHED_PART = "unreached_part"
    BINARY_WORKBOOK = "binary_workbook"
    HIDDEN_PAGES = "hidden_pages"
    SPEAKER_NOTES = "speaker_notes"
    MEDIA = "media"
    EMBEDDED_FILES = "embedded_files"
    MACROS = "macros"
    CUSTOM_XML = "custom_xml"
    ADD_IN_DATA = "add_in_data"
    COPIED_DATA = "copied_data"
    DATA_CONNECTIONS = "data_connections"
    SHARED_HISTORY = "shared_history"
    PRINTER_SETTINGS = "printer_settings"
    SIGNATURES = "signatures"
    SENSITIVITY_LABELS = "sensitivity_labels"


@dataclass(frozen=True, slots=True)
class Inspection:
    """What an inspector found, in the order of the file, and what it did not read."""

    observations: tuple[Observation, ...]
    gaps: tuple[ReadGap, ...]


@dataclass(frozen=True, slots=True)
class FileRead:
    """What a worker learned from one file.

    `file_type` is None when it is not known. `inspection` is None when no
    inspector reads files of this type, which is not the same as an inspection
    that found nothing.
    """

    file_type: FileType | None
    inspection: Inspection | None = None


class ResultFormatError(ValueError):
    """The result does not have the exact shape. The message is fixed and quotes nothing."""

    def __init__(self) -> None:
        super().__init__("The worker's result does not have the expected shape.")


def text_value(text: str) -> Value:
    """A text, cut to what is kept, without the blanks and NULs that pad it."""
    stripped = text.strip("\0 \t\r\n")
    return Value(ValueForm.TEXT, stripped[:MAX_TEXT_LENGTH], len(stripped))


def bytes_value(length: int) -> Value:
    return Value(ValueForm.BYTES, "", length)


def encode_result(read: FileRead) -> bytes:
    inspection = read.inspection
    fields = {
        "type": read.file_type,
        "inspection": None
        if inspection is None
        else {
            "observations": [_observation_fields(item) for item in inspection.observations],
            "gaps": inspection.gaps,
        },
    }
    return json.dumps(fields).encode()


def encoded_length(observation: Observation) -> int:
    """How many bytes the observation takes in the result, with the comma after it."""
    return len(json.dumps(_observation_fields(observation))) + 2


def _observation_fields(observation: Observation) -> dict[str, object]:
    return {
        "kind": observation.kind,
        "field": observation.field,
        "form": observation.value.form,
        "value": observation.value.shown,
        "length": observation.value.length,
    }


def parse_result(raw: bytes) -> FileRead:
    """Parse one result. Raises `ResultFormatError` on any other shape."""
    try:
        data = parse_json(raw.decode("utf-8"))
    except UnicodeDecodeError, JsonTextError:
        raise ResultFormatError from None
    file_type, inspection = _fields(data, "type", "inspection")
    read = FileRead(
        file_type=None if file_type is None else _member(FileType, file_type),
        inspection=None if inspection is None else _inspection(inspection),
    )
    if read.file_type is None and read.inspection is not None:
        raise ResultFormatError
    return read


def _inspection(data: object) -> Inspection:
    observations, gaps = _fields(data, "observations", "gaps")
    parsed_gaps = tuple(_member(ReadGap, gap) for gap in _list(gaps))
    if len(set(parsed_gaps)) != len(parsed_gaps):
        raise ResultFormatError
    return Inspection(
        observations=tuple(_observation(item) for item in _list(observations)), gaps=parsed_gaps
    )


def _observation(data: object) -> Observation:
    kind, field, form, shown, length = _fields(data, "kind", "field", "form", "value", "length")
    if not isinstance(field, str) or not 0 < len(field) <= MAX_TEXT_LENGTH:
        raise ResultFormatError
    # A bool is an int in Python.
    if not isinstance(shown, str) or not isinstance(length, int) or isinstance(length, bool):
        raise ResultFormatError
    value = Value(_member(ValueForm, form), shown, length)
    if not _is_consistent(value):
        raise ResultFormatError
    return Observation(_member(MetadataKind, kind), field, value)


def _is_consistent(value: Value) -> bool:
    match value.form:
        case ValueForm.TEXT:
            return len(value.shown) == min(value.length, MAX_TEXT_LENGTH)
        case ValueForm.BYTES:
            return value.shown == "" and value.length >= 0
        # These two are printed without quotes, so nothing else may pass for them.
        case ValueForm.NUMBERS:
            is_well_formed = _NUMBERS.fullmatch(value.shown) is not None
            return is_well_formed and value.length == len(value.shown) <= _MAX_NUMBERS_LENGTH
        case ValueForm.PIXELS:
            return _PIXELS.fullmatch(value.shown) is not None and value.length == len(value.shown)


def _fields(data: object, *names: str) -> tuple[object, ...]:
    """The values of an object that has exactly these keys."""
    if not isinstance(data, dict):
        raise ResultFormatError
    # A JSON object's keys are always strings.
    fields = cast(dict[str, object], data)
    if fields.keys() != set(names):
        raise ResultFormatError
    return tuple(fields[name] for name in names)


def _list(data: object) -> list[object]:
    if not isinstance(data, list):
        raise ResultFormatError
    return cast(list[object], data)


def _member[Member: StrEnum](kind: type[Member], value: object) -> Member:
    if isinstance(value, str) and value in kind:
        return kind(value)
    raise ResultFormatError
