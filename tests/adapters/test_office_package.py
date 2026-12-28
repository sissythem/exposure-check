"""What each part of an Office file is comes from its type and its relationships, not its name."""

from collections.abc import Callable
from dataclasses import replace
from typing import Any

import pytest
from inspecting import found, gaps, is_clean, read, unknown
from office_files import (
    CORE_TYPE,
    DOCUMENT,
    MICROSOFT,
    OLD_COMMENTS,
    OPEN_XML,
    OWNER,
    PACKAGE,
    PRESENTATION,
    SHEET,
    STRICT,
    VND,
    WORKBOOK,
    Entry,
    Package,
    core,
    excel,
    powerpoint,
    with_core,
    word,
    xml,
    zip_file,
)

from exposure_check.adapters import zip_records
from exposure_check.adapters.zip_reader import MAX_PART_BYTES
from exposure_check.core.file_read import MetadataKind, ReadGap
from exposure_check.core.file_type import FileType

CREATOR = f"<dc:creator>{OWNER}</dc:creator>"
CORE_LINK = f"{PACKAGE}metadata/core-properties"
FOUND = {"person": [("dc:creator", OWNER)]}

# --- What the file is ---

MS_WORD = "application/vnd.ms-word."
MS_EXCEL = "application/vnd.ms-excel."
MS_POWERPOINT = "application/vnd.ms-powerpoint."


@pytest.mark.parametrize(
    ("build", "main_type", "expected"),
    [
        (word, f"{VND}wordprocessingml.document.main+xml", FileType.WORD),
        (word, f"{VND}wordprocessingml.template.main+xml", FileType.WORD),
        (word, f"{MS_WORD}document.macroEnabled.main+xml", FileType.WORD),
        (word, f"{MS_WORD}template.macroEnabledTemplate.main+xml", FileType.WORD),
        (excel, f"{VND}spreadsheetml.sheet.main+xml", FileType.EXCEL),
        (excel, f"{VND}spreadsheetml.template.main+xml", FileType.EXCEL),
        (excel, f"{MS_EXCEL}sheet.macroEnabled.main+xml", FileType.EXCEL),
        (excel, f"{MS_EXCEL}template.macroEnabled.main+xml", FileType.EXCEL),
        (excel, f"{MS_EXCEL}addin.macroEnabled.main+xml", FileType.EXCEL),
        (excel, f"{MS_EXCEL}sheet.binary.macroEnabled.main", FileType.EXCEL),
        (powerpoint, f"{VND}presentationml.presentation.main+xml", FileType.POWERPOINT),
        (powerpoint, f"{VND}presentationml.template.main+xml", FileType.POWERPOINT),
        (powerpoint, f"{VND}presentationml.slideshow.main+xml", FileType.POWERPOINT),
        (powerpoint, f"{MS_POWERPOINT}presentation.macroEnabled.main+xml", FileType.POWERPOINT),
        (powerpoint, f"{MS_POWERPOINT}template.macroEnabled.main+xml", FileType.POWERPOINT),
        (powerpoint, f"{MS_POWERPOINT}slideshow.macroEnabled.main+xml", FileType.POWERPOINT),
        (powerpoint, f"{MS_POWERPOINT}addin.macroEnabled.main+xml", FileType.POWERPOINT),
    ],
)
def test_the_type_of_the_main_part_tells_what_the_file_is(
    build: Callable[..., Package], main_type: str, expected: FileType
) -> None:
    raw = with_core(build(main_type=main_type), CREATOR).build()

    assert read(raw).file_type is expected
    assert found(raw) == FOUND
    assert unknown(raw) == []


def test_a_binary_workbook_is_a_gap() -> None:
    raw = excel(main_type=f"{MS_EXCEL}sheet.binary.macroEnabled.main").build()

    assert gaps(raw) == {ReadGap.BINARY_WORKBOOK}


@pytest.mark.parametrize("suffix", ["", "-template"])
def test_an_open_document_file_is_told_and_not_inspected(suffix: str) -> None:
    kind = f"application/vnd.oasis.opendocument.text{suffix}".encode()

    result = read(zip_file(Entry("mimetype", kind, is_packed=False), Entry("content.xml", b"<a/>")))

    assert (result.file_type, result.inspection) == (FileType.OPEN_DOCUMENT, None)


def test_a_mimetype_does_not_hide_an_office_file() -> None:
    package = with_core(excel(), CREATOR)
    package.parts["mimetype"] = b"application/vnd.oasis.opendocument.text"

    assert read(package.build()).file_type is FileType.EXCEL
    assert found(package.build()) == FOUND


@pytest.mark.parametrize(
    "entries",
    [
        pytest.param([Entry("notes.txt", b"Ask Mabel")], id="any other ZIP"),
        pytest.param([Entry("mimetype", b"application/epub+zip")], id="another mimetype"),
        pytest.param(excel(main_type="application/x-quill").entries(), id="another main part"),
        pytest.param([], id="no entries"),
    ],
)
def test_any_other_zip_stays_a_zip_and_is_not_inspected(entries: list[Entry]) -> None:
    raw = zip_file(*entries, front=b"PK\3\4")

    assert (read(raw).file_type, read(raw).inspection) == (FileType.ZIP, None)


@pytest.mark.parametrize(
    ("lost", "expected"),
    [
        ("[Content_Types].xml", None),
        ("_rels/.rels", ReadGap.DAMAGED),
        (WORKBOOK, ReadGap.MISSING_PART),
    ],
)
def test_an_office_file_without_its_key_parts_is_never_clean(
    lost: str, expected: ReadGap | None
) -> None:
    raw = zip_file(*(entry for entry in excel().entries() if entry.name != lost))

    result = read(raw)

    assert result.file_type is FileType.ZIP
    assert not is_clean(raw)
    if expected is not None:
        assert gaps(raw) == {expected}


@pytest.mark.parametrize("name", ["[Content_Types].xml", "_rels/.rels"])
def test_a_damaged_key_part_leaves_a_gap(name: str) -> None:
    entries = [
        Entry(entry.name, entry.data[:60]) if entry.name == name else entry
        for entry in excel().entries()
    ]

    assert read(zip_file(*entries)).file_type is FileType.ZIP
    assert ReadGap.DAMAGED in gaps(zip_file(*entries))


@pytest.mark.parametrize(
    ("changes", "expected"),
    [
        ({"local": {"flags": 1}, "listed": {"flags": 1}}, ReadGap.ENCRYPTED_PART),
        ({"local": {"method": 12}, "listed": {"method": 12}}, ReadGap.UNKNOWN_COMPRESSION),
        ({"data": b"<!DOCTYPE a><a/>"}, ReadGap.REFUSED_XML),
        ({"data": b" " * (MAX_PART_BYTES + 1)}, ReadGap.TOO_LARGE_PART),
        (
            {"data": b"<a>%s</a>" % b"".join(b"<b%d/>" % number for number in range(60_000))},
            ReadGap.TOO_MUCH_METADATA,
        ),
    ],
    ids=lambda value: value if isinstance(value, ReadGap) else "",
)
def test_what_hides_the_type_of_a_zip_is_a_gap(changes: dict[str, Any], expected: ReadGap) -> None:
    types, *rest = excel().entries()

    raw = zip_file(replace(types, **changes), *rest)

    assert read(raw).file_type is FileType.ZIP
    assert expected in gaps(raw)


def test_a_list_that_was_cut_before_the_types_is_a_gap(monkeypatch: pytest.MonkeyPatch) -> None:
    types, *rest = excel().entries()
    monkeypatch.setattr(zip_records, "MAX_ENTRIES", len(rest))

    assert gaps(zip_file(*rest, types)) == {ReadGap.TOO_MANY_PARTS}


def test_a_damaged_mimetype_is_a_gap() -> None:
    assert gaps(zip_file(Entry("mimetype", raw=b"\xff" * 9))) == {ReadGap.DAMAGED}


# --- Following relationships ---


@pytest.mark.parametrize(
    ("target", "is_shown"),
    [
        ("/custom/mine.xml", False),
        ("custom/mine.xml", False),
        ("CUSTOM/Mine.xml", False),
        ("./custom/mine.xml", True),
        ("xl/../custom/mine.xml", True),
        ("../custom/mine.xml", True),
        ("../../custom/mine.xml", True),
        ("custom/m%69ne.xml", True),
        ("custom\\mine.xml", True),
        ("custom/mine.xml#there", True),
        ("custom/mine.xml?q=1", True),
    ],
)
def test_properties_are_read_wherever_the_relationship_leads_and_an_odd_way_there_is_shown(
    target: str, is_shown: bool
) -> None:
    package = excel().add("custom/mine.xml", core(CREATOR), CORE_TYPE).link(CORE_LINK, target)

    raw = package.build()

    assert found(raw)["person"] == FOUND["person"]
    assert gaps(raw) == set()
    assert found(raw).get("file_name", []) == (
        [("metadata/core-properties", target)] if is_shown else []
    )


def test_a_target_starts_from_the_folder_of_its_source() -> None:
    package = excel().add("xl/comments1.xml", xml(OLD_COMMENTS), f"{VND}spreadsheetml.comments+xml")

    raw = package.link(f"{OPEN_XML}comments", "../comments1.xml", source=SHEET).build()

    assert gaps(raw) == set()
    assert ("x:author", OWNER) in found(raw)["person"]
    # The path is the one that Office writes, so there is no link to report.
    assert "file_name" not in found(raw)


def test_properties_at_the_usual_path_are_no_reason_to_miss_the_real_ones() -> None:
    package = with_core(excel(), "<dc:title>Bridge costs</dc:title>")

    raw = package.add("xl/other.xml", core(CREATOR), CORE_TYPE, by=CORE_LINK).build()

    assert found(raw)["person"] == FOUND["person"]
    assert found(raw)["free_text"] == [("dc:title", "Bridge costs")]
    assert unknown(raw) == [(MetadataKind.PART, "xl/other.xml")]


@pytest.mark.parametrize("target", ["docProps/lost.xml", "../../../etc/passwd", "a/%2e%2e/b.xml"])
def test_a_relationship_to_a_part_that_is_not_there_is_a_gap_and_shows_where_it_leads(
    target: str,
) -> None:
    raw = excel().link(CORE_LINK, target).build()

    assert gaps(raw) == {ReadGap.MISSING_PART}
    assert found(raw)["file_name"] == [("metadata/core-properties", target)]


def test_relationships_that_go_round_in_a_circle_are_followed_once() -> None:
    package = excel().link(f"{OPEN_XML}styles", "/xl/workbook.xml", source=SHEET)

    raw = package.link(f"{OPEN_XML}worksheet", "sheet1.xml", source=SHEET).build()

    assert is_clean(raw)


def test_a_part_that_nothing_leads_to_is_a_gap_and_is_read_all_the_same() -> None:
    raw = excel().add("docProps/core.xml", core(CREATOR), CORE_TYPE).build()

    assert gaps(raw) == {ReadGap.UNREACHED_PART}
    assert found(raw) == FOUND


def test_parts_that_only_lead_to_each_other_are_a_gap() -> None:
    package = excel()
    for one, other in ((2, 3), (3, 2)):
        package.add(
            f"xl/worksheets/sheet{one}.xml",
            xml("<x:worksheet/>"),
            f"{VND}spreadsheetml.worksheet+xml",
            by=f"{OPEN_XML}worksheet",
            source=f"xl/worksheets/sheet{other}.xml",
        )

    assert gaps(package.build()) == {ReadGap.UNREACHED_PART}


def test_relationships_of_a_part_that_is_not_there_are_a_gap() -> None:
    raw = excel().link(f"{OPEN_XML}worksheet", "/xl/workbook.xml", source="xl/lost.xml").build()

    assert gaps(raw) == {ReadGap.UNREACHED_PART}


# --- Links out of the file ---


@pytest.mark.parametrize(
    ("link_type", "target"),
    [
        (f"{OPEN_XML}attachedTemplate", "file:///C:\\Users\\zquorn\\memo.dotx"),
        (f"{OPEN_XML}hyperlink", "file:///C:\\Users\\zquorn\\memo.docx"),
        (f"{OPEN_XML}hyperlink", "..\\zquorn\\memo.docx"),
        (f"{OPEN_XML}image", "https://quornshire.example/a.png"),
    ],
)
def test_a_link_out_of_the_file_is_a_finding(link_type: str, target: str) -> None:
    raw = excel().link(link_type, target, source=SHEET, mode="External").build()

    assert found(raw)["file_name"] == [(link_type.rpartition("/")[2], target)]


@pytest.mark.parametrize(
    ("target", "category", "field"),
    [
        ("mailto:mabel@quornshire.example", "contact", "mailto"),
        (
            "https://quornshire-my.sharepoint.com/personal/zquorn/memo.docx",
            "file_name",
            "hyperlink",
        ),
    ],
)
@pytest.mark.parametrize(
    ("build", "source"), [(excel, SHEET), (powerpoint, PRESENTATION), (word, DOCUMENT)]
)
def test_a_link_in_the_text_that_holds_an_account_is_a_finding(
    build: Callable[[], Package], source: str, target: str, category: str, field: str
) -> None:
    raw = build().link(f"{OPEN_XML}hyperlink", target, source=source, mode="External").build()

    assert found(raw) == {category: [(field, target)]}
    assert gaps(raw) == set()


def test_any_other_web_link_in_the_text_is_no_finding() -> None:
    target = "https://quornshire.example/"
    raw = excel().link(f"{OPEN_XML}hyperlink", target, source=SHEET, mode="External").build()

    assert is_clean(raw)


# --- Types that disagree, or that we do not know ---


def test_a_part_is_read_when_only_its_type_says_so() -> None:
    raw = excel().add("docProps/core.xml", core(CREATOR), CORE_TYPE, by=f"{OPEN_XML}theme").build()

    assert found(raw) == FOUND


@pytest.mark.parametrize("content_type", [None, f"{VND}theme+xml"])
def test_a_part_is_read_when_only_the_relationship_says_so(content_type: str | None) -> None:
    raw = excel().add("docProps/core.xml", core(CREATOR), content_type, by=CORE_LINK).build()

    assert found(raw) == FOUND


@pytest.mark.parametrize(
    ("name", "by", "expected"),
    [
        ("customXml/item1.xml", f"{OPEN_XML}customXml", ReadGap.CUSTOM_XML),
        ("xl/xmlMaps.xml", f"{OPEN_XML}xmlMaps", ReadGap.CUSTOM_XML),
        (
            "customUI/customUI14.xml",
            f"{MICROSOFT}2007/relationships/ui/extensibility",
            ReadGap.ADD_IN_DATA,
        ),
    ],
)
def test_a_part_that_only_its_relationship_tells_is_listed_and_not_named_as_well(
    name: str, by: str, expected: ReadGap
) -> None:
    raw = excel().add(name, b"<a/>", by=by).build()

    assert gaps(raw) == {expected}
    assert unknown(raw) == []


@pytest.mark.parametrize(
    ("name", "by"),
    [
        ("docProps/core.xml", f"{OPEN_XML}styles"),
        ("docProps/app.xml", f"{OPEN_XML}presProps"),
        ("docProps/custom.xml", f"{OPEN_XML}customXml"),
        ("DocProps/Core.xml", f"{OPEN_XML}theme"),
        (f"package/services/metadata/core-properties/{'0a' * 16}.psmdcp", f"{OPEN_XML}theme"),
    ],
)
def test_a_part_that_only_its_name_tells_is_read(name: str, by: str) -> None:
    package = excel().add(name, core(CREATOR), by=by)
    package.defaults["psmdcp"] = "text/xml"

    assert found(package.build()) == FOUND


def test_a_picture_in_a_cell_is_content_and_its_file_is_listed() -> None:
    package = excel().add(
        "xl/richData/richValueRel.xml",
        b"<a/>",
        "application/vnd.ms-excel.richvaluerel+xml",
        by=f"{MICROSOFT}2022/10/relationships/richValueRel",
        source=WORKBOOK,
    )

    assert is_clean(package.build())


@pytest.mark.parametrize("link_id", ["comments", "anysvml"])
def test_the_identifiers_that_openpyxl_gives_are_nothing(link_id: str) -> None:
    raw = excel().link(f"{OPEN_XML}styles", "/xl/workbook.xml", link_id=link_id).build()

    assert is_clean(raw)


def test_a_part_of_a_type_we_do_not_know_is_named_by_its_type() -> None:
    raw = excel().add(
        "xl/theme/theme1.xml", b"<a/>", "application/x-quill+xml", by=f"{OPEN_XML}theme"
    )

    assert unknown(raw.build()) == [(MetadataKind.PACKAGE, "application/x-quill+xml")]


def test_a_part_we_know_nothing_about_is_named_by_its_type_and_what_leads_to_it() -> None:
    address = "http://quornshire.example/quill"

    raw = excel().add("xl/quill/one.xml", b"<a/>", "application/x-quill+xml", by=address).build()

    assert unknown(raw) == [
        (MetadataKind.PACKAGE, address),
        (MetadataKind.PACKAGE, "application/x-quill+xml"),
    ]


def test_a_relationship_of_a_type_we_do_not_know_is_named() -> None:
    address = "http://quornshire.example/ask-mabel"

    raw = excel().add("xl/theme/theme1.xml", b"<a/>", f"{VND}theme+xml", by=address).build()

    assert unknown(raw) == [(MetadataKind.PACKAGE, address)]


def test_a_part_with_no_type_at_all_is_named() -> None:
    raw = excel().add("xl/mabel.quill", b"a", by=f"{OPEN_XML}theme").build()

    assert unknown(raw) == [(MetadataKind.PART, "xl/mabel.quill")]


def test_a_part_we_call_content_is_named_when_no_program_gives_it_that_name() -> None:
    raw = excel().add(
        "xl/worksheets/Zebedee.xml",
        xml("<x:worksheet/>"),
        f"{VND}spreadsheetml.worksheet+xml",
        by=f"{OPEN_XML}worksheet",
        source=WORKBOOK,
    )

    assert unknown(raw.build()) == [(MetadataKind.PART, "xl/worksheets/Zebedee.xml")]


@pytest.mark.parametrize("name", ["xl\\media\\image1.png", "xl/media/\u202eimage1.png"])
def test_a_part_that_is_listed_anyway_is_named_when_its_name_is_written_oddly(name: str) -> None:
    raw = excel().add(name, b"a", "image/png", by=f"{OPEN_XML}image").build()

    assert unknown(raw) == [(MetadataKind.PART, name)]


@pytest.mark.parametrize(
    "name", ["/Zebedee Quorn/../xl/workbook.xml", "/xl/%77orkbook.xml", "xl/workbook.xml"]
)
@pytest.mark.parametrize("is_last", [True, False])
def test_a_declaration_for_a_part_that_is_there_is_named_when_it_is_written_oddly(
    name: str, is_last: bool
) -> None:
    package = excel()
    main_type = f"{VND}spreadsheetml.sheet.main+xml"
    package.overrides.insert(len(package.overrides) * is_last, (name, main_type))

    assert unknown(package.build()) == [(MetadataKind.PART, name)]


def test_a_declaration_in_other_capitals_than_the_part_is_nothing() -> None:
    raw = excel().add("xl/media/mine.png", b"a", by=f"{OPEN_XML}image")
    raw.overrides.append(("/xl/Media/Mine.png", "image/png"))

    assert unknown(raw.build()) == []


def test_a_part_of_a_word_file_is_named_when_no_program_gives_it_that_name() -> None:
    raw = word().add(
        "word/Zebedee.xml",
        xml("<w:styles/>"),
        f"{VND}wordprocessingml.styles+xml",
        by=f"{OPEN_XML}styles",
        source=DOCUMENT,
    )

    assert unknown(raw.build()) == [(MetadataKind.PART, "word/Zebedee.xml")]


def test_an_extension_that_a_part_uses_is_not_named_as_well() -> None:
    package = excel().add("xl/media/image1.mabel", b"a", by=f"{OPEN_XML}image")
    package.defaults["mabel"] = "image/png"

    assert gaps(package.build()) == {ReadGap.MEDIA}
    assert unknown(package.build()) == []


def test_a_declaration_that_no_part_uses_is_named_when_no_program_writes_it() -> None:
    package = excel()
    package.defaults |= {
        "png": "image/png",
        "odttf": "application/x-fontdata",
        "mabel": "image/png",
        "bin": "application/x-ask-mabel",
    }
    package.overrides += [
        ("/docProps/app.xml", f"{VND}extended-properties+xml"),
        ("/zebedee/quorn.xml", "application/xml"),
    ]

    assert gaps(package.build()) == set()
    assert unknown(package.build()) == [
        (MetadataKind.PACKAGE, "application/x-ask-mabel"),
        (MetadataKind.PACKAGE, "mabel"),
        (MetadataKind.PART, "/zebedee/quorn.xml"),
    ]


def test_a_part_that_is_given_two_types_counts_as_both() -> None:
    package = with_core(excel(), CREATOR)
    package.overrides.append(("/DocProps/CORE.xml", f"{VND}customXmlProperties+xml"))

    assert found(package.build()) == FOUND
    assert gaps(package.build()) == {ReadGap.CUSTOM_XML}


# --- Text where there should be none ---


@pytest.mark.parametrize(
    ("more", "expected"),
    [
        ('<Default Extension="png" ContentType="image/png" note="Mabel"/>', "ct:Default@note"),
        ('<Override PartName="/xl/workbook.xml"/>', "ct:Override@PartName"),
        ('<Note who="Mabel"/>', "ct:Note@who"),
        ("Ask Mabel", "ct:Types"),
    ],
)
def test_anything_more_in_the_content_types_is_named(more: str, expected: str) -> None:
    package = excel()
    package.more_types = more

    assert (MetadataKind.PACKAGE, expected) in unknown(package.build())


def test_a_comment_in_the_content_types_is_a_finding() -> None:
    package = excel()
    package.more_types = "<!--Ask Mabel--><?quorn Ask Zebedee?>"

    assert found(package.build())["free_text"] == [
        ("xml-comment", "Ask Mabel"),
        ("xml-instruction", "quorn Ask Zebedee"),
    ]


@pytest.mark.parametrize(
    ("old", "new", "expected"),
    [
        ("/></Relationships>", ' note="Mabel"/></Relationships>', "rel:Relationship@note"),
        ('TargetMode="Internal"', 'TargetMode="Mabel"', "rel:Relationship@TargetMode"),
        ('Id="rId9"', 'Id="ask-mabel"', "rel:Relationship@Id"),
        ("</Relationships>", "Ask Mabel</Relationships>", "rel:Relationships"),
    ],
)
def test_anything_more_in_the_relationships_is_named(old: str, new: str, expected: str) -> None:
    package = excel().link(f"{OPEN_XML}styles", "/xl/workbook.xml", mode="Internal", link_id="rId9")
    name = "_rels/.rels"
    changed = [
        Entry(name, entry.data.decode().replace(old, new).encode()) if entry.name == name else entry
        for entry in package.entries()
    ]

    assert is_clean(package.build())
    assert unknown(zip_file(*changed)) == [(MetadataKind.PACKAGE, expected)]


# --- Strict Open XML ---


def test_a_strict_file_is_read_like_any_other() -> None:
    strict = "http://purl.oclc.org/ooxml/"

    def in_strict(data: bytes) -> bytes:
        usual = b"http://schemas.openxmlformats.org/"
        names = {
            b"officeDocument/2006/extended-properties": b"officeDocument/extendedProperties",
            b"officeDocument/2006/custom-properties": b"officeDocument/customProperties",
            b"officeDocument/2006/docPropsVTypes": b"officeDocument/docPropsVTypes",
            b"officeDocument/2006/relationships": b"officeDocument/relationships",
            b"spreadsheetml/2006/main": b"spreadsheetml/main",
        }
        for old, new in names.items():
            data = data.replace(usual + old, strict.encode() + new)
        return data

    package = excel(f'<x:fileSharing userName="{OWNER}"/>')
    package.add(
        "docProps/app.xml",
        xml("<ep:Properties><ep:Company>Quornshire Bridges Office</ep:Company></ep:Properties>"),
        f"{VND}extended-properties+xml",
        by=f"{STRICT}extendedProperties",
    )
    package.add(
        "docProps/custom.xml",
        xml(
            '<op:Properties><op:property name="Case"><vt:lpwstr>QB-0001</vt:lpwstr></op:property>'
            "</op:Properties>"
        ),
        f"{VND}custom-properties+xml",
        by=f"{STRICT}customProperties",
    )
    package.add(
        "xl/comments1.xml",
        xml(OLD_COMMENTS),
        f"{VND}spreadsheetml.comments+xml",
        by=f"{STRICT}comments",
        source=SHEET,
    )

    raw = zip_file(*(Entry(entry.name, in_strict(entry.data)) for entry in package.entries()))

    assert strict.encode() in in_strict(package.parts["docProps/app.xml"])
    assert gaps(raw) == set()
    assert unknown(raw) == []
    assert found(raw)["person"] == [
        ("x:fileSharing@userName", OWNER),
        ("ep:Company", "Quornshire Bridges Office"),
        ("x:author", OWNER),
    ]
    assert ("Case", "QB-0001") in found(raw)["free_text"]


# --- What is listed and not read ---

EMBEDDED = f"{VND}oleObject"


@pytest.mark.parametrize(
    ("build", "source", "name", "content_type", "by", "expected"),
    [
        (excel, SHEET, "xl/media/image1.png", "image/png", "image", ReadGap.MEDIA),
        (excel, SHEET, "xl/embeddings/a.bin", EMBEDDED, "oleObject", ReadGap.EMBEDDED_FILES),
        (
            excel,
            SHEET,
            "xl/printerSettings/printerSettings1.bin",
            f"{VND}spreadsheetml.printerSettings",
            "printerSettings",
            ReadGap.PRINTER_SETTINGS,
        ),
        (
            excel,
            WORKBOOK,
            "xl/pivotCache/pivotCacheDefinition1.xml",
            f"{VND}spreadsheetml.pivotCacheDefinition+xml",
            "pivotCacheDefinition",
            ReadGap.COPIED_DATA,
        ),
        (
            excel,
            WORKBOOK,
            "xl/connections.xml",
            f"{VND}spreadsheetml.connections+xml",
            "connections",
            ReadGap.DATA_CONNECTIONS,
        ),
        (
            excel,
            WORKBOOK,
            "xl/revisions/userNames.xml",
            f"{VND}spreadsheetml.userNames+xml",
            "usernames",
            ReadGap.SHARED_HISTORY,
        ),
        (
            powerpoint,
            "ppt/slides/slide1.xml",
            "ppt/notesSlides/notesSlide1.xml",
            f"{VND}presentationml.notesSlide+xml",
            "notesSlide",
            ReadGap.SPEAKER_NOTES,
        ),
        (
            powerpoint,
            PRESENTATION,
            "ppt/tags/tag1.xml",
            f"{VND}presentationml.tags+xml",
            "tags",
            ReadGap.ADD_IN_DATA,
        ),
    ],
)
def test_a_part_that_is_not_read_is_a_gap(  # noqa: PLR0913, PLR0917 # each is a column of the table above
    build: Callable[[], Package],
    source: str,
    name: str,
    content_type: str,
    by: str,
    expected: ReadGap,
) -> None:
    raw = build().add(name, b"<a/>", content_type, by=f"{OPEN_XML}{by}", source=source).build()

    assert expected in gaps(raw)
    assert unknown(raw) == []


@pytest.mark.parametrize(
    ("name", "content_type", "by", "expected"),
    [
        (
            "xl/vbaProject.bin",
            "application/vnd.ms-office.vbaProject",
            f"{MICROSOFT}2006/relationships/vbaProject",
            ReadGap.MACROS,
        ),
        (
            "docMetadata/LabelInfo.xml",
            "application/vnd.ms-office.classificationlabels+xml",
            f"{MICROSOFT}2020/02/relationships/classificationlabels",
            ReadGap.SENSITIVITY_LABELS,
        ),
        (
            "_xmlsignatures/origin.sigs",
            "application/vnd.openxmlformats-package.digital-signature-origin",
            f"{PACKAGE}digital-signature/origin",
            ReadGap.SIGNATURES,
        ),
    ],
)
def test_macros_labels_and_signatures_are_gaps(
    name: str, content_type: str, by: str, expected: ReadGap
) -> None:
    assert gaps(excel().add(name, b"a", content_type, by=by).build()) == {expected}


@pytest.mark.parametrize("content_type", ["image/jpeg", "application/xml"])
def test_a_picture_of_the_first_page_is_a_finding_and_a_picture_we_did_not_read(
    content_type: str,
) -> None:
    raw = excel().add(
        "docProps/thumbnail.jpeg", b"a" * 90, content_type, by=f"{PACKAGE}metadata/thumbnail"
    )

    inspection = read(raw.build()).inspection

    assert inspection is not None
    (preview,) = inspection.observations
    assert (preview.kind, preview.field, preview.value.length) == (
        MetadataKind.PREVIEW,
        "Preview of the document",
        90,
    )
    assert gaps(raw.build()) == {ReadGap.MEDIA}
