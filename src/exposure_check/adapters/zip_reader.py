"""Read a hostile ZIP, account for every byte of it, and unpack its parts within limits.

The entries must follow each other from the first byte of the file to the
directory. Bytes between them are not an error for any program that opens the
file, so no program mentions them. This one does.
"""

import re
import zlib
from collections.abc import Iterator
from dataclasses import dataclass
from typing import Final
from urllib.parse import unquote

from exposure_check.adapters.byte_reader import ByteReader, DamagedError
from exposure_check.adapters.zip_records import (
    ENCRYPTED_FLAGS,
    HAS_DESCRIPTOR,
    ListedEntry,
    ZipNotes,
    read_directory,
    read_local_header,
    skip_descriptor,
)
from exposure_check.core.file_read import ReadGap

MAX_PART_BYTES: Final = 16 * 1024 * 1024
MAX_BYTES_IN_ALL: Final = 64 * 1024 * 1024
_STEP: Final = 64 * 1024

_STORED: Final = 0
_DEFLATED: Final = 8


class TooLargeError(Exception):
    """Unpacking stopped at a limit."""


@dataclass(frozen=True, slots=True)
class Part:
    """One entry of a ZIP. `key` is the same for every way to write its name."""

    name: str
    key: str
    method: int
    crc: int
    compressed_size: int
    size: int
    data_start: int
    # False for one that is damaged, encrypted or compressed in another way.
    can_be_read: bool

    @property
    def is_folder(self) -> bool:
        # An entry that is named like a folder and holds data is a part like any other.
        return self.name.endswith("/") and not self.size


class ZipArchive:
    """The parts of a ZIP, and in `notes` what was found and not read on the way.

    Raises `DamagedError` when the ZIP has no list of its parts.
    """

    def __init__(self, reader: ByteReader) -> None:
        self.notes = ZipNotes()
        self.parts: dict[str, list[Part]] = {}
        self._reader = reader
        self._bytes_left = MAX_BYTES_IN_ALL
        directory = read_directory(reader, self.notes)
        # In the order of the file, so that each must start where the last one ended.
        position = 0
        for listed in sorted(directory.entries, key=lambda entry: entry.offset):
            if listed.offset < position:
                self.notes.gaps.add(ReadGap.PARTS_DISAGREE)
            elif listed.offset > position and directory.is_whole:
                self.notes.gaps.add(ReadGap.UNLISTED_DATA)
            part, end = self._read_entry(listed)
            position = max(position, end)
            self._add(part)
        if directory.is_whole and position != directory.start:
            is_overlap = position > directory.start
            self.notes.gaps.add(ReadGap.PARTS_DISAGREE if is_overlap else ReadGap.UNLISTED_DATA)

    def _add(self, part: Part) -> None:
        same = self.parts.setdefault(part.key, [])
        if same:
            self.notes.gaps.add(ReadGap.REPEATED_PART)
        same.append(part)

    def _read_entry(self, listed: ListedEntry) -> tuple[Part, int]:
        """One entry, and where it ends in the file."""
        reader, gaps = self._reader, self.notes.gaps
        start = end = listed.offset
        is_whole = True
        try:
            start = end = read_local_header(reader, listed, self.notes)
            reader.skip(listed.compressed_size)
            if listed.flags & HAS_DESCRIPTOR:
                skip_descriptor(reader, listed, self.notes)
            end = reader.position
        except DamagedError:
            gaps.add(ReadGap.DAMAGED)
            is_whole = False
        is_encrypted = bool(listed.flags & ENCRYPTED_FLAGS)
        is_usual = listed.method in {_STORED, _DEFLATED}
        if is_encrypted:
            gaps.add(ReadGap.ENCRYPTED_PART)
        elif not is_usual:
            gaps.add(ReadGap.UNKNOWN_COMPRESSION)
        elif listed.method == _STORED and listed.compressed_size != listed.size:
            gaps.add(ReadGap.PARTS_DISAGREE)
        part = Part(
            name=listed.name,
            key=part_key(listed.name),
            method=listed.method,
            crc=listed.crc,
            compressed_size=listed.compressed_size,
            size=listed.size,
            data_start=start,
            can_be_read=is_whole and is_usual and not is_encrypted,
        )
        return part, end

    def unpack(self, part: Part) -> Iterator[bytes]:
        """The bytes of a part, in pieces. What is wrong with them is in the notes at the end.

        Raises `TooLargeError` at a limit, and `DamagedError` where the data
        cannot be unpacked. The size in the file plays no role in either.
        """
        if not part.can_be_read:
            return
        room, crc, size = MAX_PART_BYTES, 0, 0
        for piece in self._pieces(part):
            room -= len(piece)
            self._bytes_left -= len(piece)
            if room < 0 or self._bytes_left < 0:
                raise TooLargeError
            crc = zlib.crc32(piece, crc)
            size += len(piece)
            yield piece
        if size != part.size:
            self.notes.gaps.add(ReadGap.PARTS_DISAGREE)
        if crc != part.crc:
            self.notes.gaps.add(ReadGap.DAMAGED)

    def _pieces(self, part: Part) -> Iterator[bytes]:
        packed = self._packed(part)
        if part.method == _STORED:
            yield from packed
            return
        unpacker = zlib.decompressobj(-zlib.MAX_WBITS)
        waiting = b""
        while not unpacker.eof:
            if not waiting:
                waiting = next(packed, b"")
            is_last = not waiting
            try:
                piece = unpacker.decompress(waiting, _STEP)
            except zlib.error:
                raise DamagedError from None
            waiting = unpacker.unconsumed_tail
            if piece:
                yield piece
            elif is_last and not unpacker.eof:
                raise DamagedError
        if unpacker.unused_data or next(packed, b""):
            self.notes.gaps.add(ReadGap.UNLISTED_DATA)

    def _packed(self, part: Part) -> Iterator[bytes]:
        position, left = part.data_start, part.compressed_size
        while left:
            # Another part may have been read since the last piece.
            self._reader.seek(position)
            piece = self._reader.read(min(left, _STEP))
            position += len(piece)
            left -= len(piece)
            yield piece


_ESCAPE: Final = re.compile(r"%[0-9A-Fa-f]{2}")


def part_key(name: str) -> str:
    """One key for all the names that a program could take for one part.

    ISO/IEC 29500-2 compares names without regard to the case of ASCII letters,
    and lets them hold percent-encoding. Some programs write "\\" for "/".
    """
    if _ESCAPE.search(name):
        name = unquote(name)
    segments: list[str] = []
    for segment in name.replace("\\", "/").split("/"):
        if segment == "..":
            del segments[-1:]
        elif segment not in {"", "."}:
            segments.append(segment)
    key = "/".join(segments)
    # Only ASCII: "K" can also be written as the sign for kelvin.
    return "".join(c.lower() if c.isascii() else c for c in key) + "/" * name.endswith("/")


def is_plain_name(part: Part) -> bool:
    """Whether a part's name is written in the one usual way."""
    return part.name.lower() == part.key and part.name.isprintable()
