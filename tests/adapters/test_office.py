"""What the properties, comments and other parts of an Office file give away."""

import random
import time

import pytest
from inspecting import found, gaps, is_clean, read, unknown
from office_files import (
    COMMENT_ID,
    MICROSOFT,
    OPEN_XML,
    OWNER,
    PERSON_ID,
    PRESENTATION,
    SHEET,
    SLIDE,
    VND,
    WORKBOOK,
    Package,
    custom_property,
    example_workbook,
    excel,
    powerpoint,
    with_app,
    with_comments,
    with_core,
    with_custom,
    word,
    xml,
    zip_file,
)

from exposure_check.adapters import office_xml
from exposure_check.adapters.xml_reader import parse_xml
from exposure_check.core.file_read import MAX_TEXT_LENGTH, MetadataKind, Observation, ReadGap

# --- Document properties ---


@pytest.mark.parametrize(
    ("name", "category"),
    [
        ("dc:creator", "person"),
        ("cp:lastModifiedBy", "person"),
        ("dc:title", "free_text"),
        ("dc:subject", "free_text"),
        ("dc:description", "free_text"),
        ("dc:language", "free_text"),
        ("cp:keywords", "free_text"),
        ("cp:category", "free_text"),
        ("cp:contentStatus", "free_text"),
        ("dc:identifier", "identifier"),
        ("dcterms:created", "time"),
        ("dcterms:modified", "time"),
        ("cp:lastPrinted", "time"),
        ("cp:revision", "edit_history"),
        ("cp:version", "edit_history"),
    ],
)
def test_each_core_property_is_a_finding(name: str, category: str) -> None:
    raw = with_core(excel(), f"<{name}>Zebedee 7</{name}>").build()

    assert found(raw) == {category: [(name, "Zebedee 7")]}
    assert unknown(raw) == []


@pytest.mark.parametrize(
    ("name", "category"),
    [
        ("ep:Company", "person"),
        ("ep:Manager", "person"),
        ("ep:Application", "software"),
        ("ep:AppVersion", "software"),
        ("ep:Template", "file_name"),
        ("ep:HyperlinkBase", "file_name"),
        ("ep:TotalTime", "edit_history"),
        ("ep:PresentationFormat", "free_text"),
    ],
)
def test_each_extended_property_is_a_finding(name: str, category: str) -> None:
    raw = with_app(excel(), f"<{name}>Zebedee 7</{name}>").build()

    assert found(raw) == {category: [(name, "Zebedee 7")]}
    assert unknown(raw) == []


COUNTS = "Pages Words Characters CharactersWithSpaces Lines Paragraphs Slides Notes HiddenSlides"
FLAGS = "ScaleCrop LinksUpToDate SharedDoc HyperlinksChanged DocSecurity MMClips"


@pytest.mark.parametrize("name", [f"ep:{name}" for name in f"{COUNTS} {FLAGS}".split()])
def test_a_count_is_harmless_only_when_it_holds_a_number(name: str) -> None:
    assert is_clean(with_app(excel(), f"<{name}>7</{name}>").build())
    assert unknown(with_app(excel(), f"<{name}>Zebedee 7</{name}>").build()) == [
        (MetadataKind.OFFICE_PROPERTY, name)
    ]


def test_the_names_of_sheets_in_the_properties_are_findings_and_their_counts_are_not() -> None:
    raw = with_app(
        excel(),
        '<ep:HeadingPairs><vt:vector size="2" baseType="variant"><vt:variant><vt:lpstr>Worksheets'
        "</vt:lpstr></vt:variant><vt:variant><vt:i4>1</vt:i4></vt:variant></vt:vector>"
        '</ep:HeadingPairs><ep:TitlesOfParts><vt:vector size="1" baseType="lpstr">'
        "<vt:lpstr>Bridge costs</vt:lpstr></vt:vector></ep:TitlesOfParts>",
    ).build()

    assert found(raw) == {
        "free_text": [("ep:HeadingPairs", "Worksheets"), ("ep:TitlesOfParts", "Bridge costs")]
    }
    assert unknown(raw) == []


@pytest.mark.parametrize(
    ("properties", "expected"),
    [
        ("<cp:zebedee>Mabel</cp:zebedee>", "cp:zebedee"),
        ("<cp:zebedee/>", "cp:zebedee"),
        ('<dc:title note="Mabel">Costs</dc:title>', "dc:title@note"),
        ("Ask Mabel", "cp:coreProperties"),
        ("<dc:title><b xmlns='http://quorn.example/'>M</b></dc:title>", "{http://quorn.example/}b"),
        ('<dcterms:created xsi:type="Mabel">1</dcterms:created>', "xsi:type"),
    ],
)
def test_anything_we_do_not_know_in_the_properties_is_named(properties: str, expected: str) -> None:
    raw = with_core(excel(), properties).build()

    assert unknown(raw) == [(MetadataKind.OFFICE_PROPERTY, expected)]


def test_a_property_part_that_holds_something_else_is_named() -> None:
    package = with_core(excel(), "")
    package.parts["docProps/core.xml"] = b"<note>Ask Mabel</note>"

    assert unknown(package.build()) == [(MetadataKind.OFFICE_PROPERTY, "note")]


def test_comments_in_the_xml_are_findings() -> None:
    raw = with_core(excel(), "<!--Ask Mabel--><?quorn Ask Zebedee?>").build()

    assert found(raw)["free_text"] == [
        ("xml-comment", "Ask Mabel"),
        ("xml-instruction", "quorn Ask Zebedee"),
    ]


def test_control_characters_and_long_values_do_no_harm() -> None:
    raw = with_core(
        excel(), f"<dc:title>\u202e&#x85;{'Z' * 900}</dc:title><dc:creator>\u200b</dc:creator>"
    ).build()

    ((_, title),) = found(raw)["free_text"]

    assert title.startswith("\u202e\x85Z")
    assert len(title) == MAX_TEXT_LENGTH


def test_two_long_values_with_one_start_are_both_counted() -> None:
    title = f"<dc:title>{'Z' * 900}</dc:title>"

    assert len(found(with_core(excel(), title * 2).build())["free_text"]) == 2


# --- Custom properties ---


def test_a_custom_property_is_shown_by_the_name_its_user_gave_it() -> None:
    raw = with_custom(
        excel(),
        custom_property("Asked by", f"<vt:lpwstr>{OWNER}</vt:lpwstr>")
        + custom_property("Copies", "<vt:i4>3</vt:i4>")
        + custom_property("Ask Mabel", "<vt:lpwstr></vt:lpwstr>")
        + custom_property("Linked", "<vt:bool>true</vt:bool>", more=' linkTarget="Quornshire"'),
    ).build()

    assert found(raw) == {
        "free_text": [
            ("Asked by", OWNER),
            ("Copies", "3"),
            ("Ask Mabel", ""),
            ("op:property@linkTarget", "Quornshire"),
            ("Linked", "true"),
        ]
    }
    assert unknown(raw) == []


def test_a_custom_property_without_a_name_is_named_as_unknown() -> None:
    raw = with_custom(excel(), "<op:property><vt:lpwstr>Mabel</vt:lpwstr></op:property>").build()

    assert unknown(raw) == [(MetadataKind.OFFICE_PROPERTY, "op:property")]


def test_a_custom_property_inside_another_hides_neither() -> None:
    inner = custom_property("Ask Zebedee", "<vt:i4>3</vt:i4>")

    raw = with_custom(excel(), custom_property("Ask Mabel", inner)).build()

    assert found(raw) == {"free_text": [("Ask Mabel", ""), ("Ask Zebedee", "3")]}


@pytest.mark.parametrize(
    ("old", "new", "expected"),
    [
        ("{D5CDD505-", "{D5CDD506-", "op:property@fmtid"),
        ('pid="2"', 'pid="Mabel"', "op:property@pid"),
    ],
)
def test_the_numbers_of_a_custom_property_are_harmless_only_in_their_usual_form(
    old: str, new: str, expected: str
) -> None:
    properties = custom_property("Copies", "<vt:i4>3</vt:i4>").replace(old, new)

    assert unknown(with_custom(excel(), properties).build()) == [
        (MetadataKind.OFFICE_PROPERTY, expected)
    ]


# --- Comments in Excel ---


def test_old_and_threaded_comments_are_read_with_their_authors() -> None:
    raw = with_comments(excel()).build()

    assert found(raw) == {
        "person": [("x:author", OWNER), ("tc:person@displayName", OWNER)],
        "contact": [("tc:person@userId", "zebedee@quornshire.example")],
        "time": [("tc:threadedComment@dT", "2026-12-24T09:41:07.12")],
        "identifier": [
            ("tc:threadedComment@personId", PERSON_ID),
            ("tc:person@id", PERSON_ID),
        ],
        "free_text": [
            ("x:rFont@val", "Tahoma"),
            ("x:text", f"{OWNER}:\nAsk Mabel in Quornshire."),
            ("tc:text", "Leave this row out."),
        ],
    }
    assert unknown(raw) == []
    assert gaps(raw) == set()


def _comments(content: str) -> bytes:
    return (
        excel()
        .add(
            "xl/comments1.xml",
            xml(f"<x:comments>{content}</x:comments>"),
            f"{VND}spreadsheetml.comments+xml",
            by=f"{OPEN_XML}comments",
            source=SHEET,
        )
        .build()
    )


def test_an_author_is_reported_when_no_comment_is_left() -> None:
    assert found(_comments(f"<x:authors><x:author>{OWNER}</x:author></x:authors>")) == {
        "person": [("x:author", OWNER)]
    }


@pytest.mark.parametrize(
    ("content", "expected"),
    [
        ('<x:commentList><x:comment ref="Mabel"/></x:commentList>', "x:comment@ref"),
        (f'<x:comment guid="{COMMENT_ID[:-2]}ZZ"/>', "x:comment@guid"),
        ("<x:commentList>Ask Mabel</x:commentList>", "x:commentList"),
        ("<x:comment><x:mabel>Z</x:mabel></x:comment>", "x:mabel"),
        ('<x:rPr><x:sz val="Mabel"/></x:rPr>', "x:sz@val"),
        ('<x:rPr><x:u val="Mabel"/></x:rPr>', "x:u@val"),
    ],
)
def test_anything_we_do_not_expect_in_a_comment_is_named(content: str, expected: str) -> None:
    assert unknown(_comments(content)) == [(MetadataKind.COMMENT, expected)]


def test_a_thousand_comments_fit_in_one_result() -> None:
    comment = '<x:comment ref="B2" authorId="0"><x:text><x:t>{}</x:t></x:text></x:comment>'

    raw = _comments("".join(comment.format(f"Note {number}") for number in range(1000)))

    assert gaps(raw) == set()
    assert len(found(raw)["free_text"]) == 20


# --- Comments in PowerPoint ---


def _with_authors_and_comments(package: Package, authors: str, comments: str) -> Package:
    old = f"{VND}presentationml."
    return package.add(
        "ppt/commentAuthors.xml",
        xml(authors),
        f"{old}commentAuthors+xml",
        by=f"{OPEN_XML}commentAuthors",
        source=PRESENTATION,
    ).add(
        "ppt/comments/comment1.xml",
        xml(comments),
        f"{old}comments+xml",
        by=f"{OPEN_XML}comments",
        source=SLIDE,
    )


def test_old_powerpoint_comments_are_read() -> None:
    raw = _with_authors_and_comments(
        powerpoint(),
        f'<p:cmAuthorLst><p:cmAuthor id="1" name="{OWNER}" initials="ZQ" lastIdx="1" clrIdx="0">'
        '<p:extLst><p:ext uri="{19B8F6BF-5375-455C-9EA6-DF929625EA0E}">'
        '<p15:presenceInfo userId="S::zebedee@quornshire.example" providerId="AD"/></p:ext>'
        "</p:extLst></p:cmAuthor></p:cmAuthorLst>",
        '<p:cmLst><p:cm authorId="1" dt="2026-12-24T09:41:07.120" idx="1"><p:pos x="10" y="10"/>'
        '<p:text>Ask Mabel.</p:text><p:extLst><p:ext uri="{C676402C-5697-4E1C-873F-D02D1690AC5C}">'
        '<p15:threadingInfo timeZoneBias="-60"/></p:ext></p:extLst></p:cm></p:cmLst>',
    ).build()

    assert found(raw) == {
        "person": [("p:cmAuthor@name", OWNER), ("p:cmAuthor@initials", "ZQ")],
        "contact": [("p15:presenceInfo@userId", "S::zebedee@quornshire.example")],
        "time": [
            ("p:cm@dt", "2026-12-24T09:41:07.120"),
            ("p15:threadingInfo@timeZoneBias", "-60"),
        ],
        "free_text": [("p:text", "Ask Mabel.")],
    }
    assert unknown(raw) == []


def test_new_powerpoint_comments_are_read_with_their_replies() -> None:
    body = "<p188:txBody><a:bodyPr/><a:lstStyle/><a:p><a:r><a:t>{}</a:t></a:r></a:p></p188:txBody>"
    package = powerpoint()
    package.add(
        "ppt/authors.xml",
        xml(
            f'<p188:authorLst><p188:author id="{PERSON_ID}" name="{OWNER}" initials="ZQ"'
            ' userId="S::zebedee@quornshire.example" providerId="AD"/></p188:authorLst>'
        ),
        "application/vnd.ms-powerpoint.authors+xml",
        by=f"{MICROSOFT}2018/10/relationships/authors",
        source=PRESENTATION,
    )
    package.add(
        "ppt/comments/modernComment_100_0.xml",
        xml(
            f'<p188:cmLst><p188:cm id="{COMMENT_ID}" authorId="{PERSON_ID}"'
            ' created="2026-12-24T09:41:07.120" status="resolved"><p188:replyLst>'
            f'<p188:reply id="{COMMENT_ID}" authorId="{PERSON_ID}" created="2026-12-24T10:15:00">'
            f"{body.format('Done.')}</p188:reply></p188:replyLst>{body.format('Ask Mabel.')}"
            "</p188:cm></p188:cmLst>"
        ),
        "application/vnd.ms-powerpoint.comments+xml",
        by=f"{MICROSOFT}2018/10/relationships/comments",
        source=SLIDE,
    )

    raw = package.build()

    assert found(raw) == {
        "person": [("p188:author@name", OWNER), ("p188:author@initials", "ZQ")],
        "contact": [("p188:author@userId", "S::zebedee@quornshire.example")],
        "time": [
            ("p188:cm@created", "2026-12-24T09:41:07.120"),
            ("p188:reply@created", "2026-12-24T10:15:00"),
        ],
        "identifier": [
            ("p188:author@id", PERSON_ID),
            ("p188:cm@authorId", PERSON_ID),
            ("p188:reply@authorId", PERSON_ID),
        ],
        "free_text": [("p188:txBody", "Done."), ("p188:txBody", "Ask Mabel.")],
    }
    assert unknown(raw) == []
    assert gaps(raw) == set()


# --- The workbook and the slides ---


def test_a_workbook_gives_who_reserved_it_and_where_it_was_saved() -> None:
    folder = "C:\\Users\\zquorn\\Bridge inquiry\\"

    raw = excel(
        f'<x:fileSharing userName="{OWNER}"/><x15ac:absPath url="{folder}"/>'
        '<x:customWorkbookViews><x:customWorkbookView name="Mabel Tansy"/></x:customWorkbookViews>'
        f'<xr:revisionPtr documentId="13_ncr:1_{COMMENT_ID}"/><!--Ask Mabel-->'
        '<x:webPublishObject destinationFile="C:\\zquorn\\costs.htm" title="Costs"/>'
    ).build()

    assert found(raw) == {
        "person": [("x:fileSharing@userName", OWNER), ("x:customWorkbookView@name", "Mabel Tansy")],
        "file_name": [
            ("x15ac:absPath@url", folder),
            ("x:webPublishObject@destinationFile", "C:\\zquorn\\costs.htm"),
        ],
        "identifier": [("xr:revisionPtr@documentId", f"13_ncr:1_{COMMENT_ID}")],
        "free_text": [("xml-comment", "Ask Mabel"), ("x:webPublishObject@title", "Costs")],
    }


@pytest.mark.parametrize(
    ("state", "expected"),
    [
        ("", set[ReadGap]()),
        (' state="visible"', set[ReadGap]()),
        (' state="hidden"', {ReadGap.HIDDEN_PAGES}),
        (' state="veryHidden"', {ReadGap.HIDDEN_PAGES}),
    ],
)
def test_a_hidden_sheet_is_a_gap(state: str, expected: set[ReadGap]) -> None:
    raw = excel(f'<x:sheets><x:sheet name="Names" sheetId="1"{state}/></x:sheets>').build()

    assert gaps(raw) == expected


@pytest.mark.parametrize(
    ("slide", "expected"),
    [
        ("<p:sld/>", set[ReadGap]()),
        ('<p:sld show="1"/>', set[ReadGap]()),
        ('<p:sld show="0"/>', {ReadGap.HIDDEN_PAGES}),
        ('<p:sld show="false"><p:cSld/></p:sld>', {ReadGap.HIDDEN_PAGES}),
    ],
)
def test_a_hidden_slide_is_a_gap(slide: str, expected: set[ReadGap]) -> None:
    assert gaps(powerpoint(slide).build()) == expected


def test_a_workbook_or_slide_that_holds_something_else_is_named() -> None:
    package = excel()
    package.parts[WORKBOOK] = b"<note>Ask Mabel</note>"

    assert unknown(package.build()) == [(MetadataKind.WORKBOOK, "note")]
    assert unknown(powerpoint("<p:mabel/>").build()) == [(MetadataKind.PACKAGE, "p:mabel")]


# --- Hostile XML ---


@pytest.mark.parametrize(
    ("part", "expected"),
    [
        pytest.param(
            b'<!DOCTYPE a [<!ENTITY b "Zebedee">]><a>&b;</a>', ReadGap.REFUSED_XML, id="an entity"
        ),
        pytest.param(b"<!DOCTYPE a><a/>", ReadGap.REFUSED_XML, id="a document type"),
        pytest.param(b"<a><b></a>", ReadGap.DAMAGED, id="not well formed"),
        pytest.param(b"", ReadGap.DAMAGED, id="empty"),
        pytest.param(
            b'<a xmlns="http://' + b"q" * 400 + b'"/>', ReadGap.TOO_LARGE_PART, id="a long address"
        ),
    ],
)
def test_xml_that_is_not_read_is_a_gap(part: bytes, expected: ReadGap) -> None:
    package = with_core(excel(), "")
    package.parts["docProps/core.xml"] = part

    assert gaps(package.build()) == {expected}


def test_deep_xml_stops_at_a_limit_and_keeps_what_came_before(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    creator = f"<dc:creator>{OWNER}</dc:creator>"
    depth = 40
    monkeypatch.setattr(office_xml, "MAX_DEPTH", depth)

    def deep(levels: int) -> bytes:
        return with_core(excel(), creator + "<cp:a>" * levels + "</cp:a>" * levels).build()

    # The element around them counts too.
    assert gaps(deep(depth - 1)) == set()
    assert gaps(deep(depth)) == {ReadGap.TOO_LARGE_PART}
    assert found(deep(depth))["person"] == [("dc:creator", OWNER)]


def test_a_crowd_of_custom_properties_does_not_push_out_the_author() -> None:
    package = with_core(excel(), f"<dc:creator>{'Zebedee ' * 30}</dc:creator>")
    names = (f'<op:property name="{n}"><vt:i4>1</vt:i4></op:property>' for n in range(30_000))
    package.add(
        "docProps/custom.xml",
        xml(f"<op:Properties>{''.join(names)}</op:Properties>"),
        "application/vnd.openxmlformats-officedocument.custom-properties+xml",
        by="http://schemas.openxmlformats.org/officeDocument/2006/relationships/custom-properties",
    )

    raw = package.build()

    assert gaps(raw) == {ReadGap.TOO_MUCH_METADATA}
    assert [field for field, _ in found(raw)["person"]] == ["dc:creator"]


def test_more_observations_than_fit_are_a_gap_and_the_first_are_kept() -> None:
    names = "".join(f"<cp:z{number}/>" for number in range(60_000))

    raw = with_core(excel(), f"<dc:creator>{OWNER}</dc:creator>{names}").build()

    assert gaps(raw) == {ReadGap.TOO_MUCH_METADATA}
    assert found(raw)["person"] == [("dc:creator", OWNER)]


def test_an_empty_element_is_handed_out_once() -> None:
    observed: list[Observation] = []

    parse_xml([b"<a><b/><b/><c/><b/></a>"], office_xml.FieldReader(observed.append))

    assert [observation.field for observation in observed] == ["b", "c", "a"]


def test_a_value_that_repeats_takes_room_once() -> None:
    title = "<dc:title>Bridge costs</dc:title>"

    raw = with_core(excel(), title * 60_000).build()

    assert gaps(raw) == set()
    assert found(raw) == {"free_text": [("dc:title", "Bridge costs")]}


def test_many_parts_and_long_xml_are_read_in_reasonable_time() -> None:
    package = excel()
    for number in range(2, 1500):
        package.add(
            f"xl/worksheets/sheet{number}.xml",
            xml("<x:worksheet/>"),
            f"{VND}spreadsheetml.worksheet+xml",
            by=f"{OPEN_XML}worksheet",
            source=WORKBOOK,
        )
    pieces = "<x:r><x:t>a</x:t></x:r>" * 40_000
    package.add(
        "xl/comments1.xml",
        xml(f"<x:comments><x:comment><x:text>{pieces}</x:text></x:comment></x:comments>"),
        f"{VND}spreadsheetml.comments+xml",
        by=f"{OPEN_XML}comments",
        source=SHEET,
    )
    raw = package.build()

    started = time.monotonic()
    result = gaps(raw)

    assert result == set()
    # A tenth of a second or two here. Work that grows with the square takes minutes.
    assert time.monotonic() - started < 10


def test_changed_bytes_never_stop_the_inspector() -> None:
    raw = example_workbook()
    # The same bytes in every run, so that a failure can be repeated.
    chance = random.Random(8)  # noqa: S311 # nothing here is a secret

    for _ in range(300):
        changed = bytearray(raw)
        for _ in range(chance.randint(1, 4)):
            changed[chance.randrange(4, len(changed))] = chance.randrange(256)

        assert not is_clean(bytes(changed))


def test_a_word_file_has_its_properties_and_its_template_read() -> None:
    package = with_core(word(), f"<dc:creator>{OWNER}</dc:creator>").link(
        f"{OPEN_XML}attachedTemplate",
        "file:///C:\\Users\\zquorn\\memo.dotx",
        source="word/settings.xml",
        mode="External",
    )
    package.add(
        "word/settings.xml",
        xml("<w:settings/>"),
        f"{VND}wordprocessingml.settings+xml",
        by=f"{OPEN_XML}settings",
        source="word/document.xml",
    )

    assert found(package.build()) == {
        "person": [("dc:creator", OWNER)],
        "file_name": [("attachedTemplate", "file:///C:\\Users\\zquorn\\memo.dotx")],
    }
    assert gaps(package.build()) == set()


def test_the_type_of_a_file_is_told_when_every_other_part_is_bad() -> None:
    package = with_core(excel(), "")
    package.parts = dict.fromkeys(package.parts, b"\xff")

    assert read(zip_file(*package.entries())).file_type.value == "excel"  # pyright: ignore[reportOptionalMemberAccess] # a None fails the test
    assert ReadGap.DAMAGED in gaps(package.build())
