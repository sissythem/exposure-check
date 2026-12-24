"""Walk a JPEG, PNG or WebP file and hand out every block that can hold metadata.

An image library reads what it needs to show a picture and leaves out the rest
without a word: an earlier text with the same name, a second photo after the
first, a text after the pixels. So this walk looks at every block of the file.
It passes over pixels and the blocks that only describe them, and hands out
anything else, even a block it does not know. It gives no block a meaning.

A walk that meets the end of the file too early raises `DamagedError`, after
everything before it was handed out.
"""

import io
import re
import struct
import zlib
from collections.abc import Iterator
from dataclasses import dataclass
from typing import Final

from exposure_check.adapters.byte_reader import MAX_BLOCK_BYTES, ByteReader, DamagedError
from exposure_check.adapters.text import decode_text
from exposure_check.adapters.tiff_directories import TiffReader
from exposure_check.core.file_read import (
    MetadataKind,
    Observation,
    PreviewPlace,
    ReadGap,
    Value,
    ValueForm,
    bytes_value,
    text_value,
)

MAX_PICTURES: Final = 100
# A photo of hundreds of megabytes has some tens of thousands of blocks.
MAX_BLOCKS: Final = 500_000
MAX_UNPACKED_BYTES: Final = 1024 * 1024
MAX_UNPACKED_BYTES_IN_ALL: Final = 8 * 1024 * 1024


@dataclass(frozen=True, slots=True)
class ExifBlock:
    data: bytes


@dataclass(frozen=True, slots=True)
class XmpBlock:
    data: bytes


@dataclass(frozen=True, slots=True)
class JpegBlock:
    """A JPEG picture inside the file, whose own metadata is still to be read."""

    data: bytes


type Block = ExifBlock | XmpBlock | JpegBlock | Observation | ReadGap


def preview(place: PreviewPlace, pixels: tuple[int, int] | None, length: int) -> Observation:
    """Another picture in the file, by its width and height, or by its length in bytes."""
    if pixels is None or min(pixels) < 1:
        return Observation(MetadataKind.PREVIEW, place, bytes_value(max(1, length)))
    shown = "{}x{}".format(*pixels)
    return Observation(MetadataKind.PREVIEW, place, Value(ValueForm.PIXELS, shown, len(shown)))


def _unknown(kind: MetadataKind, name: str, length: int) -> Observation:
    # At least 1, because an empty value is no finding, and the block is there.
    return Observation(kind, name, bytes_value(max(1, length)))


def reader_of(data: bytes) -> ByteReader:
    return ByteReader(io.BytesIO(data))


# --- JPEG ---

_FILL: Final = 0xFF
_START: Final = 0xD8
_END: Final = 0xD9
_START_OF_SCAN: Final = 0xDA
_COMMENT: Final = 0xFE
# Markers with no length after them: they belong in the pixels or start a picture.
_NEVER_BETWEEN_SEGMENTS: Final = frozenset({0x00, 0x01, *range(0xD0, 0xD8), _START})
_APP: Final = range(0xE0, 0xF0)
_FRAMES: Final = frozenset(range(0xC0, 0xD0)) - {0xC4, 0xC8, 0xCC}
# Frames, Huffman and other tables, restart intervals, and the number of lines.
_PIXEL_SEGMENTS: Final = _FRAMES | {0xC4, 0xCC, 0xDB, 0xDC, 0xDD, 0xDE, 0xDF}
# In the pixels, FF is followed by 00 or a restart marker. Any other marker ends them.
_MARKER_AFTER_PIXELS: Final = re.compile(rb"\xff[^\x00\xd0-\xd7\xff]")
_STEP: Final = 1024 * 1024

_XMP_NAME: Final = b"http://ns.adobe.com/xap/1.0/\0"
_LONG_XMP_NAME: Final = b"http://ns.adobe.com/xmp/extension/\0"
_ADOBE_LENGTH: Final = 12
# Up to where the pixels of a thumbnail start.
_JFIF_LENGTH: Final = 14
_JFXX_LENGTH: Final = 8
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
            reader.skip_zeros()
            if not reader.left:
                return
            head = reader.read_up_to(3)
            reader.seek(reader.position - len(head))
            if head != b"\xff\xd8\xff":
                yield ReadGap.DATA_AFTER_END
                return
            if pictures == MAX_PICTURES:
                yield ReadGap.TOO_MANY_PICTURES
                return
            pictures += 1
            in_picture = False
            yield preview(PreviewPlace.AFTER_THE_FIRST, _size_ahead(reader), reader.left)
            continue
        length = int.from_bytes(reader.read(2)) - 2
        if length < 0:
            raise DamagedError
        if marker in _PIXEL_SEGMENTS:
            reader.skip(length)
        elif marker == _START_OF_SCAN:
            reader.skip(length)
            _skip_pixels(reader)
        else:
            yield from _segment(marker, reader.read(length))
    yield ReadGap.TOO_MUCH_METADATA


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


def _segment(marker: int, data: bytes) -> Iterator[Block]:
    if marker == _COMMENT:
        yield Observation(MetadataKind.JPEG, "comment", text_value(decode_text(data)))
        return
    name = f"APP{marker - _APP.start}" if marker in _APP else f"0x{marker:02x}"
    known = _app_segment(name, data) if marker in _APP else None
    if known is None:
        yield _unknown(MetadataKind.JPEG, name, len(data))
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
        case "APP1" if data.startswith(_XMP_NAME):
            known = (XmpBlock(data.removeprefix(_XMP_NAME)),)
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
    if data.startswith(b"JFXX\0\x10"):
        jpeg = data[6:]
        size = jpeg_size(reader_of(jpeg))
        return (preview(PreviewPlace.JFIF, size, len(jpeg)), JpegBlock(jpeg))
    # Colours in a palette, or three bytes for each pixel.
    if data.startswith((b"JFXX\0\x11", b"JFXX\0\x13")) and len(data) >= _JFXX_LENGTH:
        return (preview(PreviewPlace.JFIF, (data[6], data[7]), len(data)),)
    return None


def _is_plain_mpf(data: bytes) -> bool:
    """Whether a list of the pictures in the file holds no more than where they are."""
    try:
        tiff = TiffReader(reader_of(data))
        directory = tiff.directory_at(tiff.first_offset)
    except DamagedError:
        return False
    if directory is None or not directory.is_whole or directory.next_offset:
        return False
    return {entry.tag for entry in directory.entries} <= _PLAIN_MPF_TAGS


# --- PNG ---

_PNG_SIGNATURE_LENGTH: Final = 8
_PIXEL_CHUNKS: Final = frozenset({b"IDAT", b"fdAT"})
# Chunks that only say how to show the pixels, with the most bytes each can
# have. A longer one is handed out as unknown.
_PLAIN_CHUNKS: Final = {
    **{b"IHDR": 13, b"PLTE": 768, b"tRNS": 256, b"cHRM": 32, b"gAMA": 4, b"sBIT": 4},
    **{b"sRGB": 1, b"cICP": 4, b"mDCV": 24, b"cLLI": 8, b"bKGD": 6, b"hIST": 512, b"pHYs": 9},
    **{b"acTL": 8, b"fcTL": 26},
}
_TIME: Final = struct.Struct(">H5B")
_RAW_PROFILE: Final = "Raw profile type "


def walk_png(reader: ByteReader) -> Iterator[Block]:
    """Every chunk of a PNG, up to its end and past the pixels."""
    reader.skip(_PNG_SIGNATURE_LENGTH)
    unpacker = _Unpacker()
    for _ in range(MAX_BLOCKS):
        length = int.from_bytes(reader.read(4))
        name = reader.read(4)
        if name == b"IEND" and length == 0:
            reader.skip(4)
            yield from _after_end(reader)
            return
        if name in _PIXEL_CHUNKS or length <= _PLAIN_CHUNKS.get(name, -1):
            reader.skip(length)
        elif length > MAX_BLOCK_BYTES:
            reader.skip(length)
            yield ReadGap.TOO_LARGE_PART
        else:
            yield from _png_chunk(name, reader.read(length), unpacker)
        # The checksum. A wrong one does not change what the chunk says.
        reader.skip(4)
    yield ReadGap.TOO_MUCH_METADATA


def _png_chunk(name: bytes, data: bytes, unpacker: _Unpacker) -> Iterator[Block]:
    match name:
        case b"tEXt" | b"zTXt" | b"iTXt":
            yield from _png_text(name, data, unpacker)
        case b"eXIf":
            yield ExifBlock(data)
        case b"tIME" if len(data) == _TIME.size:
            time = "{}-{:02}-{:02} {:02}:{:02}:{:02}".format(*_TIME.unpack(data))
            yield Observation(MetadataKind.PNG, "tIME", text_value(time))
        case b"iCCP":
            yield ReadGap.COLOUR_PROFILE
        case b"caBX":
            yield ReadGap.CONTENT_CREDENTIALS
        case _:
            yield _unknown(MetadataKind.PNG, name.decode("latin-1"), len(data))


def _png_text(name: bytes, data: bytes, unpacker: _Unpacker) -> Iterator[Block]:
    raw_keyword, separator, rest = data.partition(b"\0")
    if not separator:
        yield ReadGap.DAMAGED
        return
    keyword = decode_text(raw_keyword)
    is_packed = name == b"zTXt"
    if name == b"zTXt":
        # One byte for the method, and there is only one method.
        rest = rest[1:]
    elif name == b"iTXt":
        is_packed = rest[:1] == b"\1"
        _language, _, rest = rest[2:].partition(b"\0")
        translated, _, rest = rest.partition(b"\0")
        if translated:
            # The keyword in another language, which is a text like any other.
            yield Observation(MetadataKind.PNG_TEXT, keyword, text_value(decode_text(translated)))
    if is_packed:
        rest, gap = unpacker.unpack(rest)
        if gap is not None:
            yield gap
    yield from _png_text_meaning(keyword, rest)


def _png_text_meaning(keyword: str, text: bytes) -> Iterator[Block]:
    if keyword == "XML:com.adobe.xmp":
        yield XmpBlock(text)
    elif keyword.startswith(_RAW_PROFILE):
        yield from _raw_profile(keyword, text)
    else:
        yield Observation(MetadataKind.PNG_TEXT, keyword, text_value(decode_text(text)))


def _raw_profile(keyword: str, text: bytes) -> Iterator[Block]:
    """Metadata of another format, which ImageMagick writes as a name, a length and hex digits."""
    try:
        _name, length, digits = text.split(maxsplit=2)
        data = bytes.fromhex(digits.decode("ascii"))
        is_whole = len(data) == int(length)
    except ValueError:
        yield ReadGap.DAMAGED
        return
    if not is_whole:
        yield ReadGap.DAMAGED
    kind = keyword.removeprefix(_RAW_PROFILE).lower()
    match kind:
        case "exif" | "app1" if not data.startswith(_XMP_NAME):
            yield ExifBlock(data)
        case "xmp" | "app1":
            yield XmpBlock(data.removeprefix(_XMP_NAME))
        case "iptc" | "8bim":
            yield ReadGap.PHOTOSHOP_DATA
        case "icc" | "icm":
            yield ReadGap.COLOUR_PROFILE
        case _:
            yield _unknown(MetadataKind.PNG_TEXT, keyword, len(data))


class _Unpacker:
    """Unpacks compressed texts, up to a limit for each and one for the whole file."""

    def __init__(self) -> None:
        self._left = MAX_UNPACKED_BYTES_IN_ALL

    def unpack(self, packed: bytes) -> tuple[bytes, ReadGap | None]:
        """The text as far as it could be unpacked, and what went wrong if it is not all."""
        limit = min(MAX_UNPACKED_BYTES, self._left)
        if not limit:
            return b"", ReadGap.TOO_LARGE_PART
        worker = zlib.decompressobj()
        try:
            text = worker.decompress(packed, limit)
        except zlib.error:
            return b"", ReadGap.DAMAGED
        self._left -= len(text)
        if worker.eof and not worker.unused_data:
            return text, None
        if len(text) == limit:
            # Only its start is here, which must not pass for the whole.
            return b"", ReadGap.TOO_LARGE_PART
        return text, ReadGap.DAMAGED


# --- WebP ---

_CHUNK_HEAD: Final = 8
_FRAME_HEAD: Final = 16
_PLAIN_WEBP_CHUNKS: Final = {b"VP8X": 10, b"ANIM": 6}
_WEBP_PIXEL_CHUNKS: Final = frozenset({b"VP8 ", b"VP8L", b"ALPH"})


def walk_webp(reader: ByteReader) -> Iterator[Block]:
    """Every chunk of a WebP file, those inside a frame of an animation too."""
    reader.skip(4)
    # The size counts what follows it.
    end = int.from_bytes(reader.read(4), "little") + _CHUNK_HEAD
    reader.skip(4)
    for _ in range(MAX_BLOCKS):
        if reader.position + _CHUNK_HEAD > min(end, reader.size):
            break
        name = reader.read(4)
        length = int.from_bytes(reader.read(4), "little")
        if name == b"ANMF" and length >= _FRAME_HEAD:
            # The chunks of the frame come next, and are read as the others are.
            reader.skip(_FRAME_HEAD)
            continue
        if reader.position + length > end:
            raise DamagedError
        if name in _WEBP_PIXEL_CHUNKS or length <= _PLAIN_WEBP_CHUNKS.get(name, -1):
            reader.skip(length)
        elif length > MAX_BLOCK_BYTES:
            reader.skip(length)
            yield ReadGap.TOO_LARGE_PART
        else:
            yield _webp_chunk(name, reader.read(length))
        # A chunk of odd length has one byte more, which some programs leave out at the end.
        reader.skip(min(length % 2, reader.left))
    else:
        yield ReadGap.TOO_MUCH_METADATA
        return
    if end > reader.size:
        raise DamagedError
    yield from _after_end(reader)


def _webp_chunk(name: bytes, data: bytes) -> Block:
    match name:
        case b"EXIF":
            return ExifBlock(data)
        case b"XMP ":
            return XmpBlock(data)
        case b"ICCP":
            return ReadGap.COLOUR_PROFILE
        case b"C2PA":
            return ReadGap.CONTENT_CREDENTIALS
        case _:
            return _unknown(MetadataKind.WEBP, name.decode("latin-1"), len(data))


def _after_end(reader: ByteReader) -> Iterator[Block]:
    reader.skip_zeros()
    if reader.left:
        yield ReadGap.DATA_AFTER_END
