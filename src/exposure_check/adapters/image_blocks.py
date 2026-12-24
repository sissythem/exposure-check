"""Walk a PNG or WebP file and hand out every block that can hold metadata.

An image library reads what it needs to show a picture and leaves out the rest
without a word: an earlier text with the same name, a second photo after the
first, a text after the pixels. So this walk looks at every block of the file.
It passes over pixels and the blocks that only describe them, and hands out
anything else, even a block it does not know. It gives no block a meaning.
`jpeg_blocks.py` does the same for a JPEG.

A walk that meets the end of the file too early raises `DamagedError`, after
everything before it was handed out.
"""

import io
import struct
import zlib
from collections.abc import Iterator
from dataclasses import dataclass
from typing import Final

from exposure_check.adapters.byte_reader import MAX_BLOCK_BYTES, ByteReader, DamagedError
from exposure_check.adapters.text import decode_text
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
    """Another picture in the file, by its width and height, or by its length in bytes.

    A length of 0 is one we do not know.
    """
    if pixels is None or min(pixels) < 1:
        return Observation(MetadataKind.PREVIEW, place, bytes_value(length))
    shown = "{}x{}".format(*pixels)
    return Observation(MetadataKind.PREVIEW, place, Value(ValueForm.PIXELS, shown, len(shown)))


def unknown(kind: MetadataKind, name: str, length: int) -> Observation:
    """A block we have no reader for. The core does not have its name in a table either."""
    return Observation(kind, name, bytes_value(length))


def reader_of(data: bytes) -> ByteReader:
    return ByteReader(io.BytesIO(data))


# What an XMP block starts with in a JPEG, and in a raw profile that came from one.
XMP_NAME: Final = b"http://ns.adobe.com/xap/1.0/\0"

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
            yield unknown(MetadataKind.PNG, name.decode("latin-1"), len(data))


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
        language, _, rest = rest[2:].partition(b"\0")
        if language and language != b"x-default":
            yield Observation(MetadataKind.PNG, "iTXt/language", text_value(decode_text(language)))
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
        case "exif" | "app1" if not data.startswith(XMP_NAME):
            yield ExifBlock(data)
        case "xmp" | "app1":
            yield XmpBlock(data.removeprefix(XMP_NAME))
        case "iptc" | "8bim":
            yield ReadGap.PHOTOSHOP_DATA
        case "icc" | "icm":
            yield ReadGap.COLOUR_PROFILE
        case _:
            yield unknown(MetadataKind.PNG_TEXT, keyword, len(data))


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
    has_picture = False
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
        has_picture = has_picture or name in _WEBP_PIXEL_CHUNKS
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
    if end > reader.size or not has_picture:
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
            return unknown(MetadataKind.WEBP, name.decode("latin-1"), len(data))


def _after_end(reader: ByteReader) -> Iterator[Block]:
    reader.skip_zeros()
    if reader.left:
        yield ReadGap.DATA_AFTER_END
