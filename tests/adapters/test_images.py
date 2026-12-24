import base64
import errno
import io
import struct
import time
import zlib
from collections.abc import Callable
from pathlib import Path
from typing import Any

import pytest
from image_files import (
    ASCII,
    LONG,
    OWNER,
    SHORT,
    UNDEFINED,
    XMP_NAME,
    Jpeg,
    Pointer,
    Tag,
    chunk,
    creator,
    example_photo,
    exif_segment,
    full_directory,
    gps,
    jpeg,
    page,
    png,
    rationals,
    segment,
    short,
    text,
    tiff,
    webp,
    xmp,
)
from PIL import ExifTags

from exposure_check.adapters.byte_reader import DiskError, mark_disk_errors
from exposure_check.adapters.exif import NEWER_NAMES
from exposure_check.adapters.worker import inspect_file
from exposure_check.core.field_tables import FIELDS
from exposure_check.core.file_read import (
    MAX_RESULT_BYTES,
    Inspection,
    MetadataKind,
    ReadGap,
    encode_result,
    parse_result,
)

NOTHING = Inspection((), ())


def _inspect(raw: bytes) -> Inspection:
    """What the worker would return for these bytes, through its encoding and back."""
    encoded = encode_result(inspect_file(mark_disk_errors(io.BytesIO(raw))))
    assert len(encoded) <= MAX_RESULT_BYTES
    inspection = parse_result(encoded).inspection
    assert inspection is not None
    return inspection


def _shown(inspection: Inspection) -> list[tuple[str, str]]:
    return [(item.field, item.value.shown) for item in inspection.observations]


def _fields(raw: bytes) -> dict[str, str]:
    return dict(_shown(_inspect(raw)))


FULL = tiff(full_directory())


@pytest.mark.parametrize(
    "raw",
    [
        pytest.param(jpeg(exif_segment(full_directory())), id="JPEG"),
        pytest.param(png(chunk(b"eXIf", FULL)), id="PNG"),
        pytest.param(png(after=chunk(b"eXIf", b"Exif\0\0" + FULL)), id="PNG, after the pixels"),
        pytest.param(webp((b"EXIF", FULL)), id="WebP"),
        pytest.param(tiff(page(*full_directory())), id="TIFF"),
        pytest.param(tiff(page(*full_directory()), is_big=True), id="BigTIFF"),
        pytest.param(tiff(page(), page(*full_directory())), id="TIFF, second page"),
        pytest.param(tiff(page(Pointer(0x14A, (page(*full_directory()),)))), id="TIFF, SubIFD"),
    ],
)
def test_exif_is_found_in_every_format(raw: bytes) -> None:
    inspection = _inspect(raw)

    assert inspection.gaps == ()
    assert set(_shown(inspection)) >= {
        ("Software", "Inventoshop 4.1"),
        ("Artist", OWNER),
        ("BodySerialNumber", "INV-0001"),
        ("position", "51.5, -0.125"),
    }


@pytest.mark.parametrize(
    "raw",
    [
        pytest.param(jpeg(segment(0xE1, XMP_NAME + creator())), id="JPEG"),
        pytest.param(png(chunk(b"iTXt", b"XML:com.adobe.xmp\0\0\0\0\0" + creator())), id="PNG"),
        pytest.param(webp((b"XMP ", creator() + b"\0\0")), id="WebP, padded with NULs"),
        pytest.param(tiff(page(Tag(700, 1, len(creator()), creator()))), id="TIFF"),
    ],
)
def test_xmp_is_found_in_every_format(raw: bytes) -> None:
    inspection = _inspect(raw)

    assert ("dc:creator", OWNER) in _shown(inspection)
    assert inspection.gaps == ()


@pytest.mark.parametrize("raw", [jpeg(), png(), webp()], ids=["JPEG", "PNG", "WebP"])
def test_an_image_with_no_metadata_gives_nothing(raw: bytes) -> None:
    assert _inspect(raw) == NOTHING


HEX_EXIF = f"\nexif\n{len(FULL)}\n{FULL.hex()}\n".encode()


@pytest.mark.parametrize(
    "chunks",
    [
        pytest.param(chunk(b"tEXt", b"Author\0" + OWNER.encode()), id="tEXt"),
        pytest.param(chunk(b"zTXt", b"Author\0\0" + zlib.compress(OWNER.encode())), id="zTXt"),
        pytest.param(chunk(b"iTXt", b"Author\0\0\0\0\0" + OWNER.encode()), id="iTXt"),
        pytest.param(
            chunk(b"iTXt", b"Author\0\1\0\0\0" + zlib.compress(OWNER.encode())), id="packed iTXt"
        ),
        pytest.param(
            chunk(b"iTXt", b"Author\0\0\0el\0" + OWNER.encode() + b"\0"), id="translated keyword"
        ),
        pytest.param(chunk(b"tEXt", b"Raw profile type exif\0" + HEX_EXIF), id="ImageMagick"),
    ],
)
def test_png_text_is_read_in_all_its_forms(chunks: bytes) -> None:
    assert OWNER in [value for _, value in _shown(_inspect(png(chunks)))]


LARGE_PAGE = (short(0x100, 4000), short(0x101, 3000))
TILES = (Tag(0x144, LONG, 1, b"\x08\0\0\0"), Tag(0x145, LONG, 1, b"\x08\0\0\0"))
XMP_THUMBNAIL = xmp(
    '<g:image xmlns:g="http://ns.adobe.com/xap/1.0/g/img/">'
    f"{base64.b64encode(jpeg()).decode()}</g:image>"
)


@pytest.mark.parametrize(
    ("raw", "place", "size"),
    [
        (example_photo(), "Thumbnail in EXIF", "40x30"),
        (
            jpeg(segment(0xE0, b"JFIF\0\1\1\0\0\1\0\1\x02\x01" + bytes(6))),
            "Thumbnail in JFIF",
            "2x1",
        ),
        (jpeg(segment(0xE0, b"JFXX\0\x10" + jpeg())), "Thumbnail in JFIF", "64x48"),
        (jpeg(segment(0xE1, XMP_NAME + XMP_THUMBNAIL)), "Thumbnail in XMP", "64x48"),
        (tiff(page(), page()), "Another picture in TIFF", "1x1"),
        (tiff(page(), page(short(0xFE, 1))), "Another picture in TIFF", "1x1"),
        (tiff(page(short(0xFE, 1))), "Another picture in TIFF", "1x1"),
        (tiff(page(), (short(0x112, 1),)), "Another picture in TIFF", ""),
        (tiff(page(Pointer(0x14A, ((*LARGE_PAGE,),)))), "Another picture in TIFF", "4000x3000"),
        (tiff(page(Pointer(0x14A, ((Jpeg(jpeg()),),)))), "Another picture in TIFF", "64x48"),
        (tiff(page(Jpeg(jpeg()))), "Another picture in TIFF", "64x48"),
        (jpeg(exif_segment((), (*LARGE_PAGE, *TILES))), "Thumbnail in EXIF", "4000x3000"),
        (jpeg() + jpeg(), "Picture after the first", "64x48"),
    ],
)
def test_another_picture_in_the_file_is_found_with_its_size(
    raw: bytes, place: str, size: str
) -> None:
    inspection = _inspect(raw)

    assert (place, size) in _shown(inspection)
    assert inspection.gaps == ()


def test_the_metadata_of_a_thumbnail_is_read_too() -> None:
    thumbnail = jpeg(exif_segment((text(0x13B, OWNER),)))

    fields = _fields(jpeg(exif_segment((text(0x131, "Inventoshop"),), (Jpeg(thumbnail),))))

    assert fields["Artist"] == OWNER


def test_nothing_is_lost_that_an_image_library_leaves_out() -> None:
    two_authors = png(
        chunk(b"tEXt", b"Author\0" + OWNER.encode()), chunk(b"tEXt", b"Author\0nobody")
    )
    two_xmp = jpeg(segment(0xE1, XMP_NAME + creator()), segment(0xE1, XMP_NAME + creator("nobody")))
    two_exif = jpeg(exif_segment((text(0x13B, OWNER),)), exif_segment((text(0x13B, "nobody"),)))
    second_photo = jpeg() + bytes(100) + jpeg(exif_segment((text(0x13B, OWNER),)))
    after_pixels = png(after=chunk(b"tEXt", b"Author\0" + OWNER.encode()))

    for raw in (two_authors, two_xmp, two_exif, second_photo, after_pixels):
        inspection = _inspect(raw)
        assert OWNER in [value for _, value in _shown(inspection)]
        assert inspection.gaps == ()


def test_an_image_that_claims_to_be_huge_is_still_read() -> None:
    raw = png(chunk(b"tEXt", b"Author\0" + OWNER.encode()))
    huge = raw[:16] + struct.pack(">II", 60_000, 60_000) + raw[24:]

    assert _fields(huge) == {"Author": OWNER}


GOOD = text(0x10F, "Inventar")


def _one_bad_tag(kind: int, count: int, inline: bytes) -> bytes:
    """A TIFF page with a good tag and then one whose claim is written by hand."""
    return tiff(page(GOOD, Tag(0x13B, kind, count, inline)))


@pytest.mark.parametrize(
    "raw",
    [
        pytest.param(_one_bad_tag(ASCII, 50, b"\xf0\xff\xff\xff"), id="offset past the end"),
        pytest.param(_one_bad_tag(ASCII, 0xFFFFFFFF, b"\x08\0\0\0"), id="length of 4 GiB"),
        pytest.param(_one_bad_tag(99, 4, bytes(4)), id="type that does not exist"),
        pytest.param(tiff(page(GOOD, text(0x10F, "x"))), id="the same tag twice"),
        pytest.param(tiff(page(GOOD, Tag(0x106, SHORT, 2, bytes(4)))), id="too many values"),
        pytest.param(tiff(page(GOOD, Tag(0x8825, ASCII, 4, b"abc\0"))), id="pointer of text"),
        pytest.param(tiff(page(GOOD, Tag(0x8825, LONG, 1, b"\xff\xff\xff\x7f"))), id="to nowhere"),
        pytest.param(tiff(page(GOOD), last_next=0x7FFFFFFF), id="next page past the end"),
        pytest.param(tiff(page(GOOD))[:-4], id="cut before the next page"),
        pytest.param(jpeg(exif_segment((GOOD,)))[:-10], id="JPEG cut in its pixels"),
        pytest.param(jpeg(exif_segment((GOOD,)), segment(0xE1, b"Exif\0\0II")), id="bad EXIF"),
        pytest.param(png(chunk(b"eXIf", tiff((GOOD,))))[:-20], id="PNG cut short"),
        pytest.param(webp((b"EXIF", tiff((GOOD,))))[:-1], id="WebP cut short"),
        pytest.param(
            jpeg(exif_segment((GOOD,)), segment(0xE1, XMP_NAME + b"<a><b></a>")), id="bad XML"
        ),
        pytest.param(
            png(chunk(b"eXIf", tiff((GOOD,))), chunk(b"zTXt", b"Author\0\0not zlib")),
            id="bad compression",
        ),
        pytest.param(
            png(chunk(b"eXIf", tiff((GOOD,))), chunk(b"tEXt", b"no separator")), id="bad text"
        ),
        pytest.param(
            png(chunk(b"eXIf", tiff((GOOD,))))[:-12] + b"\x7f\xff\xff\xfftEXtAuthor\0x",
            id="PNG chunk that claims 2 GiB",
        ),
    ],
)
def test_damage_is_reported_and_keeps_what_was_found(raw: bytes) -> None:
    inspection = _inspect(raw)

    assert ReadGap.DAMAGED in inspection.gaps
    assert ("Make", "Inventar") in _shown(inspection)


def test_directories_that_lead_in_a_circle_end() -> None:
    raw = tiff(page(GOOD), page())
    # The first page follows the last one.
    first = struct.unpack_from("<I", raw, 4)[0]
    second = struct.unpack_from("<I", raw, first + 2 + 12 * 4)[0]
    looped = bytearray(raw)
    struct.pack_into("<I", looped, second + 2 + 12 * 3, first)

    inspection = _inspect(bytes(looped))

    assert inspection.gaps == (ReadGap.DAMAGED,)
    assert ("Make", "Inventar") in _shown(inspection)


@pytest.mark.parametrize(
    ("raw", "gap"),
    [
        (jpeg(segment(0xEB, b"JP\0\1\0\0\0\1\0\0\0\x20jumb")), ReadGap.CONTENT_CREDENTIALS),
        (png(chunk(b"caBX", b"x")), ReadGap.CONTENT_CREDENTIALS),
        (webp((b"C2PA", b"x")), ReadGap.CONTENT_CREDENTIALS),
        (tiff(page(Tag(52545, UNDEFINED, 5, b"12345"))), ReadGap.CONTENT_CREDENTIALS),
        (
            jpeg(
                segment(
                    0xE1,
                    XMP_NAME
                    + xmp(
                        '<t:provenance xmlns:t="http://purl.org/dc/terms/">'
                        "https://example.org/x</t:provenance>"
                    ),
                )
            ),
            ReadGap.CONTENT_CREDENTIALS,
        ),
        (jpeg(segment(0xED, b"Photoshop 3.0\0" + b"8BIM")), ReadGap.PHOTOSHOP_DATA),
        (tiff(page(Tag(33723, UNDEFINED, 5, b"12345"))), ReadGap.PHOTOSHOP_DATA),
        (tiff(page(Tag(34377, UNDEFINED, 5, b"12345"))), ReadGap.PHOTOSHOP_DATA),
        (png(chunk(b"tEXt", b"Raw profile type iptc\0\niptc\n1\n00")), ReadGap.PHOTOSHOP_DATA),
        (jpeg(segment(0xE2, b"ICC_PROFILE\0\1\1")), ReadGap.COLOUR_PROFILE),
        (png(chunk(b"iCCP", b"x")), ReadGap.COLOUR_PROFILE),
        (webp((b"ICCP", b"x")), ReadGap.COLOUR_PROFILE),
        (tiff(page(Tag(34675, UNDEFINED, 5, b"12345"))), ReadGap.COLOUR_PROFILE),
        (jpeg(segment(0xE1, b"http://ns.adobe.com/xmp/extension/\0")), ReadGap.SPLIT_XMP),
        (
            jpeg(exif_segment((Pointer(0x8769, ((Tag(0x927C, UNDEFINED, 5, b"12345"),),)),))),
            ReadGap.MAKER_NOTES,
        ),
        (jpeg() + b"Zebedee", ReadGap.DATA_AFTER_END),
        (png() + b"Zebedee", ReadGap.DATA_AFTER_END),
        (webp() + b"Zebedee", ReadGap.DATA_AFTER_END),
        (jpeg() * 101, ReadGap.TOO_MANY_PICTURES),
        (tiff(*[page()] * 101), ReadGap.TOO_MANY_PICTURES),
    ],
)
def test_a_part_that_is_recognised_but_not_read_is_named(raw: bytes, gap: ReadGap) -> None:
    assert _inspect(raw).gaps == (gap,)


@pytest.mark.parametrize(
    ("raw", "name"),
    [
        (jpeg(segment(0xE7, b"x")), "APP7"),
        (jpeg(segment(0xE1, b"http://example.org/\0")), "APP1"),
        (jpeg(segment(0xEE, b"Adobe" + bytes(7) + OWNER.encode())), "APP14"),
        (png(chunk(b"vpAg", b"x")), "vpAg"),
        (png(chunk(b"gAMA", OWNER.encode())), "gAMA"),
        (webp((b"ABCD", b"x")), "ABCD"),
    ],
)
def test_a_block_we_do_not_know_is_handed_on_without_its_content(raw: bytes, name: str) -> None:
    assert _shown(_inspect(raw)) == [(name, "")]


def test_texts_are_decoded_as_they_were_written() -> None:
    exif = Pointer(
        0x8769,
        (
            (
                Tag(0x9286, UNDEFINED, 24, b"UNICODE\0" + "Pelling!".encode("utf-16-be")),
                Tag(0xA430, ASCII, 7, "Zoë Q".encode() + b"\0"),
                Tag(0xA437, 129, 6, "Zoë Q".encode()),
                Tag(0xA431, SHORT, 1, b"\x2a\0"),
            ),
        ),
    )
    author = "Zebedee Quorn\0".encode("utf-16-le")
    latin = Tag(0x10E, ASCII, 5, "Zoë!".encode("latin-1") + b"\0")

    fields = _fields(tiff(page(latin, Tag(0x9C9D, 1, len(author), author), exif)))

    assert fields["UserComment"] == "Pelling!"
    assert fields["CameraOwnerName"] == "Zoë Q"
    assert fields["Photographer"] == "Zoë Q"
    # A number where the format asks for a text.
    assert fields["BodySerialNumber"] == "42"
    assert fields["XPAuthor"] == OWNER
    assert fields["ImageDescription"] == "Zoë!"


@pytest.mark.parametrize(
    "directory",
    [
        pytest.param(gps(latitude_ref="X"), id="a direction that does not exist"),
        pytest.param(Pointer(0x8825, ((rationals(2, (51, 1), (30, 1), (0, 1)),),)), id="a half"),
        pytest.param(
            Pointer(
                0x8825,
                (
                    (
                        text(1, "N"),
                        rationals(2, (51, 1), (30, 0), (0, 1)),
                        text(3, "W"),
                        rationals(4, (0, 1), (7, 1), (30, 1)),
                    ),
                ),
            ),
            id="a zero denominator",
        ),
        pytest.param(
            Pointer(
                0x8825,
                (
                    (
                        text(1, "N"),
                        rationals(2, (91, 1), (0, 1), (0, 1)),
                        text(3, "W"),
                        rationals(4, (0, 1), (7, 1), (30, 1)),
                    ),
                ),
            ),
            id="past the pole",
        ),
    ],
)
def test_a_position_that_cannot_be_worked_out_is_shown_in_its_parts(directory: Pointer) -> None:
    fields = _fields(tiff(page(directory)))

    assert "position" not in fields
    assert "GPSLatitude" in fields


STRUCTURED = """
<dc:title xml:lang="el" xmlns:q="http://example.org/q/"><rdf:Alt><rdf:li xml:lang="x-default">
<rdf:Description><rdf:value>qualified</rdf:value><q:by>nested</q:by></rdf:Description>
</rdf:li></rdf:Alt></dc:title>
<m:History xmlns:m="http://ns.adobe.com/xap/1.0/mm/"><rdf:Seq>
<rdf:li xmlns:e="http://ns.adobe.com/xap/1.0/sType/ResourceEvent#" e:action="saved"/>
</rdf:Seq></m:History>
<dc:source rdf:resource="linked"/>
<!-- hidden -->
"""


def test_every_part_of_xmp_comes_out_under_the_name_of_its_property() -> None:
    found = _shown(_inspect(png(chunk(b"iTXt", b"XML:com.adobe.xmp\0\0\0\0\0" + xmp(STRUCTURED)))))

    assert sorted(item for item in found if item[1]) == [
        ("comment", "hidden"),
        ("dc:source", "linked"),
        ("dc:title", "qualified"),
        ("stEvt:action", "saved"),
        ("xml:lang", "el"),
        ("{http://example.org/q/}by", "nested"),
    ]


ENTITIES = b'<!DOCTYPE a [<!ENTITY x "Zebedee"><!ENTITY y "&x;&x;">]><a>&y;</a>'


@pytest.mark.parametrize(
    ("raw", "gap"),
    [
        pytest.param(
            lambda: png(chunk(b"zTXt", b"Author\0\0" + zlib.compress(bytes(50_000_000)))),
            ReadGap.TOO_LARGE_PART,
            id="zTXt",
        ),
        pytest.param(
            lambda: png(chunk(b"iTXt", b"Author\0\1\0\0\0" + zlib.compress(b"a" * 50_000_000))),
            ReadGap.TOO_LARGE_PART,
            id="iTXt",
        ),
        pytest.param(
            lambda: png(*[chunk(b"zTXt", b"Author\0\0" + zlib.compress(b"a" * 1_000_000))] * 20),
            ReadGap.TOO_LARGE_PART,
            id="many texts",
        ),
        pytest.param(lambda: webp((b"XMP ", ENTITIES)), ReadGap.REFUSED_XMP, id="entities"),
        pytest.param(
            lambda: webp((b"XMP ", b"<a>" * 1_000_000)), ReadGap.DAMAGED, id="deep XML, open"
        ),
        pytest.param(
            lambda: webp((b"XMP ", b"<a>" + b"<b/>" * 2_000_000 + b"</a>")),
            ReadGap.TOO_LARGE_PART,
            id="large XML",
        ),
        pytest.param(
            lambda: tiff(page(*[text(0x5000 + n, f"{n:0300}") for n in range(8_000)])),
            ReadGap.TOO_MUCH_METADATA,
            id="flood of values",
        ),
        pytest.param(
            lambda: tiff(
                page(*[Tag(n, SHORT, 1, bytes(4)) for n in range(50_000)]),
                page(*[Tag(n, SHORT, 1, bytes(4)) for n in range(50_000)]),
            ),
            ReadGap.TOO_MUCH_METADATA,
            id="flood of tags",
        ),
    ],
)
def test_a_file_made_to_exhaust_the_reader_is_stopped_early(
    raw: Callable[[], bytes], gap: ReadGap
) -> None:
    data = raw()
    started = time.monotonic()

    inspection = _inspect(data)

    assert gap in inspection.gaps
    # Seconds, where the worker has a minute.
    assert time.monotonic() - started < 10


def test_deep_xml_is_read_to_the_bottom() -> None:
    deep = b"<a>" * 100_000 + b"Zebedee" + b"</a>" * 100_000

    assert ("a", "Zebedee") in _shown(_inspect(webp((b"XMP ", deep))))


def test_a_flood_does_not_hide_what_came_before_it() -> None:
    flood = [chunk(b"tEXt", f"k{number}\0".encode() + b"\1" * 300) for number in range(2_000)]

    inspection = _inspect(png(chunk(b"tEXt", b"Author\0" + OWNER.encode()), *flood))

    assert _shown(inspection)[0] == ("Author", OWNER)
    assert inspection.gaps == (ReadGap.TOO_MUCH_METADATA,)


def test_a_long_value_is_cut_and_a_field_without_a_name_gets_one() -> None:
    (author, nameless) = _inspect(
        png(chunk(b"tEXt", b"Author\0" + b"Z" * 5_000), chunk(b"tEXt", b"\0x"))
    ).observations

    assert (author.value.shown, author.value.length) == ("Z" * 300, 5_000)
    assert nameless.field == "(no name)"


class _FailingDisk(io.BytesIO):
    """Fails on every read past a place in the file."""

    def __init__(self, raw: bytes, works_up_to: int) -> None:
        super().__init__(raw)
        self._works_up_to = works_up_to

    def read(self, size: int | None = -1, /) -> bytes:
        if self.tell() >= self._works_up_to:
            raise OSError(errno.EIO, OWNER)
        return super().read(size)


def test_a_disk_that_fails_is_not_taken_for_a_damaged_file() -> None:
    # The value is far from its directory, so that Pillow is what reads it.
    far = text(0x10E, "a" * 40_000)
    raw = tiff(page(far, text(0x13B, OWNER)))
    entry = raw.index(struct.pack("<HH", 0x10E, ASCII))
    moved = bytearray(raw + bytes(100_000) + b"b" * 40_000)
    struct.pack_into("<I", moved, entry + 8, len(raw) + 100_000)

    with pytest.raises(DiskError):
        inspect_file(mark_disk_errors(_FailingDisk(bytes(moved), len(raw) + 90_000)))


def test_every_exif_name_in_the_table_is_one_the_inspector_can_give() -> None:
    enums: tuple[Any, ...] = (ExifTags.Base, ExifTags.GPS, ExifTags.Interop)
    known = {member.name for names in enums for member in names} | set(NEWER_NAMES.values())

    assert set(FIELDS[MetadataKind.EXIF]) <= known


def test_the_photo_in_examples_is_what_its_readme_says_makes_it() -> None:
    photo = Path(__file__).parents[2] / "examples" / "photo.jpg"

    assert photo.read_bytes() == example_photo()
