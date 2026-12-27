"""Read the records that say what a ZIP holds: its end, its directory and each entry's header.

The format is APPNOTE.TXT 6.3 from PKWARE. Every length and offset is a claim
of the file. Where two records say different things, that is a gap, because
programs differ in which one they believe.
"""

import struct
from collections.abc import Iterator
from dataclasses import dataclass, field
from typing import Final

from exposure_check.adapters.byte_reader import ByteReader, DamagedError
from exposure_check.adapters.text import decode_text
from exposure_check.core.file_read import (
    MetadataKind,
    Observation,
    ReadGap,
    bytes_value,
    text_value,
)

MAX_ENTRIES: Final = 10_000
# Names, comments and extra fields can take 192 KiB for each entry.
MAX_DIRECTORY_BYTES: Final = 16 * 1024 * 1024

_LOCATOR: Final = struct.Struct("<4sLQL")
_END_64: Final = struct.Struct("<4sQ2H2L4Q")
_END: Final = struct.Struct("<4s4H2LH")
_LISTED: Final = struct.Struct("<4s6H3L5H2L")
_LOCAL: Final = struct.Struct("<4s5H3L2H")
_LONGEST_COMMENT: Final = 0xFFFF

# A 16-bit or 32-bit number with every bit set means "see the ZIP64 record".
_MAX_16: Final = 0xFFFF
_MAX_32: Final = 0xFFFFFFFF

ENCRYPTED_FLAGS: Final = 0x1 | 0x40 | 0x2000
HAS_DESCRIPTOR: Final = 0x8
_UTF8: Final = 0x800
# The other flags only say how hard a program tried to compress.
_FLAGS_THAT_MATTER: Final = ENCRYPTED_FLAGS | HAS_DESCRIPTOR | _UTF8

# An extra field starts with its number and its length.
_EXTRA_HEAD: Final = 4
_ZIP64_FIELD: Final = 0x0001
# Office leaves room for a part to grow: a mark, a length, and zeros.
_GROWTH_FIELD: Final = 0xA220
_GROWTH_MARK: Final = b"\x28\xa0"

_NO_DATE: Final = frozenset(
    {
        # 1 January 1980 at midnight, which Office writes, and no date at all.
        (0x0021, 0),
        (0, 0),
    }
)


@dataclass(slots=True)
class ZipNotes:
    """What the records of a ZIP give away, and what is wrong with them."""

    gaps: set[ReadGap] = field(default_factory=set[ReadGap])
    # A dictionary, as entries repeat their dates and it keeps the order.
    observations: dict[Observation, None] = field(default_factory=dict[Observation, None])

    def observe(self, name: str, text: str) -> None:
        if text:
            self.observations[Observation(MetadataKind.ZIP, name, text_value(text))] = None

    def unknown_extra(self, name: str) -> None:
        self.observations[Observation(MetadataKind.ZIP, name, bytes_value(0))] = None


@dataclass(frozen=True, slots=True)
class ListedEntry:
    """One entry as the directory lists it."""

    raw_name: bytes
    flags: int
    method: int
    crc: int
    compressed_size: int
    size: int
    offset: int

    @property
    def name(self) -> str:
        if self.flags & _UTF8:
            return self.raw_name.decode("utf-8", "backslashreplace")
        return self.raw_name.decode("cp437")


@dataclass(frozen=True, slots=True)
class Directory:
    entries: tuple[ListedEntry, ...]
    # Where the entries must end.
    start: int
    is_whole: bool


@dataclass(frozen=True, slots=True)
class _End:
    """What the end record says, and where the records that end the file begin."""

    position: int
    count: int
    size: int
    offset: int


def read_directory(reader: ByteReader, notes: ZipNotes) -> Directory:
    """Every entry the ZIP lists, up to a limit. Raises `DamagedError` when there is no list."""
    end = _read_end(reader, notes)
    start = end.offset
    if not _is_directory(reader, start) and end.position - end.size != start:
        # Data in front of the ZIP moves every offset by its length. It is noticed
        # later, because no part accounts for the first bytes of the file.
        start = end.position - end.size
        if start < end.offset:
            raise DamagedError
    entries: list[ListedEntry] = []
    is_whole = True
    try:
        for entry in _listed_entries(reader, start, start + end.size, notes):
            entries.append(entry)
    except DamagedError:
        notes.gaps.add(ReadGap.DAMAGED)
        is_whole = False
    if ReadGap.TOO_MANY_PARTS in notes.gaps:
        is_whole = False
    if is_whole:
        if len(entries) != end.count or reader.position != start + end.size:
            notes.gaps.add(ReadGap.PARTS_DISAGREE)
        if reader.position < end.position:
            notes.gaps.add(ReadGap.UNLISTED_DATA)
    moved = start - end.offset
    return Directory(tuple(_moved(entry, moved) for entry in entries), start, is_whole)


def _moved(entry: ListedEntry, distance: int) -> ListedEntry:
    if not distance:
        return entry
    return ListedEntry(
        entry.raw_name,
        entry.flags,
        entry.method,
        entry.crc,
        entry.compressed_size,
        entry.size,
        entry.offset + distance,
    )


def _is_directory(reader: ByteReader, position: int) -> bool:
    if position + 4 > reader.size:
        return False
    reader.seek(position)
    return reader.read(4) == b"PK\1\2"


# --- The end of the file ---


def _read_end(reader: ByteReader, notes: ZipNotes) -> _End:
    position = _find_end(reader)
    reader.seek(position)
    _, disk, first_disk, on_disk, count, size, offset, comment_length = _END.unpack(
        reader.read(_END.size)
    )
    notes.observe("comment", decode_text(reader.read_up_to(comment_length)))
    if reader.left:
        notes.gaps.add(ReadGap.UNLISTED_DATA)
    elif reader.position - position < _END.size + comment_length:
        notes.gaps.add(ReadGap.DAMAGED)
    end = _End(position, count, size, offset)
    if position >= _LOCATOR.size:
        reader.seek(position - _LOCATOR.size)
        raw = reader.read(_LOCATOR.size)
        if raw.startswith(b"PK\6\7"):
            return _read_end_64(reader, raw, end, notes)
    if disk or first_disk or on_disk != count:
        notes.gaps.add(ReadGap.PARTS_DISAGREE)
    return end


def _find_end(reader: ByteReader) -> int:
    """Where the last end record starts whose comment runs to the end of the file.

    Without one, the last that is there at all. Whatever is then not accounted
    for, such as another ZIP in front of a false record, is a gap.
    """
    length = min(reader.size, _END.size + _LONGEST_COMMENT)
    start = reader.size - length
    reader.seek(start)
    tail = reader.read(length)
    last = None
    found = tail.rfind(b"PK\5\6")
    while found >= 0:
        rest = len(tail) - found - _END.size
        if rest >= 0:
            if int.from_bytes(tail[found + 20 : found + 22], "little") == rest:
                return start + found
            last = start + found if last is None else last
        found = tail.rfind(b"PK\5\6", 0, found)
    if last is None:
        raise DamagedError
    return last


def _read_end_64(reader: ByteReader, raw_locator: bytes, end: _End, notes: ZipNotes) -> _End:
    """The end record with 64-bit numbers, which must be right in front of its locator."""
    _, _, stated_position, disks = _LOCATOR.unpack(raw_locator)
    position = end.position - _LOCATOR.size - _END_64.size
    reader.seek(position)
    signature, length, _, _, disk, first_disk, on_disk, count, size, offset = _END_64.unpack(
        reader.read(_END_64.size)
    )
    if signature != b"PK\6\6":
        raise DamagedError
    agrees = (
        length == _END_64.size - 12
        and stated_position == position
        and disks <= 1
        and (disk, first_disk, on_disk) == (0, 0, count)
        and end.count in {count, _MAX_16}
        and end.size in {size, _MAX_32}
        and end.offset in {offset, _MAX_32}
    )
    if not agrees:
        notes.gaps.add(ReadGap.PARTS_DISAGREE)
    return _End(position, count, size, offset)


# --- The directory ---


def _listed_entries(
    reader: ByteReader, start: int, end: int, notes: ZipNotes
) -> Iterator[ListedEntry]:
    reader.seek(start)
    count = 0
    while reader.position < end:
        if count == MAX_ENTRIES or reader.position - start > MAX_DIRECTORY_BYTES:
            notes.gaps.add(ReadGap.TOO_MANY_PARTS)
            return
        yield _listed_entry(reader, notes)
        count += 1


def _listed_entry(reader: ByteReader, notes: ZipNotes) -> ListedEntry:
    # The versions and attributes are numbers for the system that unpacks the file.
    numbers = _LISTED.unpack(reader.read(_LISTED.size))
    signature, _, _, flags, method, time, date, crc, compressed_size, size = numbers[:10]
    name_length, extra_length, comment_length, disk, _, _, offset = numbers[10:]
    if signature != b"PK\1\2":
        raise DamagedError
    raw_name = reader.read(name_length)
    values = _wide_values(
        reader.read(extra_length),
        [(size, _MAX_32), (compressed_size, _MAX_32), (offset, _MAX_32), (disk, _MAX_16)],
        notes,
    )
    size, compressed_size, offset, disk = values
    notes.observe("entry/comment", decode_text(reader.read(comment_length)))
    _note_date(date, time, notes)
    if disk:
        notes.gaps.add(ReadGap.PARTS_DISAGREE)
    return ListedEntry(raw_name, flags, method, crc, compressed_size, size, offset)


def _note_date(date: int, time: int, notes: ZipNotes) -> None:
    if (date, time) not in _NO_DATE:
        day = f"{1980 + (date >> 9)}-{date >> 5 & 15:02}-{date & 31:02}"
        notes.observe("date", f"{day} {time >> 11:02}:{time >> 5 & 63:02}:{(time & 31) * 2:02}")


def _wide_values(raw: bytes, stated: list[tuple[int, int]], notes: ZipNotes) -> list[int]:
    """The numbers of a header, each taken from its ZIP64 field when it did not fit.

    Every other extra field is named as unknown, and so is a ZIP64 field with
    more in it than the header asks for.
    """
    wide = b""
    for kind, data in _extra_fields(raw, notes):
        if kind == _ZIP64_FIELD and not wide:
            wide = data
        elif not (kind == _GROWTH_FIELD and _is_growth(data)):
            notes.unknown_extra(f"extra 0x{kind:04x}")
    values: list[int] = []
    for value, highest in stated:
        length = 4 if highest == _MAX_16 else 8
        is_wide = value == highest and len(wide) >= length
        values.append(int.from_bytes(wide[:length], "little") if is_wide else value)
        wide = wide[length:] if is_wide else wide
    if wide:
        notes.unknown_extra(f"extra 0x{_ZIP64_FIELD:04x}")
    return values


def _extra_fields(raw: bytes, notes: ZipNotes) -> Iterator[tuple[int, bytes]]:
    position = 0
    while position < len(raw):
        head = raw[position : position + _EXTRA_HEAD]
        start = position + _EXTRA_HEAD
        position = start + int.from_bytes(head[2:], "little")
        if len(head) < _EXTRA_HEAD or position > len(raw):
            notes.unknown_extra("extra")
            return
        yield int.from_bytes(head[:2], "little"), raw[start:position]


def _is_growth(data: bytes) -> bool:
    padding = data[4:]
    room = int.from_bytes(data[2:4], "little")
    return data.startswith(_GROWTH_MARK) and len(padding) <= room and not padding.strip(b"\0")


# --- An entry's own header ---


def read_local_header(reader: ByteReader, listed: ListedEntry, notes: ZipNotes) -> int:
    """Compare the header in front of an entry with the directory, and return where its data is."""
    reader.seek(listed.offset)
    numbers = _LOCAL.unpack(reader.read(_LOCAL.size))
    signature, _, flags, method, time, date, crc, compressed_size, size = numbers[:9]
    name_length, extra_length = numbers[9:]
    if signature != b"PK\3\4":
        raise DamagedError
    raw_name = reader.read(name_length)
    size, compressed_size = _wide_values(
        reader.read(extra_length), [(size, _MAX_32), (compressed_size, _MAX_32)], notes
    )
    _note_date(date, time, notes)
    found = (crc, compressed_size, size)
    expected = (listed.crc, listed.compressed_size, listed.size)
    # With a descriptor, the numbers follow the data, and these may be zero.
    may_be_zero = bool(flags & HAS_DESCRIPTOR)
    agrees = (
        raw_name == listed.raw_name
        and method == listed.method
        and not (flags ^ listed.flags) & _FLAGS_THAT_MATTER
        and all(
            one == other or (may_be_zero and not one)
            for one, other in zip(found, expected, strict=True)
        )
    )
    if not agrees:
        notes.gaps.add(ReadGap.PARTS_DISAGREE)
    return reader.position


def skip_descriptor(reader: ByteReader, listed: ListedEntry, notes: ZipNotes) -> None:
    """Move past the numbers after an entry's data. They have four forms, and no mark of which."""
    start = reader.position
    raw = reader.read_up_to(24)
    for signature in (b"PK\7\x08", b""):
        for number in ("<LQQ", "<LLL"):
            try:
                numbers = struct.pack(number, listed.crc, listed.compressed_size, listed.size)
            except struct.error:
                # The numbers are too large for the short form.
                continue
            if raw.startswith(signature + numbers):
                reader.seek(start + len(signature + numbers))
                return
    reader.seek(start)
    notes.gaps.add(ReadGap.PARTS_DISAGREE)
