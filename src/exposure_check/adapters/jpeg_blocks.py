"""Walk a JPEG file and hand out every segment that can hold metadata.

It works as the walks in `image_blocks.py` do. A segment that only describes
the pixels is passed over when it has the shape the format gives it, and handed
out as unknown when it does not.
"""

import re
import struct
from collections.abc import Iterator, Mapping
from typing import Final

from exposure_check.adapters.byte_reader import ByteReader, DamagedError
from exposure_check.adapters.image_blocks import (
    MAX_BLOCKS,
    MAX_PICTURES,
    XMP_NAME,
    Block,
    ExifBlock,
    JpegBlock,
    XmpBlock,
    preview,
    reader_of,
    unknown,
)
from exposure_check.adapters.text import decode_text
from exposure_check.adapters.tiff_directories import TiffReader, has_data_outside
from exposure_check.core.file_read import (
    MetadataKind,
    Observation,
    PreviewPlace,
    ReadGap,
    text_value,
)

_FILL: Final = 0xFF
_START: Final = 0xD8
_END: Final = 0xD9
_START_OF_SCAN: Final = 0xDA
_COMMENT: Final = 0xFE
# Markers with no length after them: they belong in the pixels or start a picture.
_NEVER_BETWEEN_SEGMENTS: Final = frozenset({0x00, 0x01, *range(0xD0, 0xD8), _START})
_APP: Final = range(0xE0, 0xF0)
_FRAMES: Final = frozenset(range(0xC0, 0xD0)) - {0xC4, 0xC8, 0xCC}
_HUFFMAN_TABLES: Final = 0xC4
_ARITHMETIC_TABLES: Final = 0xCC
_QUANTISATION_TABLES: Final = 0xDB
_HIERARCHY: Final = 0xDE
# The number of lines, the restart interval and the expansion have a fixed length.
_FIXED_LENGTHS: Final[Mapping[int, int]] = {0xDC: 2, 0xDD: 2, 0xDF: 1}
_PIXEL_SEGMENTS: Final[Mapping[int, str]] = {
    **{marker: f"SOF{marker - 0xC0}" for marker in _FRAMES},
    **{_HUFFMAN_TABLES: "DHT", _ARITHMETIC_TABLES: "DAC", _QUANTISATION_TABLES: "DQT"},
    **{_HIERARCHY: "DHP", 0xDC: "DNL", 0xDD: "DRI", 0xDF: "EXP"},
}
_FRAME_HEAD: Final = 6
_BYTES_FOR_EACH_COMPONENT: Final = 3
_MAX_ARITHMETIC_BYTES: Final = 16
_LAST_TABLE: Final = 3
_SCAN_SETTINGS: Final = 4
# In the pixels, FF is followed by 00 or a restart marker. Any other marker ends them.
_MARKER_AFTER_PIXELS: Final = re.compile(rb"\xff[^\x00\xd0-\xd7\xff]")
_STEP: Final = 1024 * 1024

_LONG_XMP_NAME: Final = b"http://ns.adobe.com/xmp/extension/\0"
_ADOBE_LENGTH: Final = 12
# Up to where the pixels of a thumbnail start.
_JFIF_LENGTH: Final = 14
_JFXX_LENGTH: Final = 8
_JFXX_JPEG: Final = 0x10
# The bytes for the palette and for each pixel: colours by number, and by their three parts.
_JFXX_COLOURS: Final[Mapping[int, tuple[int, int]]] = {0x11: (768, 1), 0x13: (0, 3)}
# Version, number of pictures, and where each one is. Others can identify a picture.
_PLAIN_MPF_TAGS: Final = frozenset({0xB000, 0xB001, 0xB002})


def walk_jpeg(reader: ByteReader) -> Iterator[Block]:
    """Every block of a JPEG, and of each picture that follows the first in the same file."""
    pictures = 1
    in_picture = False
    for _ in range(MAX_BLOCKS):
        if not in_picture:
            if reader.read(2) != bytes((0xFF, _START)):
                raise DamagedError
            in_picture = True
        marker = _next_marker(reader)
        if marker == _END:
            gap = _what_follows(reader, pictures)
            if gap is not None:
                yield gap
            if gap is not None or not reader.left:
                return
            pictures += 1
            in_picture = False
            yield preview(PreviewPlace.AFTER_THE_FIRST, _size_ahead(reader), reader.left)
            continue
        length = int.from_bytes(reader.read(2)) - 2
        if length < 0:
            raise DamagedError
        if marker in _PIXEL_SEGMENTS:
            if not _has_its_shape(marker, reader.read(length)):
                yield unknown(MetadataKind.JPEG, _PIXEL_SEGMENTS[marker], length)
        elif marker == _START_OF_SCAN:
            data = reader.read(length)
            # Two bytes for each component, after their number and before three settings.
            if not data or length != _SCAN_SETTINGS + 2 * data[0]:
                yield unknown(MetadataKind.JPEG, "SOS", length)
            _skip_pixels(reader)
        else:
            yield from _segment(marker, reader.read(length))
    yield ReadGap.TOO_MUCH_METADATA


def _what_follows(reader: ByteReader, pictures: int) -> ReadGap | None:
    """Why the walk ends after a picture. None at the end, or where another picture starts."""
    reader.skip_zeros()
    if not reader.left:
        return None
    head = reader.read_up_to(3)
    reader.seek(reader.position - len(head))
    if head != b"\xff\xd8\xff":
        return ReadGap.DATA_AFTER_END
    return ReadGap.TOO_MANY_PICTURES if pictures == MAX_PICTURES else None


def jpeg_size(reader: ByteReader) -> tuple[int, int] | None:
    """The width and height of the JPEG that starts here, or None if it does not say."""
    try:
        reader.skip(2)
        for _ in range(MAX_BLOCKS):
            marker = _next_marker(reader)
            if marker in {_END, _START_OF_SCAN}:
                return None
            length = int.from_bytes(reader.read(2)) - 2
            if marker in _FRAMES:
                _, height, width = struct.unpack(">BHH", reader.read(5))
                return width, height
            reader.skip(max(0, length))
    except DamagedError:
        pass
    return None


def _size_ahead(reader: ByteReader) -> tuple[int, int] | None:
    start = reader.position
    size = jpeg_size(reader)
    reader.seek(start)
    return size


def _next_marker(reader: ByteReader) -> int:
    if reader.read(1) != b"\xff":
        raise DamagedError
    # Any number of FF bytes may come before the marker.
    while (marker := reader.read(1)[0]) == _FILL:
        pass
    if marker in _NEVER_BETWEEN_SEGMENTS:
        raise DamagedError
    return marker


def _skip_pixels(reader: ByteReader) -> None:
    while part := reader.read_up_to(_STEP):
        found = _MARKER_AFTER_PIXELS.search(part)
        if found is not None:
            reader.seek(reader.position - len(part) + found.start())
            return
        # The marker's two bytes can fall on either side of a step.
        if part.endswith(b"\xff") and reader.left:
            reader.seek(reader.position - 1)
    raise DamagedError


def _has_its_shape(marker: int, data: bytes) -> bool:
    """Whether a segment about the pixels is as long as its own content says it should be."""
    if marker in _FIXED_LENGTHS:
        return len(data) == _FIXED_LENGTHS[marker]
    if marker == _ARITHMETIC_TABLES:
        return len(data) % 2 == 0 and len(data) <= _MAX_ARITHMETIC_BYTES
    if marker in {_HUFFMAN_TABLES, _QUANTISATION_TABLES}:
        return _holds_only_tables(marker, data)
    return (
        len(data) >= _FRAME_HEAD
        and len(data) == _FRAME_HEAD + _BYTES_FOR_EACH_COMPONENT * data[_FRAME_HEAD - 1]
    )


def _holds_only_tables(marker: int, data: bytes) -> bool:
    """Whether the segment is made of tables from end to end, and none comes twice."""
    seen: set[int] = set()
    position = 0
    while position < len(data):
        # Four bits for the table's class or precision, and four for its number.
        name = data[position]
        if name in seen or name >> 4 > 1 or name & 0x0F > _LAST_TABLE:
            return False
        seen.add(name)
        if marker == _QUANTISATION_TABLES:
            position += 1 + 64 * (1 + (name >> 4))
        else:
            # How many codes there are of each of sixteen lengths, then the codes.
            position += 17 + sum(data[position + 1 : position + 17])
    return position == len(data) > 0


def _segment(marker: int, data: bytes) -> Iterator[Block]:
    if marker == _COMMENT:
        yield Observation(MetadataKind.JPEG, "comment", text_value(decode_text(data)))
        return
    name = f"APP{marker - _APP.start}" if marker in _APP else f"0x{marker:02x}"
    known = _app_segment(name, data) if marker in _APP else None
    if known is None:
        yield unknown(MetadataKind.JPEG, name, len(data))
    else:
        yield from known


def _app_segment(name: str, data: bytes) -> tuple[Block, ...] | None:
    """What is in an application segment, or None when it is not one we know."""
    known: tuple[Block, ...] | None = None
    match name:
        case "APP0":
            known = _jfif(data)
        case "APP1" if data.startswith(b"Exif\0"):
            known = (ExifBlock(data[6:]),)
        case "APP1" if data.startswith(XMP_NAME):
            known = (XmpBlock(data.removeprefix(XMP_NAME)),)
        case "APP1" if data.startswith(_LONG_XMP_NAME):
            known = (ReadGap.SPLIT_XMP,)
        case "APP2" if data.startswith(b"ICC_PROFILE\0"):
            known = (ReadGap.COLOUR_PROFILE,)
        case "APP2" if data.startswith(b"MPF\0") and _is_plain_mpf(data[4:]):
            known = ()
        case "APP11" if data.startswith(b"JP") and b"jumb" in data[:24]:
            known = (ReadGap.CONTENT_CREDENTIALS,)
        case "APP13" if data.startswith(b"Photoshop "):
            known = (ReadGap.PHOTOSHOP_DATA,)
        case "APP14" if data.startswith(b"Adobe") and len(data) == _ADOBE_LENGTH:
            known = ()
        case _:
            pass
    return known


def _jfif(data: bytes) -> tuple[Block, ...] | None:
    """The thumbnail in a JFIF or JFXX segment. None when the segment holds anything more."""
    if data.startswith(b"JFIF\0") and len(data) >= _JFIF_LENGTH:
        width, height = data[12], data[13]
        if len(data) != _JFIF_LENGTH + 3 * width * height:
            return None
        if not width * height:
            return ()
        return (preview(PreviewPlace.JFIF, (width, height), len(data)),)
    return _jfxx(data) if data.startswith(b"JFXX\0") and len(data) >= _JFXX_LENGTH else None


def _jfxx(data: bytes) -> tuple[Block, ...] | None:
    if data[5] == _JFXX_JPEG:
        jpeg = data[6:]
        return (preview(PreviewPlace.JFIF, jpeg_size(reader_of(jpeg)), len(jpeg)), JpegBlock(jpeg))
    if data[5] not in _JFXX_COLOURS:
        return None
    palette, for_each_pixel = _JFXX_COLOURS[data[5]]
    width, height = data[6], data[7]
    thumbnail = preview(PreviewPlace.JFIF, (width, height), len(data))
    if len(data) == _JFXX_LENGTH + palette + for_each_pixel * width * height:
        return (thumbnail,)
    return (thumbnail, unknown(MetadataKind.JPEG, "APP0", len(data)))


def _is_plain_mpf(data: bytes) -> bool:
    """Whether a list of the pictures in the file holds no more than where they are."""
    try:
        tiff = TiffReader(reader_of(data))
        directory = tiff.directory_at(tiff.first_offset)
    except DamagedError:
        return False
    if directory is None or not directory.is_whole or directory.next_offset:
        return False
    if not {entry.tag for entry in directory.entries} <= _PLAIN_MPF_TAGS:
        return False
    used = [tiff.head, directory.place, *map(tiff.place_of, directory.entries)]
    return not has_data_outside(data, used)
