"""A ZIP must account for every byte, and say where its records disagree."""

import struct
import zipfile
import zlib
from collections.abc import Mapping
from dataclasses import replace
from io import BytesIO
from typing import Any

import pytest
from inspecting import found, gaps, is_clean, read, unknown
from office_files import (
    A_DATE,
    A_TIME,
    OPEN_XML,
    OWNER,
    SHEET,
    WORKBOOK,
    Entry,
    deflated,
    descriptor,
    excel,
    with_core,
    xml,
    zip_file,
)

from exposure_check.adapters import zip_reader, zip_records
from exposure_check.core.file_read import MetadataKind, ReadGap
from exposure_check.core.file_type import FileType

NAME = OWNER.encode()
CREATOR = f"<dc:creator>{OWNER}</dc:creator>"
CORE = "docProps/core.xml"


def _entries(**changes: Any) -> list[Entry]:
    """The entries of a workbook with one property. The changes are to the entry that holds it."""
    return [
        replace(entry, **changes) if entry.name == CORE else entry
        for entry in with_core(excel(), CREATOR).entries()
    ]


def _core_data() -> bytes:
    return next(entry.data for entry in _entries() if entry.name == CORE)


def _extra(kind: int, data: bytes) -> bytes:
    return struct.pack("<2H", kind, len(data)) + data


PLAIN = zip_file(*excel().entries())


def test_a_plain_workbook_has_nothing_to_report() -> None:
    assert read(PLAIN).file_type is FileType.EXCEL
    assert is_clean(PLAIN)


def test_a_file_that_a_common_program_zips_reads_the_same() -> None:
    raw = BytesIO()
    with zipfile.ZipFile(raw, "w", zipfile.ZIP_DEFLATED) as archive:
        for entry in excel().entries():
            archive.writestr(zipfile.ZipInfo(str(entry.name)), entry.data)

    assert is_clean(raw.getvalue())


# --- Bytes that belong to no part ---


@pytest.mark.parametrize(
    "raw",
    [
        pytest.param(zip_file(*excel().entries(), front=b"PK\3\4" + NAME), id="at the start"),
        pytest.param(b"PK\3\4" + NAME + PLAIN, id="at the start, with offsets as they were"),
        pytest.param(zip_file(*_entries(after=NAME)), id="between two parts"),
        pytest.param(zip_file(*excel().entries(), before_directory=NAME), id="after the parts"),
        pytest.param(zip_file(*excel().entries(), after_directory=NAME), id="after the list"),
        pytest.param(PLAIN + NAME, id="at the end"),
        pytest.param(zip_file(*excel().entries(), has_64=True) + NAME, id="at the end of a ZIP64"),
        pytest.param(
            zip_file(*_entries(raw=deflated(_core_data()) + NAME)), id="after compressed data"
        ),
        pytest.param(
            zip_file(*_entries(raw=deflated(_core_data()) + b"\0" * 200_000)),
            id="long, after compressed data",
        ),
    ],
)
def test_bytes_that_belong_to_no_part_are_a_gap_and_the_file_is_still_read(raw: bytes) -> None:
    assert read(raw).file_type is FileType.EXCEL
    assert gaps(raw) == {ReadGap.UNLISTED_DATA}


def test_a_whole_file_in_front_of_another_is_a_gap() -> None:
    first = zip_file(*with_core(excel(), CREATOR).entries())

    assert gaps(zip_file(*excel().entries(), front=first)) == {ReadGap.UNLISTED_DATA}


def test_a_false_end_record_in_the_comment_never_gives_a_clean_file() -> None:
    false_end = struct.pack("<4s4H2LH", b"PK\5\6", 0, 0, 0, 0, 0, 0, 0)
    entries = with_core(excel(), CREATOR).entries()
    # The comment of the real record holds a whole directory of another file.
    decoy = zip_file(*excel().entries(), front=zip_file(*entries, comment=b""))

    assert read(zip_file(*entries, comment=false_end)).inspection is None
    assert ReadGap.UNLISTED_DATA in gaps(decoy)


def test_an_end_record_is_the_last_one_whose_comment_runs_to_the_end() -> None:
    comment = b"PK\5\6" + b" and thirty more bytes of a comment"

    raw = zip_file(*excel().entries(), comment=comment)

    assert read(raw).file_type is FileType.EXCEL
    assert gaps(raw) == set()
    assert len(found(raw)["free_text"]) == 1


def test_an_end_record_in_the_comment_with_bytes_after_it_is_part_of_the_comment() -> None:
    false_end = struct.pack("<4s4H2LH", b"PK\5\6", 0, 0, 0, 0, 0, 0, 0)

    raw = zip_file(*excel().entries(), comment=false_end + NAME)

    assert read(raw).file_type is FileType.EXCEL
    assert gaps(raw) == set()


def test_bytes_after_data_that_ends_with_a_step_are_a_gap() -> None:
    length = 65_536 - 10 - len(_long_property(0))
    data = _long_property(length)
    # Not compressed at all, so that its length is known: two blocks, each with a head
    # of five bytes.
    packer = zlib.compressobj(0, wbits=-zlib.MAX_WBITS)
    raw = packer.compress(data) + packer.flush()

    assert len(raw) == 65_536
    assert gaps(zip_file(*_entries(data=data, raw=raw))) == set()
    assert gaps(zip_file(*_entries(data=data, raw=raw + NAME))) == {ReadGap.UNLISTED_DATA}


# --- Records that disagree ---


@pytest.mark.parametrize("signature", [b"PK\1\2", b"PK\3\4"], ids=["in the list", "at the part"])
def test_a_record_that_does_not_start_as_it_should_is_a_gap(signature: bytes) -> None:
    raw = bytearray(PLAIN)
    raw[PLAIN.rfind(signature) + 2] ^= 0x40

    assert ReadGap.DAMAGED in gaps(bytes(raw))


def test_a_comment_that_is_shorter_than_it_says_is_a_gap() -> None:
    assert gaps(PLAIN[:-2] + b"\5\0") == {ReadGap.DAMAGED}


def test_a_list_that_runs_into_the_end_record_is_a_gap() -> None:
    raw = bytearray(PLAIN)
    last = PLAIN.rfind(b"PK\1\2")
    # The comment of the last entry takes the first four bytes of what follows.
    raw[last + 32] = 4

    assert gaps(bytes(raw)) == {ReadGap.PARTS_DISAGREE}


def test_a_list_that_starts_before_the_place_it_gives_is_damage() -> None:
    start = PLAIN.find(b"PK\1\2")

    assert gaps(zip_file(*excel().entries(), end={"offset": start + 7})) == {ReadGap.DAMAGED}


@pytest.mark.parametrize(
    "local",
    [
        {"name": b"docProps/cord.xml"},
        {"flags": 0x800},
        {"flags": 0x8},
        {"method": 0},
        {"crc": 0},
        {"packed_size": 0},
        {"size": 1},
        {"flags": 0x808, "crc": 1},
    ],
    ids=str,
)
def test_a_part_whose_header_differs_from_the_list_is_a_gap_and_is_read(
    local: Mapping[str, int | bytes],
) -> None:
    raw = zip_file(*_entries(local=local))

    assert gaps(raw) == {ReadGap.PARTS_DISAGREE}
    assert found(raw)["person"] == [("dc:creator", OWNER)]


def test_how_hard_a_program_compressed_does_not_matter() -> None:
    assert gaps(zip_file(*_entries(local={"flags": 0x6}))) == set()


def _count(number: int) -> dict[str, int]:
    return {"count_here": number, "count": number}


@pytest.mark.parametrize(
    "end",
    [{"disk": 1}, {"first_disk": 1}, {"count_here": 4}, _count(4), _count(90)],
    ids=str,
)
def test_an_end_record_that_does_not_fit_the_list_is_a_gap(end: Mapping[str, int]) -> None:
    assert gaps(zip_file(*excel().entries(), end=end)) == {ReadGap.PARTS_DISAGREE}


def test_a_part_on_another_disk_is_a_gap() -> None:
    assert gaps(zip_file(*_entries(listed={"disk": 1}))) == {ReadGap.PARTS_DISAGREE}


@pytest.mark.parametrize("change", [-1000, -60, -1, 1, 1000])
def test_a_list_with_another_length_than_it_says_never_gives_a_clean_file(change: int) -> None:
    length = PLAIN.rfind(b"PK\5\6") - PLAIN.find(b"PK\1\2")

    assert is_clean(zip_file(*excel().entries(), end={"size": length}))
    assert not is_clean(zip_file(*excel().entries(), end={"size": max(length + change, 0)}))


def test_the_number_of_a_disk_can_be_in_the_zip64_field() -> None:
    def with_disk(number: int) -> bytes:
        extra = _extra(1, struct.pack("<L", number))
        return zip_file(*_entries(listed={"disk": 0xFFFF, "extra": extra}))

    assert gaps(with_disk(0)) == set()
    assert unknown(with_disk(0)) == []
    assert gaps(with_disk(1)) == {ReadGap.PARTS_DISAGREE}


def test_two_parts_that_share_bytes_are_a_gap() -> None:
    first, *rest = excel().entries()
    inner = Entry("xl/theme/theme1.xml", b"<a/>")
    outer = Entry("xl/theme/theme2.xml", zip_file(inner), is_packed=False)
    position = zip_file(outer).index(b"PK\3\4", 4)
    # Its header is right, and so is the list, but it lies inside the first part.
    inside = replace(inner, listed={"offset": position})

    assert ReadGap.PARTS_DISAGREE in gaps(zip_file(outer, first, *rest, inside))
    assert ReadGap.PARTS_DISAGREE not in gaps(zip_file(outer, first, *rest, inner))


def test_a_stored_part_with_two_sizes_is_a_gap() -> None:
    # Content is not unpacked, so its sizes are all there is to go by.
    styles = "xl/styles.xml"
    package = excel().add(styles, b"<a/>", by=f"{OPEN_XML}styles", source=WORKBOOK)
    entries = [
        replace(entry, is_packed=False, **_same(size=3)) if entry.name == styles else entry
        for entry in package.entries()
    ]

    assert gaps(package.build()) == set()
    assert gaps(zip_file(*entries)) == {ReadGap.PARTS_DISAGREE}


def test_a_stored_part_is_read() -> None:
    raw = zip_file(*_entries(is_packed=False))

    assert gaps(raw) == set()
    assert found(raw)["person"] == [("dc:creator", OWNER)]


# --- Sizes after the data ---

STREAMED = {"flags": 0x808}
UNKNOWN_YET = STREAMED | {"crc": 0, "packed_size": 0, "size": 0}


@pytest.mark.parametrize("signature", [b"PK\7\x08", b""], ids=["signed", "bare"])
@pytest.mark.parametrize("form", ["<LLL", "<LQQ"])
@pytest.mark.parametrize("local", [STREAMED, UNKNOWN_YET], ids=["stated twice", "stated after"])
def test_sizes_that_follow_the_data_are_accounted_for(
    local: Mapping[str, int], form: str, signature: bytes
) -> None:
    after = descriptor(_core_data(), form, signature)

    raw = zip_file(*_entries(local=local, listed=STREAMED, after=after))

    assert gaps(raw) == set()
    assert found(raw)["person"] == [("dc:creator", OWNER)]


@pytest.mark.parametrize("name", ["crc", "packed_size", "size"])
def test_a_header_in_front_of_streamed_data_may_be_empty_but_not_wrong(name: str) -> None:
    after = descriptor(_core_data())

    raw = zip_file(*_entries(local=UNKNOWN_YET | {name: 1}, listed=STREAMED, after=after))

    assert gaps(raw) == {ReadGap.PARTS_DISAGREE}


@pytest.mark.parametrize("position", [4, 8, 12], ids=["CRC", "compressed size", "size"])
def test_sizes_after_the_data_that_differ_from_the_list_are_a_gap(position: int) -> None:
    after = bytearray(descriptor(_core_data()))
    after[position] ^= 1

    raw = zip_file(*_entries(local=UNKNOWN_YET, listed=STREAMED, after=bytes(after)))

    assert ReadGap.PARTS_DISAGREE in gaps(raw)


# --- ZIP64 ---


def test_a_zip64_file_is_read() -> None:
    raw = zip_file(*_entries(), has_64=True)

    assert gaps(raw) == set()
    assert found(raw)["person"] == [("dc:creator", OWNER)]


@pytest.mark.parametrize(
    ("position", "expected"),
    [
        pytest.param(0, ReadGap.DAMAGED, id="signature"),
        pytest.param(4, ReadGap.PARTS_DISAGREE, id="length"),
        pytest.param(16, ReadGap.PARTS_DISAGREE, id="disk"),
        pytest.param(20, ReadGap.PARTS_DISAGREE, id="disk of the list"),
        pytest.param(24, ReadGap.PARTS_DISAGREE, id="count on this disk"),
        pytest.param(56 + 8, ReadGap.PARTS_DISAGREE, id="where the locator points"),
        pytest.param(56 + 17, ReadGap.PARTS_DISAGREE, id="number of disks"),
    ],
)
def test_a_zip64_record_that_does_not_fit_is_a_gap(position: int, expected: ReadGap) -> None:
    raw = bytearray(zip_file(*excel().entries(), has_64=True))
    raw[len(raw) - 22 - 20 - 56 + position] ^= 2

    assert gaps(bytes(raw)) == {expected}


@pytest.mark.parametrize("position", [8, 12, 16], ids=["count", "size", "offset"])
def test_a_short_end_record_that_differs_from_the_zip64_one_is_a_gap(position: int) -> None:
    raw = bytearray(zip_file(*excel().entries(), has_64=True))
    raw[len(raw) - 22 + position + (2 if position == 8 else 0)] ^= 2

    assert gaps(bytes(raw)) == {ReadGap.PARTS_DISAGREE}


def test_sizes_in_a_zip64_field_are_used_and_more_in_it_is_named() -> None:
    data = _core_data()
    sizes = struct.pack("<QQ", len(data), len(deflated(data)))
    wide = {"packed_size": 0xFFFFFFFF, "size": 0xFFFFFFFF}
    exact = wide | {"extra": _extra(1, sizes)}
    longer = wide | {"extra": _extra(1, sizes + NAME)}

    assert gaps(zip_file(*_entries(local=exact, listed=exact))) == set()
    assert unknown(zip_file(*_entries(local=exact, listed=exact))) == []
    assert unknown(zip_file(*_entries(local=longer, listed=exact))) == [
        (MetadataKind.ZIP, "extra 0x0001")
    ]


def test_a_second_zip64_field_is_named() -> None:
    twice = {"size": 0xFFFFFFFF, "extra": _extra(1, NAME) + _extra(1, struct.pack("<Q", 7))}

    assert (MetadataKind.ZIP, "extra 0x0001") in unknown(zip_file(*_entries(local=twice)))


# --- Extra fields, dates and comments ---


@pytest.mark.parametrize("record", ["local", "listed"])
@pytest.mark.parametrize(
    ("extra", "name"),
    [
        pytest.param(_extra(0x5455, b"\1" + b"\0" * 4), "extra 0x5455", id="a time stamp"),
        pytest.param(_extra(0x0001, NAME), "extra 0x0001", id="ZIP64 that nothing asks for"),
        pytest.param(_extra(0x0001, b"Zebedee!"), "extra 0x0001", id="ZIP64 of the right length"),
        pytest.param(_extra(0xA220, NAME), "extra 0xa220", id="room to grow, without its mark"),
        pytest.param(_extra(0xA220, b"Z\0\2\0\0\0"), "extra 0xa220", id="another mark"),
        pytest.param(
            _extra(0xA220, b"\x28\xa0\x40\0" + NAME), "extra 0xa220", id="room to grow, filled"
        ),
        pytest.param(
            _extra(0xA220, b"\x28\xa0\2\0\0\0\0"), "extra 0xa220", id="more room than it says"
        ),
        pytest.param(b"\x55\x54\xff\xffZebedee", "extra", id="cut short"),
        pytest.param(b"Zeb", "extra", id="too short to be one"),
    ],
)
def test_an_extra_field_we_do_not_expect_is_named(record: str, extra: bytes, name: str) -> None:
    raw = zip_file(*_entries(**{record: {"extra": extra}}))

    assert unknown(raw) == [(MetadataKind.ZIP, name)]


def test_the_room_that_office_leaves_in_a_part_is_nothing() -> None:
    extra = {"extra": _extra(0xA220, b"\x28\xa0\x40\0" + b"\0" * 0x40)}

    assert unknown(zip_file(*_entries(local=extra))) == []


@pytest.mark.parametrize("record", ["local", "listed"])
def test_the_date_of_a_part_is_a_finding_from_either_record(record: str) -> None:
    raw = zip_file(*_entries(**{record: {"date": A_DATE, "time": A_TIME}}))

    assert found(raw)["time"] == [("date", "2026-12-24 09:41:06")]


def test_a_part_with_no_date_at_all_has_nothing_to_report() -> None:
    assert "time" not in found(zip_file(*_entries(listed={"date": 0}, local={"date": 0})))


def test_comments_of_the_zip_and_of_a_part_are_findings() -> None:
    raw = zip_file(*_entries(listed={"comment": b"Ask Mabel"}), comment=b"From Quornshire")

    assert found(raw)["free_text"] == [
        ("comment", "From Quornshire"),
        ("entry/comment", "Ask Mabel"),
    ]


# --- Names ---


@pytest.mark.parametrize(
    "name",
    ["DOCPROPS/Core.xml", "docProps%2Fcore.xml", "docProps\\core.xml", "/docProps/./core.xml"],
)
def test_two_names_that_mean_one_part_are_a_gap_and_both_are_read(name: str) -> None:
    other = with_core(excel(), "<dc:creator>Mabel Tansy</dc:creator>").parts[CORE]

    raw = zip_file(*_entries(), Entry(name, other))

    assert ReadGap.REPEATED_PART in gaps(raw)
    assert found(raw)["person"] == [("dc:creator", OWNER), ("dc:creator", "Mabel Tansy")]


def test_only_ascii_letters_mean_the_same_in_capitals() -> None:
    # The sign for kelvin is a "k" in lower case.
    raw = zip_file(*excel().entries(), Entry("xl/wor\u212abook.xml", b"<a/>"))

    assert gaps(raw) == {ReadGap.UNREACHED_PART}
    assert unknown(raw) == [(MetadataKind.PART, "xl/wor\u212abook.xml")]


@pytest.mark.parametrize(
    "name",
    [
        "Zebedee Quorn.xml",
        "xl\\worksheets\\sheet7.xml",
        "/xl/worksheets/sheet7.xml",
        "../../sheet7.xml",
        "..",
        "/",
        "xl/a\0b.xml",
        "xl/\x1b[2J.xml",
        "xl/worksheets/sheet%37.xml",
        b"xl/\xff\xfe.xml",
        "",
    ],
    ids=repr,
)
def test_a_part_with_an_odd_name_is_named_and_reached_by_nothing(name: str | bytes) -> None:
    raw = zip_file(*excel().entries(), Entry(name, b"<a/>"))

    assert ReadGap.UNREACHED_PART in gaps(raw)
    assert [kind for kind, _ in unknown(raw)] == [MetadataKind.PART]


def test_a_folder_is_nothing_when_it_holds_a_part_and_has_no_data() -> None:
    entries = excel().entries()

    assert is_clean(zip_file(*entries, Entry("xl/", is_packed=False), Entry("xl/worksheets/")))
    assert unknown(zip_file(*entries, Entry("Zebedee Quorn/"))) == [
        (MetadataKind.PART, "Zebedee Quorn/")
    ]
    assert unknown(zip_file(*entries, Entry("./xl/"))) == [(MetadataKind.PART, "./xl/")]
    assert unknown(zip_file(*entries, Entry("xl/", NAME))) == [(MetadataKind.PART, "xl/")]
    assert gaps(zip_file(*entries, Entry("xl/", raw=deflated(b"") + NAME))) == {
        ReadGap.UNLISTED_DATA
    }


# --- Parts that cannot be unpacked ---


def _same(**said: int) -> dict[str, dict[str, int]]:
    """Both records say this."""
    return {"local": said, "listed": said}


@pytest.mark.parametrize(
    ("raw", "expected"),
    [
        pytest.param(zip_file(*_entries(**_same(crc=7))), ReadGap.DAMAGED, id="CRC"),
        pytest.param(zip_file(*_entries(**_same(size=7))), ReadGap.PARTS_DISAGREE, id="size"),
        pytest.param(zip_file(*_entries(**_same(flags=0x1))), ReadGap.ENCRYPTED_PART, id="0x1"),
        pytest.param(zip_file(*_entries(**_same(flags=0x40))), ReadGap.ENCRYPTED_PART, id="0x40"),
        pytest.param(
            zip_file(*_entries(**_same(flags=0x2000))), ReadGap.ENCRYPTED_PART, id="0x2000"
        ),
        pytest.param(
            zip_file(*_entries(**_same(method=12))), ReadGap.UNKNOWN_COMPRESSION, id="method"
        ),
        pytest.param(zip_file(*_entries(raw=b"\xff" * 40)), ReadGap.DAMAGED, id="not deflate"),
        pytest.param(
            zip_file(*_entries(raw=deflated(_core_data())[:-9])), ReadGap.DAMAGED, id="ends early"
        ),
        pytest.param(zip_file(*_entries(raw=b"")), ReadGap.DAMAGED, id="no data"),
        pytest.param(
            zip_file(*_entries(listed={"offset": 3})), ReadGap.DAMAGED, id="points into another"
        ),
        pytest.param(
            zip_file(*_entries(listed={"offset": 1 << 30})), ReadGap.DAMAGED, id="points outside"
        ),
    ],
)
def test_a_part_that_cannot_be_unpacked_is_a_gap_and_the_type_is_still_told(
    raw: bytes, expected: ReadGap
) -> None:
    assert read(raw).file_type is FileType.EXCEL
    assert expected in gaps(raw)


def test_an_encrypted_part_is_not_taken_for_a_damaged_one() -> None:
    raw = zip_file(*_entries(raw=b"\xff" * 40, **_same(flags=0x1)))

    assert gaps(raw) == {ReadGap.ENCRYPTED_PART}


def test_a_file_cut_at_any_byte_is_never_clean_and_never_fails() -> None:
    raw = zip_file(*excel().entries(), has_64=True)

    for length in range(8, len(raw)):
        cut = read(raw[:length])
        assert cut.inspection is not None, length
        assert cut.inspection.gaps, length


# --- Limits ---


def _long_property(length: int) -> bytes:
    padded = CREATOR.replace("<dc:creator>", "<dc:creator>" + " " * length)
    return with_core(excel(), padded).parts[CORE]


def test_a_part_that_unpacks_to_much_more_than_one_step_is_read_to_its_end() -> None:
    # The unpacker keeps back what does not fit in a step, and this is 150 steps in few bytes.
    raw = zip_file(*_entries(data=_long_property(10_000_000)))

    assert len(raw) < 50_000
    assert gaps(raw) == set()
    assert found(raw)["person"] == [("dc:creator", OWNER)]


def test_the_limit_on_a_part_counts_what_comes_out_and_not_what_the_file_says(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    data = _long_property(20_000)
    monkeypatch.setattr(zip_reader, "MAX_PART_BYTES", len(data))
    at_the_limit = zip_file(*_entries(data=data))
    lying = zip_file(*_entries(data=data + b" ", **_same(size=7)))

    assert gaps(at_the_limit) == set()
    assert gaps(lying) == {ReadGap.TOO_LARGE_PART}


def test_the_limit_on_all_parts_together_is_kept(monkeypatch: pytest.MonkeyPatch) -> None:
    entries = _entries()
    total = sum(len(entry.data) for entry in entries)

    monkeypatch.setattr(zip_reader, "MAX_BYTES_IN_ALL", total)
    assert gaps(zip_file(*entries)) == set()
    monkeypatch.setattr(zip_reader, "MAX_BYTES_IN_ALL", total - 1)
    assert gaps(zip_file(*entries)) == {ReadGap.TOO_LARGE_PART}


def test_sheets_do_not_use_up_the_limit_that_the_properties_need(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    package = excel()
    # Before the properties in the file, and by itself as long as the limit.
    package.parts[SHEET] = xml(f"<x:worksheet>{' ' * 20_000}</x:worksheet>")
    with_core(package, CREATOR)
    monkeypatch.setattr(zip_reader, "MAX_BYTES_IN_ALL", 20_000)

    assert gaps(package.build()) == {ReadGap.TOO_LARGE_PART}
    assert found(package.build())["person"] == [("dc:creator", OWNER)]


def test_the_limit_on_the_number_of_parts_is_kept(monkeypatch: pytest.MonkeyPatch) -> None:
    entries = excel().entries()

    monkeypatch.setattr(zip_records, "MAX_ENTRIES", len(entries))
    assert gaps(zip_file(*entries)) == set()
    monkeypatch.setattr(zip_records, "MAX_ENTRIES", len(entries) - 1)
    assert ReadGap.TOO_MANY_PARTS in gaps(zip_file(*entries))


def test_the_limit_on_the_length_of_the_list_is_kept(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(zip_records, "MAX_DIRECTORY_BYTES", 200)

    assert ReadGap.TOO_MANY_PARTS in gaps(PLAIN)
