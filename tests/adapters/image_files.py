"""Builds invented images, byte by byte where a library would not write what a test needs.

Run as a program, it writes the image in examples/ again:
`uv run --locked python tests/adapters/image_files.py examples/photo.jpg`
"""

import io
import struct
import sys
import zlib
from collections.abc import Sequence
from dataclasses import dataclass
from pathlib import Path
from typing import Final

from PIL import Image, ImageDraw

OWNER: Final = "Zebedee Quorn"
XMP_NAME: Final = b"http://ns.adobe.com/xap/1.0/\0"

ASCII, SHORT, LONG, RATIONAL, UNDEFINED = 2, 3, 4, 5, 7


@dataclass(frozen=True)
class Tag:
    """One tag of a directory. `count` is what the file claims, whatever `data` holds."""

    tag: int
    type: int
    count: int
    data: bytes


@dataclass(frozen=True)
class Pointer:
    """A tag that points to other directories."""

    tag: int
    directories: tuple[Directory, ...]


@dataclass(frozen=True)
class Jpeg:
    """The two tags that say where a JPEG picture is."""

    data: bytes


type Directory = Sequence[Tag | Pointer | Jpeg]


def text(tag: int, value: str) -> Tag:
    data = value.encode() + b"\0"
    return Tag(tag, ASCII, len(data), data)


def short(tag: int, value: int) -> Tag:
    return Tag(tag, SHORT, 1, struct.pack("<H", value))


def rationals(tag: int, *pairs: tuple[int, int]) -> Tag:
    return Tag(tag, RATIONAL, len(pairs), b"".join(struct.pack("<II", *pair) for pair in pairs))


def tiff(*chain: Directory, is_big: bool = False, last_next: int = 0) -> bytes:
    """A little-endian TIFF structure whose directories follow one another."""
    head = struct.pack("<2sHHH", b"II", 43, 8, 0) if is_big else struct.pack("<2sH", b"II", 42)
    offset_format = "<Q" if is_big else "<I"
    out = bytearray(head + bytes(struct.calcsize(offset_format)))
    following = last_next
    for directory in reversed(chain):
        following = _place(out, directory, following, is_big=is_big)
    struct.pack_into(offset_format, out, len(head), following)
    return bytes(out)


def _place(out: bytearray, directory: Directory, following: int, *, is_big: bool) -> int:
    """Write a directory after what it points to, and return where it starts."""
    letter = "Q" if is_big else "I"
    room = struct.calcsize(letter)
    entries: list[tuple[int, int, int, bytes]] = []
    for item in directory:
        match item:
            case Tag(tag, kind, count, data):
                if len(data) > room:
                    data = struct.pack(f"<{letter}", _append(out, data))
                entries.append((tag, kind, count, data))
            case Pointer(tag, directories):
                places = [_place(out, child, 0, is_big=is_big) for child in directories]
                data = struct.pack(f"<{len(places)}I", *places)
                if len(data) > room:
                    data = struct.pack(f"<{letter}", _append(out, data))
                entries.append((tag, LONG, len(places), data))
            case Jpeg(data):
                entries.append((0x201, LONG, 1, struct.pack("<I", _append(out, data))))
                entries.append((0x202, LONG, 1, struct.pack("<I", len(data))))
    raw = struct.pack("<Q" if is_big else "<H", len(entries))
    raw += b"".join(struct.pack(f"<HH{letter}{room}s", *entry) for entry in entries)
    return _append(out, raw + struct.pack(f"<{letter}", following))


def _append(out: bytearray, data: bytes) -> int:
    start = len(out)
    out += data
    return start


def gps(*, latitude_ref: str = "N", longitude_ref: str = "W") -> Pointer:
    """51.5, -0.125 unless the letters say something else."""
    return Pointer(
        0x8825,
        (
            (
                text(1, latitude_ref),
                rationals(2, (51, 1), (30, 1), (0, 1)),
                text(3, longitude_ref),
                rationals(4, (0, 1), (7, 1), (30, 1)),
            ),
        ),
    )


def full_directory() -> Directory:
    """An owner, a program, a serial number and a position."""
    return (
        text(0x131, "Inventoshop 4.1"),
        text(0x13B, OWNER),
        Pointer(0x8769, ((text(0xA431, "INV-0001"),),)),
        gps(),
    )


def picture(width: int = 64, height: int = 48) -> Image.Image:
    return Image.new("RGB", (width, height), (90, 120, 30))


def _saved(image: Image.Image, kind: str) -> bytes:
    out = io.BytesIO()
    image.save(out, kind)
    return out.getvalue()


def segment(marker: int, data: bytes) -> bytes:
    return struct.pack(">BBH", 0xFF, marker, len(data) + 2) + data


def jpeg(*segments: bytes, image: Image.Image | None = None) -> bytes:
    raw = _saved(image or picture(), "JPEG")
    return raw[:2] + b"".join(segments) + raw[2:]


def exif_segment(*chain: Directory) -> bytes:
    return segment(0xE1, b"Exif\0\0" + tiff(*chain))


def chunk(name: bytes, data: bytes) -> bytes:
    return struct.pack(">I", len(data)) + name + data + struct.pack(">I", zlib.crc32(name + data))


def png(*before: bytes, after: bytes = b"") -> bytes:
    """A PNG with chunks before its pixels, and more after them."""
    raw = _saved(picture(), "PNG")
    pixels, end = raw.index(b"IDAT") - 4, raw.index(b"IEND") - 4
    return raw[:pixels] + b"".join(before) + raw[pixels:end] + after + raw[end:]


def webp(*chunks: tuple[bytes, bytes]) -> bytes:
    body = _saved(picture(), "WEBP")[12:]
    for name, data in chunks:
        body += name + struct.pack("<I", len(data)) + data + bytes(len(data) % 2)
    return b"RIFF" + struct.pack("<I", len(body) + 4) + b"WEBP" + body


def page(*tags: Tag | Pointer | Jpeg) -> Directory:
    """A TIFF page of one pixel."""
    return (short(0x100, 1), short(0x101, 1), Tag(0x111, LONG, 1, b"\x08\0\0\0"), *tags)


def xmp(properties: str) -> bytes:
    """XMP around properties written as elements."""
    return f"""<x:xmpmeta xmlns:x="adobe:ns:meta/">
<rdf:RDF xmlns:rdf="http://www.w3.org/1999/02/22-rdf-syntax-ns#">
<rdf:Description rdf:about="" xmlns:dc="http://purl.org/dc/elements/1.1/">{properties}
</rdf:Description></rdf:RDF></x:xmpmeta>""".encode()


def creator(name: str = OWNER) -> bytes:
    return xmp(f"<dc:creator><rdf:Seq><rdf:li>{name}</rdf:li></rdf:Seq></dc:creator>")


def jpeg_strip(data: bytes) -> bytes:
    """A TIFF file of one page, whose one strip is the JPEG stream `data`."""

    def build(offset: int) -> bytes:
        return tiff(
            (
                short(0x100, 64),
                short(0x101, 48),
                short(0x103, 7),
                Tag(0x111, LONG, 1, struct.pack("<I", offset)),
                Tag(0x117, LONG, 1, struct.pack("<I", len(data))),
            )
        )

    return build(len(build(0))) + data


def example_photo() -> bytes:
    """The photo in examples/: a picture of nothing, with metadata as a camera writes it."""
    image = picture(160, 120)
    ImageDraw.Draw(image).ellipse((50, 30, 110, 90), fill=(200, 180, 90))
    exif = exif_segment(
        (
            text(0x10F, "Inventar"),
            text(0x110, "Quornflex 3"),
            text(0x131, "Inventoshop 4.1"),
            text(0x132, "2026:12:24 10:15:00"),
            Pointer(
                0x8769,
                (
                    (
                        rationals(0x829A, (1, 125)),
                        text(0x9003, "2026:12:24 09:41:07"),
                        text(0xA430, OWNER),
                        text(0xA431, "INV-0001"),
                    ),
                ),
            ),
            # In the middle of the North Sea.
            Pointer(
                0x8825,
                (
                    (
                        text(1, "N"),
                        rationals(2, (56, 1), (15, 1), (0, 1)),
                        text(3, "E"),
                        rationals(4, (3, 1), (30, 1), (0, 1)),
                    ),
                ),
            ),
        ),
        (Jpeg(jpeg(image=picture(40, 30))),),
    )
    return jpeg(exif, image=image)


if __name__ == "__main__":
    Path(sys.argv[1]).write_bytes(example_photo())
