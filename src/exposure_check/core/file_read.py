"""What a worker process returns about one file, as JSON, and the strict parser for it.

A worker reads a hostile file, so its result is outside text too: a parser that
was taken over controls every byte of it. Any shape but the exact one fails
with a fixed message. A result in the right shape that lies cannot be caught
here.
"""

import json
from dataclasses import dataclass
from typing import Final, cast

from exposure_check.core.file_type import FileType
from exposure_check.core.json_text import JsonTextError, parse_json

# Far more than names, dates and positions need, and a bound on what the main
# process holds for one file.
MAX_RESULT_BYTES: Final = 1024 * 1024

_TYPE: Final = "type"


@dataclass(frozen=True, slots=True)
class FileRead:
    """What an inspector learned from one file. `file_type` is None when it is not known."""

    file_type: FileType | None


class ResultFormatError(ValueError):
    """The result does not have the exact shape. The message is fixed and quotes nothing."""

    def __init__(self) -> None:
        super().__init__("The worker's result does not have the expected shape.")


def encode_result(read: FileRead) -> bytes:
    return json.dumps({_TYPE: read.file_type}).encode()


def parse_result(raw: bytes) -> FileRead:
    """Parse one result. Raises `ResultFormatError` on any other shape."""
    try:
        data = parse_json(raw.decode("utf-8"))
    except UnicodeDecodeError, JsonTextError:
        raise ResultFormatError from None
    if not isinstance(data, dict):
        raise ResultFormatError
    # A JSON object's keys are always strings.
    fields = cast(dict[str, object], data)
    if fields.keys() != {_TYPE}:
        raise ResultFormatError
    return FileRead(file_type=_file_type(fields[_TYPE]))


def _file_type(value: object) -> FileType | None:
    if value is None:
        return None
    if isinstance(value, str) and value in FileType:
        return FileType(value)
    raise ResultFormatError
