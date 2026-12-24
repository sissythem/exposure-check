"""Read EXIF, and the directories of a TIFF file, with Pillow.

Pillow's `Exif` skips a tag it cannot read with a warning at most, so every
directory's own list of tags is read first and compared with what Pillow
returns. A tag that is missing makes the file damaged. `Image.open` is never
used, so no pixel is decoded.
"""

import math
import warnings
from collections import deque
from collections.abc import Iterator, Mapping
from enum import Enum, auto
from typing import Final, cast

from PIL import ExifTags, Image

from exposure_check.adapters.byte_reader import MAX_BLOCK_BYTES, ByteReader, DamagedError
from exposure_check.adapters.image_blocks import (
    MAX_PICTURES,
    Block,
    JpegBlock,
    XmpBlock,
    jpeg_size,
    preview,
    reader_of,
)
from exposure_check.adapters.text import decode_text, decode_utf16
from exposure_check.adapters.tiff_directories import Directory, Entry, TiffReader
from exposure_check.core.file_read import (
    GPS_POSITION,
    MetadataKind,
    Observation,
    PreviewPlace,
    ReadGap,
    Value,
    ValueForm,
    bytes_value,
    text_value,
)

# In all directories together. A photo has a few hundred.
MAX_TAGS: Final = 0x10000
# A longer list is only ever a table for the pixels, and is given by its length.
MAX_NUMBERS: Final = 20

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
_ONLY_IN_BIG_TIFF: Final = frozenset({17, 18})


def walk_exif(data: bytes) -> Iterator[Block]:
    """Every field in a block of EXIF, and the thumbnail its second directory describes."""
    # Some programs repeat the name of the JPEG segment here.
    reader = reader_of(data.removeprefix(b"Exif\0\0"))
    yield from _Walk(reader, after_first=_Role.THUMBNAIL).blocks()


def walk_tiff(reader: ByteReader) -> Iterator[Block]:
    """Every field in a TIFF file, page by page."""
    yield from _Walk(reader, after_first=_Role.PICTURE).blocks()


class _Walk:
    """Goes through directories one by one: each, then the ones it points to."""

    def __init__(self, reader: ByteReader, *, after_first: _Role) -> None:
        self._reader = reader
        self._tiff = TiffReader(reader)
        self._after_first = after_first
        self._waiting = deque([(self._tiff.first_offset, _Role.PICTURE)])
        # Where each directory read so far starts, and how its tags are numbered.
        self._seen: set[tuple[int, object]] = set()
        self._tags_left = MAX_TAGS
        self._pictures = 0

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
            yield from self._directory(offset, role, directory)

    def _directory(self, offset: int, role: _Role, directory: Directory) -> Iterator[Block]:
        # Many programs leave the offset out where no directory can follow.
        if not (directory.is_whole if role in _PICTURES else directory.has_all_entries):
            yield ReadGap.DAMAGED
        exif = self._decoded(offset)
        position = _position(exif) if role is _Role.GPS else None
        if position is not None:
            yield Observation(MetadataKind.GPS, GPS_POSITION, position)
        seen: set[int] = set()
        for entry in directory.entries:
            if entry.tag in seen or entry.size is None:
                # Pillow keeps the first of two, and none of an unknown type.
                yield ReadGap.DAMAGED
            elif entry.size and not (position and entry.tag in _POSITION_TAGS):
                yield from self._entry(entry, role, exif)
            seen.add(entry.tag)
        if role in _PICTURES:
            yield from self._picture(role, directory, exif)
            if directory.next_offset:
                follows = self._after_first if role is _Role.PICTURE else role
                self._waiting.append((directory.next_offset, follows))

    def _decoded(self, offset: int) -> Image.Exif:
        exif = Image.Exif()
        exif.endian = self._tiff.endian
        exif.bigtiff = self._tiff.is_big
        with warnings.catch_warnings():
            warnings.simplefilter("ignore")
            exif.load_from_fp(self._reader.file, offset)
        return exif

    def _entry(self, entry: Entry, role: _Role, exif: Image.Exif) -> Iterator[Block]:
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
            yield Observation(MetadataKind.EXIF, _name(entry.tag, role), value)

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
        value = _get(exif, entry.tag)
        if value is None:
            return ReadGap.DAMAGED
        if isinstance(value, str):
            # Pillow reads every text as Latin-1.
            return text_value(decode_text(value.encode("latin-1")))
        if isinstance(value, bytes):
            return self._binary(value, entry, role)
        numbers = _numbers(value)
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
            coded = _coded_text(raw, is_big_endian=self._tiff.endian == ">")
            if coded is not None:
                return text_value(coded)
        text = _readable(raw)
        if text is not None:
            return text_value(text)
        if entry.type == _BYTE and len(raw) <= MAX_NUMBERS:
            return numbers_value(tuple(float(byte) for byte in raw))
        return bytes_value(len(raw))

    def _picture(self, role: _Role, directory: Directory, exif: Image.Exif) -> Iterator[Block]:
        """The picture the directory describes, where it is not one the reader of a page sees."""
        jpeg = None
        by_tag = {entry.tag: entry for entry in directory.entries}
        if _JPEG_OFFSET in by_tag and _JPEG_LENGTH in by_tag:
            jpeg = self._jpeg(by_tag[_JPEG_OFFSET], by_tag[_JPEG_LENGTH])
        has_pixels = jpeg is not None or ExifTags.Base.StripOffsets in by_tag
        if role is _Role.THUMBNAIL and has_pixels:
            yield _preview(PreviewPlace.EXIF, jpeg, exif)
        elif _is_smaller_copy(exif):
            yield _preview(PreviewPlace.TIFF, jpeg, exif)
        if isinstance(jpeg, ReadGap):
            yield jpeg
        elif jpeg is not None:
            yield JpegBlock(jpeg)

    def _jpeg(self, offset_entry: Entry, length_entry: Entry) -> bytes | ReadGap:
        try:
            offsets = self._tiff.offsets_of(offset_entry)
            lengths = self._tiff.offsets_of(length_entry)
            if len(offsets) != 1 or len(lengths) != 1:
                return ReadGap.DAMAGED
            if lengths[0] > MAX_BLOCK_BYTES:
                return ReadGap.TOO_LARGE_PART
            self._reader.seek(offsets[0])
            return self._reader.read(lengths[0])
        except DamagedError:
            return ReadGap.DAMAGED


_DEGREES_MINUTES_SECONDS: Final = 3
_OLD_SMALLER_COPY: Final = 2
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


def _get(exif: Image.Exif, tag: int) -> object:
    """A tag's value as Pillow decodes it, or None when it is not there or cannot be decoded."""
    with warnings.catch_warnings():
        warnings.simplefilter("ignore")
        # Pillow raises a KeyError for some tags with the wrong number of values,
        # and `get` turns that into None too.
        return exif.get(tag)


def _numbers(value: object) -> tuple[float, ...]:
    """A value of Pillow's as numbers. A zero denominator gives nan."""
    parts = cast(tuple[object, ...], value) if isinstance(value, tuple) else (value,)
    return tuple(float(part) for part in parts)  # pyright: ignore[reportArgumentType] # Pillow gives only numbers for the types that are neither text nor bytes


def numbers_value(numbers: tuple[float, ...]) -> Value:
    shown = ", ".join(f"{number:.10g}" for number in numbers)
    return Value(ValueForm.NUMBERS, shown, len(shown))


def _readable(raw: bytes) -> str | None:
    """`raw` as text when every byte of it is, and None for anything else."""
    try:
        text = raw.rstrip(b"\0").decode("utf-8")
    except UnicodeDecodeError:
        return None
    return text if all(letter.isprintable() or letter in "\t\r\n" for letter in text) else None


def _coded_text(raw: bytes, *, is_big_endian: bool) -> str | None:
    """A text that starts with the name of its encoding, or None when it names none we know."""
    code, rest = raw[:8], raw[8:]
    if code == b"UNICODE\0":
        return decode_utf16(rest, is_big_endian=is_big_endian)
    if code == b"JIS\0\0\0\0\0":
        return rest.decode("iso2022_jp", "replace")
    if code in {b"ASCII\0\0\0", bytes(8)}:
        return decode_text(rest)
    return None


def _position(exif: Image.Exif) -> Value | None:
    """Latitude and longitude in decimal degrees, or None when a part is missing or unusable."""
    latitude = _degrees(exif, ExifTags.GPS.GPSLatitudeRef, "NS", limit=90)
    longitude = _degrees(exif, ExifTags.GPS.GPSLongitudeRef, "EW", limit=180)
    if latitude is None or longitude is None:
        return None
    # Seven decimals are about a centimetre. Adding 0 turns -0 into 0.
    shown = ", ".join(
        f"{round(degrees, 7) + 0:.7f}".rstrip("0").rstrip(".") for degrees in (latitude, longitude)
    )
    return Value(ValueForm.NUMBERS, shown, len(shown))


def _degrees(exif: Image.Exif, ref_tag: int, directions: str, *, limit: int) -> float | None:
    """One half of a position. Its value is in the tag after the one with its direction."""
    direction = _get(exif, ref_tag)
    value = _get(exif, ref_tag + 1)
    if not isinstance(direction, str) or isinstance(value, str | bytes | None):
        return None
    letter = direction.strip("\0 ").upper()
    numbers = _numbers(value)
    if letter not in set(directions) or len(numbers) > _DEGREES_MINUTES_SECONDS:
        return None
    if not all(math.isfinite(number) and number >= 0 for number in numbers):
        return None
    degrees = sum(number / 60**power for power, number in enumerate(numbers))
    if degrees > limit:
        return None
    return -degrees if letter in "SW" else degrees


def _is_smaller_copy(exif: Image.Exif) -> bool:
    kind = _get(exif, ExifTags.Base.NewSubfileType)
    old_kind = _get(exif, ExifTags.Base.SubfileType)
    return (isinstance(kind, int) and kind % 2 == 1) or old_kind == _OLD_SMALLER_COPY


def _preview(place: PreviewPlace, jpeg: bytes | ReadGap | None, exif: Image.Exif) -> Observation:
    if isinstance(jpeg, bytes):
        return preview(place, jpeg_size(reader_of(jpeg)), len(jpeg))
    width = _get(exif, ExifTags.Base.ImageWidth)
    height = _get(exif, ExifTags.Base.ImageLength)
    size = (width, height) if isinstance(width, int) and isinstance(height, int) else None
    return preview(place, size, 0)
