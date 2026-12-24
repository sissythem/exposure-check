"""Read the directories of a TIFF file, or of EXIF, which has the same structure.

This lists the tags a directory claims to have. Pillow decodes their values,
but drops a tag it cannot read without a word, so its answer is compared with
this list.
"""

import struct
from collections.abc import Iterable
from dataclasses import dataclass
from typing import Final, Literal

from exposure_check.adapters.byte_reader import MAX_BLOCK_BYTES, ByteReader, DamagedError

_TIFF: Final = 42
_BIG_TIFF: Final = 43
_STRAY_BYTES: Final = 4

# Bytes for one value of each type. 17 and 18 are BigTIFF's, 129 is EXIF 3.0's UTF-8 text.
_SIZES: Final = {
    **{1: 1, 2: 1, 3: 2, 4: 4, 5: 8, 6: 1, 7: 1, 8: 2, 9: 4, 10: 8, 11: 4, 12: 8, 13: 4},
    **{16: 8, 17: 8, 18: 8, 129: 1},
}
_OFFSET_FORMATS: Final = {3: "H", 4: "I", 13: "I", 16: "Q", 18: "Q"}


@dataclass(frozen=True, slots=True)
class Entry:
    """One tag as the directory lists it. `inline` holds the value, or where the value is."""

    tag: int
    type: int
    count: int
    inline: bytes

    @property
    def size(self) -> int | None:
        """The length of the value in bytes, or None for a type that does not exist."""
        unit = _SIZES.get(self.type)
        return None if unit is None else unit * self.count


@dataclass(frozen=True, slots=True)
class Directory:
    entries: tuple[Entry, ...]
    # 0 when there is no next directory, or when the file ends before it could say.
    next_offset: int
    has_all_entries: bool
    has_next_offset: bool
    # Where the directory itself starts and ends.
    place: tuple[int, int]

    @property
    def is_whole(self) -> bool:
        return self.has_all_entries and self.has_next_offset


class TiffReader:
    """The directories of one TIFF structure, which starts where the reader's file starts."""

    def __init__(self, reader: ByteReader) -> None:
        self.reader = reader
        head = reader.read(8)
        if head[:2] not in {b"II", b"MM"}:
            raise DamagedError
        self.endian: Literal["<", ">"] = "<" if head[:2] == b"II" else ">"
        version = self._number("H", head[2:4])
        self.is_big = version == _BIG_TIFF
        if version not in {_TIFF, _BIG_TIFF}:
            raise DamagedError
        # The offset of the next directory, at the end of each.
        self.next_length = 8 if self.is_big else 4
        self.head = (0, 16 if self.is_big else 8)
        # BigTIFF gives the size of an offset, always 8, and two zeros first.
        self.first_offset = (
            self._number("Q", reader.read(8)) if self.is_big else self._number("I", head[4:])
        )

    def directory_at(self, offset: int, *, most_entries: int = 0xFFFF) -> Directory | None:
        """The directory at `offset`, as far as it goes before the file ends.

        None when it holds more than `most_entries` tags.
        """
        self.reader.seek(offset)
        count_length, entry_format, offset_format = (
            (8, "HHQ8s", "Q") if self.is_big else (2, "HHI4s", "I")
        )
        count = self._number("Q" if self.is_big else "H", self.reader.read(count_length))
        layout = struct.Struct(self.endian + entry_format)
        present = min(count, self.reader.left // layout.size)
        if present > most_entries:
            return None
        raw = self.reader.read(present * layout.size)
        has_next_offset = present == count and self.reader.left >= self.next_length
        next_offset = (
            self._number(offset_format, self.reader.read(self.next_length))
            if has_next_offset
            else 0
        )
        return Directory(
            entries=tuple(Entry(*fields) for fields in layout.iter_unpack(raw)),
            next_offset=next_offset,
            has_all_entries=present == count,
            has_next_offset=has_next_offset,
            place=(offset, self.reader.position),
        )

    def place_of(self, entry: Entry) -> tuple[int, int]:
        """Where the value of a tag starts and ends, or nowhere when the directory holds it."""
        if entry.size is None or entry.size <= len(entry.inline):
            return 0, 0
        start = self._number("Q" if self.is_big else "I", entry.inline)
        return start, start + entry.size

    def bytes_of(self, entry: Entry) -> bytes | None:
        """The value of a tag as it is in the file. None when it is larger than any we read."""
        size = entry.size
        if size is None:
            raise DamagedError
        if size <= len(entry.inline):
            return entry.inline[:size]
        if size > MAX_BLOCK_BYTES:
            return None
        self.reader.seek(self._number("Q" if self.is_big else "I", entry.inline))
        return self.reader.read(size)

    def offsets_of(self, entry: Entry) -> tuple[int, ...]:
        """The value of a tag that points into the file."""
        letter = _OFFSET_FORMATS.get(entry.type)
        raw = self.bytes_of(entry)
        if letter is None or raw is None:
            raise DamagedError
        return struct.unpack(f"{self.endian}{entry.count}{letter}", raw)

    def _number(self, letter: str, raw: bytes) -> int:
        (number,) = struct.unpack(self.endian + letter, raw)
        return number


def has_data_outside(data: bytes, places: Iterable[tuple[int, int]]) -> bool:
    """Whether `data` has anything outside these places, each a start and an end.

    Zeros are padding. So are up to four other bytes: Paint.NET, for one, leaves
    that many after its EXIF.
    """
    position = 0
    for start, end in sorted([*places, (len(data), len(data))]):
        if start > position and len(data[position:start].strip(b"\0")) > _STRAY_BYTES:
            return True
        position = max(position, end)
    return False
