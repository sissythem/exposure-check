"""What a file can hold where nobody looks, and the limits that keep the reader alive.

`test_images.py` holds the ordinary fields of each format.
"""

import io
import struct

import pytest
from image_files import (
    ASCII,
    LONG,
    OWNER,
    SHORT,
    UNDEFINED,
    Jpeg,
    Pointer,
    Tag,
    chunk,
    creator,
    exif_segment,
    jpeg,
    jpeg_strip,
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

from exposure_check.adapters import worker
from exposure_check.adapters.byte_reader import mark_disk_errors
from exposure_check.core.file_read import (
    FileRead,
    Inspection,
    ReadGap,
    Value,
    encode_result,
    parse_result,
)
from exposure_check.core.report import FileReport, report_file

HIDDEN = OWNER.encode()


def _read(raw: bytes) -> FileRead:
    return parse_result(encode_result(worker.inspect_file(mark_disk_errors(io.BytesIO(raw)))))


def _inspect(raw: bytes) -> Inspection:
    inspection = _read(raw).inspection
    assert inspection is not None
    return inspection


def _report(raw: bytes) -> FileReport:
    return report_file("image", _read(raw), is_scan=False)


def _shown(raw: bytes) -> list[tuple[str, str]]:
    return [(item.field, item.value.shown) for item in _inspect(raw).observations]


def _unknown(raw: bytes) -> list[str]:
    unknown = _report(raw).unknown_fields
    return [] if unknown is None else [name.field for name in unknown.names]


def _exif_tag(*tags: Tag) -> bytes:
    return jpeg(exif_segment((Pointer(0x8769, (tags,)),)))


# --- Segments about the pixels ---


@pytest.mark.parametrize(
    ("marker", "name"),
    [
        (0xC1, "SOF1"),
        (0xC4, "DHT"),
        (0xCC, "DAC"),
        (0xDB, "DQT"),
        (0xDC, "DNL"),
        (0xDD, "DRI"),
        (0xDE, "DHP"),
        (0xDF, "EXP"),
    ],
)
def test_a_segment_about_the_pixels_with_more_in_it_is_named(marker: int, name: str) -> None:
    assert _unknown(jpeg(segment(marker, HIDDEN * 20))) == [name]


@pytest.mark.parametrize(
    "raw",
    [
        pytest.param(segment(0xDB, b"\0" + bytes(64) + b"\x11" + bytes(128)), id="two tables"),
        pytest.param(segment(0xC4, b"\0" + b"\1" + bytes(15) + b"\5"), id="Huffman table"),
        pytest.param(segment(0xDD, b"\0\x08"), id="restart interval"),
    ],
)
def test_a_segment_about_the_pixels_of_the_right_shape_is_harmless(raw: bytes) -> None:
    assert _unknown(jpeg(raw)) == []


def test_a_table_that_comes_twice_in_one_segment_is_named() -> None:
    assert _unknown(jpeg(segment(0xDB, (b"\0" + b"Z" * 64) * 2))) == ["DQT"]


def test_a_scan_header_with_more_in_it_is_named() -> None:
    raw = jpeg()
    start = raw.index(b"\xff\xda")
    length = int.from_bytes(raw[start + 2 : start + 4])
    longer = segment(0xDA, raw[start + 4 : start + 2 + length] + HIDDEN)

    assert _unknown(raw[:start] + longer + raw[start + 2 + length :]) == ["SOS"]


PLAIN_MPF = b"MPF\0" + tiff((Tag(0xB000, UNDEFINED, 4, b"0100"),))


@pytest.mark.parametrize(
    ("data", "names"),
    [
        pytest.param(PLAIN_MPF, [], id="plain"),
        pytest.param(PLAIN_MPF + bytes(20), [], id="padded"),
        pytest.param(PLAIN_MPF + HIDDEN, ["APP2"], id="more after it"),
        pytest.param(b"MPF\0" + tiff((text(0xB003, OWNER),)), ["APP2"], id="another tag"),
    ],
)
def test_a_list_of_pictures_is_harmless_only_when_it_holds_nothing_else(
    data: bytes, names: list[str]
) -> None:
    assert _unknown(jpeg(segment(0xE2, data))) == names


@pytest.mark.parametrize(
    ("raw", "name"),
    [
        (jpeg(segment(0xE0, b"JFIF\0\1\1\0\0\1\0\1\0\0" + HIDDEN)), "APP0"),
        (jpeg(segment(0xE0, b"JFXX\0\x13\1\1abc" + HIDDEN)), "APP0"),
        (webp((b"VP8X", bytes(10) + HIDDEN)), "VP8X"),
        (webp((b"ANIM", bytes(6) + HIDDEN)), "ANIM"),
    ],
)
def test_a_plain_block_with_more_in_it_is_named(raw: bytes, name: str) -> None:
    assert _unknown(raw) == [name]


# --- Directories ---


def _chained(pointer: int, first: tuple[Tag, ...]) -> bytes:
    """EXIF whose sub-directory is followed by another, which no format has a use for."""
    head = 8
    second = head + 2 + 12 * len(first) + 4
    top = second + 2 + 12 + 4
    out = b"II*\0" + struct.pack("<I", top)
    out += struct.pack("<H", len(first))
    out += b"".join(struct.pack("<HHI4s", tag.tag, tag.type, tag.count, tag.data) for tag in first)
    out += struct.pack("<I", second)
    out += struct.pack("<HHHI4sI", 1, 0x001D if pointer == 0x8825 else 0x9291, ASCII, 4, b"2026", 0)
    return out + struct.pack("<HHHIII", 1, pointer, LONG, 1, head, 0)


@pytest.mark.parametrize(
    ("pointer", "field"), [(0x8769, "SubsecTimeOriginal"), (0x8825, "GPSDateStamp")]
)
def test_a_directory_after_one_of_exif_or_gps_is_read(pointer: int, field: str) -> None:
    raw = jpeg(segment(0xE1, b"Exif\0\0" + _chained(pointer, (Tag(0x1E, SHORT, 1, bytes(4)),))))

    assert (field, "2026") in _shown(raw)


def test_a_value_where_the_next_directory_would_be_named_is_not_an_offset() -> None:
    # Some programs leave the offset out after EXIF, and the first value starts there.
    value = OWNER.encode() + b"\0"
    out = b"II*\0" + struct.pack("<I", 8) + struct.pack("<HHHIII", 1, 0x8769, LONG, 1, 26, 0)
    out += struct.pack("<HHHII", 1, 0xA430, ASCII, len(value), 40) + value

    inspection = _inspect(jpeg(segment(0xE1, b"Exif\0\0" + out)))

    assert inspection.gaps == ()
    assert OWNER in [item.value.shown for item in inspection.observations]


def test_a_thumbnail_without_a_length_is_found_and_damaged() -> None:
    inspection = _inspect(jpeg(exif_segment((), (Tag(0x201, LONG, 1, b"\x08\0\0\0"),))))

    assert [item.field for item in inspection.observations][-1] == "Thumbnail in EXIF"
    assert ReadGap.DAMAGED in inspection.gaps


COMMENTED = jpeg(segment(0xFE, HIDDEN))


def test_the_jpeg_tables_of_a_tiff_are_read_as_the_jpeg_they_are() -> None:
    raw = tiff(page(Tag(0x15B, UNDEFINED, len(COMMENTED), COMMENTED)))

    assert ("comment", OWNER) in _shown(raw)


def test_metadata_inside_a_jpeg_strip_is_read_and_the_strip_is_no_other_picture() -> None:
    shown = _shown(jpeg_strip(COMMENTED))

    assert ("comment", OWNER) in shown
    assert "Another picture in TIFF" not in dict(shown)


def test_a_page_stored_the_old_way_as_jpeg_is_no_other_picture() -> None:
    raw = tiff((short(0x103, 6), Jpeg(COMMENTED)))

    assert ("comment", OWNER) in _shown(raw)
    assert "Another picture in TIFF" not in dict(_shown(raw))


# --- Data nothing points to ---

ORPHAN = tiff((short(0x112, 1),)) + HIDDEN


@pytest.mark.parametrize(
    "raw",
    [
        jpeg(segment(0xE1, b"Exif\0\0" + ORPHAN)),
        png(chunk(b"eXIf", ORPHAN)),
        webp((b"EXIF", ORPHAN)),
    ],
    ids=["JPEG", "PNG", "WebP"],
)
def test_data_in_exif_that_no_field_points_to_is_reported(raw: bytes) -> None:
    assert _inspect(raw).gaps == (ReadGap.UNUSED_DATA,)


@pytest.mark.parametrize(
    "tail", [pytest.param(bytes(500), id="padding"), pytest.param(b"\x05.u\xf9", id="Paint.NET")]
)
def test_what_ordinary_programs_leave_in_exif_is_not_reported(tail: bytes) -> None:
    raw = tiff((short(0x112, 1),), (Jpeg(jpeg()),)) + tail

    assert _inspect(png(chunk(b"eXIf", raw))).gaps == ()


# --- Values ---


@pytest.mark.parametrize(
    ("tag", "shown"),
    [
        (Tag(0xA431, 12, 1, struct.pack("<d", 1234567890123.0)), "1234567890123"),
        (Tag(0xA431, LONG, 1, struct.pack("<I", 4294967295)), "4294967295"),
        (rationals(0xA431, (4294967295, 1000)), "4294967.295"),
        (rationals(0xA431, (1, 3)), "0.3333333333333333"),
        (rationals(0xA431, (1, 0)), "nan"),
    ],
)
def test_a_number_keeps_its_digits(tag: Tag, shown: str) -> None:
    assert ("BodySerialNumber", shown) in _shown(_exif_tag(tag))


def test_the_largest_whole_number_a_file_can_hold_is_exact() -> None:
    raw = tiff(page(Tag(0xC62F, 16, 1, struct.pack("<Q", 2**64 - 1))), is_big=True)

    assert ("CameraSerialNumber", "18446744073709551615") in _shown(raw)


def test_a_list_of_more_than_twenty_numbers_is_given_by_its_length() -> None:
    observations: dict[int, Value] = {}
    for count in (20, 21):
        raw = _exif_tag(Tag(0xA431, SHORT, count, b"\1\0" * count))
        observations[count] = _inspect(raw).observations[0].value

    assert observations[20].shown == ", ".join("1" * 20)
    assert (observations[21].shown, observations[21].length) == ("", 42)


# --- Texts ---


def test_the_language_of_a_png_text_is_found() -> None:
    raw = png(chunk(b"iTXt", b"Title\0\0\0el-GR\0\0hello"))

    assert ("iTXt/language", "el-GR") in _shown(raw)


def test_a_name_without_a_value_is_named() -> None:
    assert _unknown(png(chunk(b"tEXt", HIDDEN + b"\0"))) == [OWNER]


def test_a_raw_profile_that_is_not_as_long_as_it_says_is_damaged() -> None:
    data = tiff((text(0x13B, OWNER),))
    raw = png(
        chunk(b"tEXt", f"Raw profile type exif\0\nexif\n{len(data) + 1}\n{data.hex()}".encode())
    )

    assert _inspect(raw).gaps == (ReadGap.DAMAGED,)
    assert ("Artist", OWNER) in _shown(raw)


def _xmp_unknown(properties: str) -> list[str]:
    return _unknown(webp((b"XMP ", xmp(properties))))


def test_an_empty_property_is_named_only_when_we_do_not_know_it() -> None:
    assert _xmp_unknown('<q:Quorn xmlns:q="http://example.org/q/"/>') == [
        "{http://example.org/q/}Quorn"
    ]
    # A structure of ours, with a field in it.
    assert (
        _xmp_unknown(
            '<m:Regions xmlns:m="http://www.metadataworkinggroup.com/schemas/regions/">'
            "<rdf:Description><m:Name>Zebedee</m:Name></rdf:Description></m:Regions><dc:title/>"
        )
        == []
    )


def test_a_structure_of_a_name_we_do_not_know_is_named_with_what_is_in_it() -> None:
    look = (
        '<c:Quorn xmlns:c="http://ns.adobe.com/camera-raw-settings/1.0/">'
        "<rdf:Description><c:Author>Zebedee</c:Author></rdf:Description></c:Quorn>"
    )

    assert sorted(_xmp_unknown(look)) == ["crs:Author", "crs:Quorn"]


@pytest.mark.parametrize("encoding", ["utf-16", "utf-16-le", "utf-16-be"])
@pytest.mark.parametrize("padding", [b"", bytes(4)], ids=["bare", "padded"])
def test_xmp_in_utf16_is_read_and_not_damaged(encoding: str, padding: bytes) -> None:
    raw = webp((b"XMP ", creator().decode().encode(encoding) + padding))

    assert _inspect(raw).gaps == ()
    assert ("dc:creator", OWNER) in _shown(raw)


def _marked(begin: str, end: str) -> list[str]:
    return _unknown(webp((b"XMP ", f"<?xpacket {begin}?>".encode() + xmp("") + end.encode())))


def test_the_marker_around_xmp_is_named_only_when_it_holds_more() -> None:
    begin = 'begin="\ufeff" id="W5M0MpCehiHzreSzNTczkc9d"'

    assert _marked(begin, '<?xpacket end="w"?>') == []
    assert _marked(f'{begin} by="Zebedee"', "") == ["instruction"]
    assert _marked(begin, "<?Quorn x?>") == ["instruction"]


def test_the_type_of_a_value_in_xmp_is_shown() -> None:
    raw = webp(
        (b"XMP ", xmp('<dc:format rdf:datatype="http://quorn.example/">image/png</dc:format>'))
    )

    assert ("rdf:datatype", "http://quorn.example/") in _shown(raw)


@pytest.mark.parametrize(
    "document_type", ["<!DOCTYPE a>", '<!DOCTYPE a SYSTEM "file:///nowhere">', "<!DOCTYPE a []>"]
)
def test_a_document_type_is_refused_even_without_entities(document_type: str) -> None:
    raw = webp((b"XMP ", document_type.encode() + b"<a>Zebedee</a>"))

    assert _inspect(raw).gaps == (ReadGap.REFUSED_XMP,)


def test_a_namespace_with_a_long_address_ends_the_reading_and_keeps_what_came_before() -> None:
    raw = webp((b"XMP ", xmp(f'<dc:creator>{OWNER}</dc:creator><q:a xmlns:q="{"z" * 301}"/>')))

    assert _inspect(raw).gaps == (ReadGap.TOO_LARGE_PART,)
    assert ("dc:creator", OWNER) in _shown(raw)


def test_a_webp_without_a_picture_is_damaged() -> None:
    assert _inspect(b"RIFF\4\0\0\0WEBP").gaps == (ReadGap.DAMAGED,)
