"""Read EXIF, and the directories of a TIFF file, with Pillow.

Pillow's `Exif` skips a tag it cannot read with a warning at most, so every
directory's own list of tags is read first and compared with what Pillow
returns. A tag that is missing makes the file damaged. `Image.open` is never
used, so no pixel is decoded.
"""

import warnings
from collections import deque
from collections.abc import Iterator, Mapping
from enum import Enum, auto
from typing import Final

from PIL import ExifTags, Image

from exposure_check.adapters.byte_reader import MAX_BLOCK_BYTES, ByteReader, DamagedError
from exposure_check.adapters.exif_values import (
    coded_text,
    numbers_in,
    numbers_value,
    pillow_value,
    position_of,
    readable_text,
)
from exposure_check.adapters.image_blocks import (
    MAX_PICTURES,
    Block,
    JpegBlock,
    XmpBlock,
    preview,
    reader_of,
)
from exposure_check.adapters.jpeg_blocks import jpeg_size, walk_jpeg
from exposure_check.adapters.text import decode_text
from exposure_check.adapters.tiff_directories import (
    Directory,
    Entry,
    TiffReader,
    has_data_outside,
)
from exposure_check.core.file_read import (
    GPS_POSITION,
    MetadataKind,
    Observation,
    PreviewPlace,
    ReadGap,
    Value,
    bytes_value,
    text_value,
)

# In all directories together. A photo has a few hundred.
MAX_TAGS: Final = 0x10000
# A longer list is only ever a table for the pixels, and is given by its length.
MAX_NUMBERS: Final = 20
SHARED_BYTES: Final = 1024 * 1024

# Tags of EXIF 3.0 that Pillow 13 has no name for.
NEWER_NAMES: Final[Mapping[int, str]] = {
    0xA436: "ImageTitle",
    0xA437: "Photographer",
    0xA438: "ImageEditor",
    0xA439: "CameraFirmware",
    0xA43A: "RAWDevelopingSoftware",
    0xA43B: "ImageEditingSoftware",
    0xA43C: "MetadataEditingSoftware",
}


class _Role(Enum):
    """What a directory describes. GPS and Interop number their tags in their own way."""

    PICTURE = auto()
    THUMBNAIL = auto()
    SUB_PICTURE = auto()
    EXIF = auto()
    GPS = auto()
    INTEROP = auto()


_NAMES: Final[Mapping[_Role, type[ExifTags.GPS | ExifTags.Interop]]] = {
    _Role.GPS: ExifTags.GPS,
    _Role.INTEROP: ExifTags.Interop,
}
_PICTURES: Final = frozenset({_Role.PICTURE, _Role.THUMBNAIL, _Role.SUB_PICTURE})
_POINTERS: Final[Mapping[int, _Role]] = {
    ExifTags.IFD.Exif: _Role.EXIF,
    ExifTags.IFD.GPSInfo: _Role.GPS,
    ExifTags.IFD.Interop: _Role.INTEROP,
    ExifTags.Base.SubIFDs: _Role.SUB_PICTURE,
}
_XMP: Final = 700
_GAPS: Final[Mapping[int, ReadGap]] = {
    ExifTags.Base.MakerNote: ReadGap.MAKER_NOTES,
    # The maker's own data in a DNG file.
    ExifTags.Base.DNGPrivateData: ReadGap.MAKER_NOTES,
    ExifTags.Base.IPTCNAA: ReadGap.PHOTOSHOP_DATA,
    ExifTags.Base.ImageResources: ReadGap.PHOTOSHOP_DATA,
    # ImageSourceData, Photoshop's layers.
    37724: ReadGap.PHOTOSHOP_DATA,
    ExifTags.Base.InterColorProfile: ReadGap.COLOUR_PROFILE,
    52545: ReadGap.CONTENT_CREDENTIALS,
}
# Windows writes these in UTF-16, as bytes.
_UTF16_TAGS: Final = frozenset(range(0x9C9B, 0x9CA0))
# These start with eight bytes that name the encoding.
_CODED_GPS_TAGS: Final = frozenset(
    {ExifTags.GPS.GPSProcessingMethod, ExifTags.GPS.GPSAreaInformation}
)
_BYTE: Final = 1
_UTF8: Final = 129
_CAN_OWN_THE_REST: Final = frozenset(
    {
        ReadGap.DAMAGED,
        ReadGap.MAKER_NOTES,
        ReadGap.TOO_LARGE_PART,
        ReadGap.TOO_MANY_PICTURES,
        ReadGap.TOO_MUCH_METADATA,
    }
)
_ONLY_IN_BIG_TIFF: Final = frozenset({17, 18})


def walk_exif(data: bytes) -> Iterator[Block]:
    """Every field in a block of EXIF, and the thumbnail its second directory describes."""
    # Some programs repeat the name of the JPEG segment here.
    data = data.removeprefix(b"Exif\0\0")
    walk = _Walk(reader_of(data), is_file=False)
    gaps: set[ReadGap] = set()
    for block in walk.blocks():
        if isinstance(block, ReadGap):
            gaps.add(block)
        yield block
    # Maker notes may keep data anywhere in the block, and are named as not read already.
    # After damage we do not know what the rest belongs to.
    if gaps.isdisjoint(_CAN_OWN_THE_REST) and walk.has_unused_data(data):
        yield ReadGap.UNUSED_DATA


def walk_tiff(reader: ByteReader) -> Iterator[Block]:
    """Every field in a TIFF file, page by page."""
    yield from _Walk(reader, is_file=True).blocks()


class _Walk:
    """Goes through directories one by one: each, then the ones it points to."""

    def __init__(self, reader: ByteReader, *, is_file: bool) -> None:
        self._reader = reader
        self._tiff = TiffReader(reader)
        # A TIFF file, not a block of EXIF, whose second directory is for a thumbnail.
        self._is_file = is_file
        self._waiting = deque([(self._tiff.first_offset, _Role.PICTURE)])
        # Where each directory read so far starts, and how its tags are numbered.
        self._seen: set[tuple[int, object]] = set()
        self._tags_left = MAX_TAGS
        self._pictures = 0
        # What we read ourselves is never more than the file, unless values overlap. Those
        # could make a small file take hours. Pages may share a small table.
        self._bytes_left = reader.size + SHARED_BYTES
        # Each part of the block that something points to, by where it starts and ends.
        self._used: list[tuple[int, int]] = [self._tiff.head]

    def has_unused_data(self, data: bytes) -> bool:
        return has_data_outside(data, self._used)

    def blocks(self) -> Iterator[Block]:
        while self._waiting:
            offset, role = self._waiting.popleft()
            place = (offset, _NAMES.get(role))
            if place in self._seen:
                # Two pictures may share their EXIF, but a picture that comes again is a loop.
                if role in _PICTURES:
                    yield ReadGap.DAMAGED
                continue
            self._seen.add(place)
            if role in _PICTURES:
                self._pictures += 1
            if self._pictures > MAX_PICTURES:
                yield ReadGap.TOO_MANY_PICTURES
                return
            try:
                directory = self._tiff.directory_at(offset, most_entries=self._tags_left)
            except DamagedError:
                # The offset leads out of the file. Others may still be good.
                yield ReadGap.DAMAGED
                continue
            if directory is None:
                yield ReadGap.TOO_MUCH_METADATA
                continue
            self._tags_left -= len(directory.entries)
            self._used.append(directory.place)
            self._used += map(self._tiff.place_of, directory.entries)
            yield from self._directory(offset, role, directory)

    def _directory(self, offset: int, role: _Role, directory: Directory) -> Iterator[Block]:
        # Many programs leave the offset out where no directory can follow.
        if not (directory.is_whole if role in _PICTURES else directory.has_all_entries):
            yield ReadGap.DAMAGED
        exif = self._decoded(offset)
        position = position_of(exif) if role is _Role.GPS else None
        if position is not None:
            yield Observation(MetadataKind.GPS, GPS_POSITION, position)
        seen: set[int] = set()
        for entry in directory.entries:
            if entry.tag in seen or entry.size is None:
                # Pillow keeps the first of two, and none of an unknown type.
                yield ReadGap.DAMAGED
            elif not (position and entry.tag in _POSITION_TAGS):
                yield from self._entry(entry, role, exif)
            seen.add(entry.tag)
        if role in _PICTURES:
            yield from self._picture(role, directory, exif)
        # No format has a use for a directory after one of EXIF or GPS, so one there is hidden.
        if directory.next_offset and self._has_next(role, directory):
            is_thumbnail = role is _Role.PICTURE and not self._is_file
            follows = _Role.THUMBNAIL if is_thumbnail else role
            self._waiting.append((directory.next_offset, follows))

    def _has_next(self, role: _Role, directory: Directory) -> bool:
        """Whether the directory has room for the offset of a next one.

        Some programs leave it out after EXIF or GPS, and a value starts there.
        """
        end = directory.place[1]
        return role in _PICTURES or all(
            value_end <= end - self._tiff.next_length or start >= end
            for start, value_end in map(self._tiff.place_of, directory.entries)
        )

    def _decoded(self, offset: int) -> Image.Exif:
        exif = Image.Exif()
        exif.endian = self._tiff.endian
        exif.bigtiff = self._tiff.is_big
        with warnings.catch_warnings():
            warnings.simplefilter("ignore")
            exif.load_from_fp(self._reader.file, offset)
        return exif

    def _entry(self, entry: Entry, role: _Role, exif: Image.Exif) -> Iterator[Block]:
        name = _name(entry.tag, role)
        if not entry.size:
            # The core skips it, unless it does not know the name.
            yield Observation(MetadataKind.EXIF, name, text_value(""))
            return
        if role not in _NAMES:
            if entry.tag in _POINTERS:
                yield from self._follow(entry)
                return
            if entry.tag in _GAPS:
                yield _GAPS[entry.tag]
                return
            if entry.tag == _XMP:
                raw = self._bytes_of(entry)
                yield raw if isinstance(raw, ReadGap) else XmpBlock(raw)
                return
        value = self._value(entry, role, exif)
        if isinstance(value, ReadGap):
            yield value
        else:
            yield Observation(MetadataKind.EXIF, name, value)

    def _follow(self, entry: Entry) -> Iterator[Block]:
        role = _POINTERS[entry.tag]
        try:
            offsets = self._tiff.offsets_of(entry)
        except DamagedError:
            yield ReadGap.DAMAGED
            return
        if role is not _Role.SUB_PICTURE and len(offsets) != 1:
            yield ReadGap.DAMAGED
        # One past the limit is enough for the walk to see that there are too many.
        self._waiting.extend((offset, role) for offset in offsets[: MAX_PICTURES + 1])

    def _bytes_of(self, entry: Entry) -> bytes | ReadGap:
        self._bytes_left -= entry.size or 0
        if self._bytes_left < 0:
            return ReadGap.DAMAGED
        try:
            raw = self._tiff.bytes_of(entry)
        except DamagedError:
            return ReadGap.DAMAGED
        return ReadGap.TOO_LARGE_PART if raw is None else raw

    def _value(self, entry: Entry, role: _Role, exif: Image.Exif) -> Value | ReadGap:
        if entry.type == _UTF8:
            raw = self._bytes_of(entry)
            return raw if isinstance(raw, ReadGap) else text_value(decode_text(raw))
        if entry.type in _ONLY_IN_BIG_TIFF:
            return bytes_value(entry.count * 8)
        if entry.tag not in exif:
            return ReadGap.DAMAGED
        if entry.size is not None and entry.size > entry.count > MAX_NUMBERS:
            # Not decoded at all: a million numbers would take hundreds of MiB.
            return bytes_value(entry.size)
        return self._decoded_value(entry, role, exif)

    def _decoded_value(self, entry: Entry, role: _Role, exif: Image.Exif) -> Value | ReadGap:
        value = pillow_value(exif, entry.tag)
        if value is None:
            return ReadGap.DAMAGED
        if isinstance(value, str):
            # Pillow reads every text as Latin-1.
            return text_value(decode_text(value.encode("latin-1")))
        if isinstance(value, bytes):
            return self._binary(value, entry, role)
        numbers = numbers_in(value)
        # Pillow keeps the first number where it expects one.
        return numbers_value(numbers) if len(numbers) == entry.count else ReadGap.DAMAGED

    def _binary(self, raw: bytes, entry: Entry, role: _Role) -> Value:
        if entry.tag in _UTF16_TAGS:
            return text_value(raw.decode("utf-16-le", "replace"))
        is_coded = (
            entry.tag in _CODED_GPS_TAGS
            if role is _Role.GPS
            else entry.tag == ExifTags.Base.UserComment
        )
        if is_coded:
            coded = coded_text(raw, is_big_endian=self._tiff.endian == ">")
            if coded is not None:
                return text_value(coded)
        text = readable_text(raw)
        if text is not None:
            return text_value(text)
        if entry.type == _BYTE and len(raw) <= MAX_NUMBERS:
            return numbers_value(tuple(raw))
        return bytes_value(len(raw))

    def _picture(self, role: _Role, directory: Directory, exif: Image.Exif) -> Iterator[Block]:
        """The picture the directory describes, unless it is the one the file is there to show."""
        by_tag = {entry.tag: entry for entry in directory.entries}
        strips = self._strips(by_tag)
        self._used += strips
        jpeg = None
        size = None
        if _JPEG_OFFSET in by_tag:
            jpeg, size = self._jpeg(by_tag[_JPEG_OFFSET], by_tag.get(_JPEG_LENGTH))
        is_first = role is _Role.PICTURE and self._pictures == 1
        compression = pillow_value(exif, ExifTags.Base.Compression)
        if self._is_file:
            is_shown = is_first and not _is_smaller_copy(exif)
            # An old way to store the page itself.
            is_other = not is_shown or (jpeg is not None and compression != _OLD_JPEG)
        else:
            has_pixels = not by_tag.keys().isdisjoint(_PIXEL_OFFSETS)
            is_other = jpeg is not None or (has_pixels and not is_first)
        if is_other:
            place = PreviewPlace.TIFF if self._is_file else PreviewPlace.EXIF
            length = len(jpeg) if isinstance(jpeg, bytes) else 0
            yield preview(place, size or _size(exif), length)
        if isinstance(jpeg, ReadGap):
            yield jpeg
        elif jpeg is not None:
            yield JpegBlock(jpeg)
        tables = by_tag.get(ExifTags.Base.JPEGTables)
        if tables is not None and tables.size:
            raw = self._bytes_of(tables)
            yield raw if isinstance(raw, ReadGap) else JpegBlock(raw)
        if compression in _JPEG_COMPRESSIONS:
            yield from self._jpeg_strips(strips)

    def _strips(self, by_tag: Mapping[int, Entry]) -> list[tuple[int, int]]:
        """Where each strip or tile of the picture starts and ends, as far as the tags say."""
        places: list[tuple[int, int]] = []
        for offset_tag, length_tag in _PIXEL_PLACES:
            if offset_tag in by_tag and length_tag in by_tag:
                try:
                    offsets = self._tiff.offsets_of(by_tag[offset_tag])
                    lengths = self._tiff.offsets_of(by_tag[length_tag])
                except DamagedError:
                    continue
                places += [
                    (offset, offset + length)
                    for offset, length in zip(offsets, lengths, strict=False)
                    if length
                ]
        return places

    def _jpeg_strips(self, strips: list[tuple[int, int]]) -> Iterator[Block]:
        """What is in the strips that are JPEG streams of their own."""
        for start, end in strips:
            self._bytes_left -= end - start
            if self._bytes_left < 0:
                yield ReadGap.DAMAGED
                return
            if end - start > MAX_BLOCK_BYTES:
                yield ReadGap.TOO_LARGE_PART
                continue
            try:
                self._reader.seek(start)
                yield from walk_jpeg(reader_of(self._reader.read(end - start)))
            except DamagedError:
                yield ReadGap.DAMAGED
                return

    def _jpeg(
        self, offset_entry: Entry, length_entry: Entry | None
    ) -> tuple[bytes | ReadGap, tuple[int, int] | None]:
        """The JPEG a directory points to, and its width and height where it says them."""
        size = None
        try:
            (offset,) = self._tiff.offsets_of(offset_entry)
            self._reader.seek(offset)
            size = jpeg_size(self._reader)
            if length_entry is None:
                return ReadGap.DAMAGED, size
            (length,) = self._tiff.offsets_of(length_entry)
            if length > MAX_BLOCK_BYTES:
                return ReadGap.TOO_LARGE_PART, size
            self._used.append((offset, offset + length))
            self._reader.seek(offset)
            return self._reader.read(length), size
        # ValueError: more than one offset or length, or none.
        except DamagedError, ValueError:
            return ReadGap.DAMAGED, size


_OLD_SMALLER_COPY: Final = 2
# Compression 6 of TIFF 6.0. The two below store each strip as a JPEG stream.
_OLD_JPEG: Final = 6
_JPEG_COMPRESSIONS: Final = frozenset({7, 34892})
_PIXEL_PLACES: Final = (
    (ExifTags.Base.StripOffsets, ExifTags.Base.StripByteCounts),
    (ExifTags.Base.TileOffsets, ExifTags.Base.TileByteCounts),
)
_PIXEL_OFFSETS: Final = frozenset(offset for offset, _ in _PIXEL_PLACES)
_JPEG_OFFSET: Final = ExifTags.Base.JpegIFOffset
_JPEG_LENGTH: Final = ExifTags.Base.JpegIFByteCount
_POSITION_TAGS: Final = frozenset(range(ExifTags.GPS.GPSLatitudeRef, ExifTags.GPS.GPSAltitudeRef))


def _name(tag: int, role: _Role) -> str:
    """Pillow's name for the tag, or its number where there is none."""
    names = _NAMES.get(role)
    if names is not None:
        return names(tag).name if tag in names else f"{names.__name__}/0x{tag:04x}"
    if tag in ExifTags.Base:
        return ExifTags.Base(tag).name
    return NEWER_NAMES.get(tag, f"0x{tag:04x}")


def _is_smaller_copy(exif: Image.Exif) -> bool:
    kind = pillow_value(exif, ExifTags.Base.NewSubfileType)
    old_kind = pillow_value(exif, ExifTags.Base.SubfileType)
    return (isinstance(kind, int) and kind % 2 == 1) or old_kind == _OLD_SMALLER_COPY


def _size(exif: Image.Exif) -> tuple[int, int] | None:
    width = pillow_value(exif, ExifTags.Base.ImageWidth)
    height = pillow_value(exif, ExifTags.Base.ImageLength)
    return (width, height) if isinstance(width, int) and isinstance(height, int) else None
