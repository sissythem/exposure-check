"""What a workbook, its sheets and a presentation give away beside their content."""

from collections.abc import Callable

import pytest
from inspecting import found, gaps, is_clean, unknown
from office_files import (
    OPEN_XML,
    OWNER,
    PRESENTATION,
    SHEET,
    VND,
    WORKBOOK,
    Package,
    excel,
    powerpoint,
    xml,
)

from exposure_check.core.file_read import MetadataKind, ReadGap
from exposure_check.core.office_fields import OFFICE_FIELDS

MAIL = "Mail ida@quornshire.example"
ACCOUNT = "O:WDG:WDD:(A;;CC;;;S-1-5-21-1-2-3-1001)"


def _sheet(content: str) -> Package:
    package = excel()
    package.parts[SHEET] = xml(f"<x:worksheet>{content}</x:worksheet>")
    return package


def _presentation(content: str) -> Package:
    package = powerpoint()
    package.parts[PRESENTATION] = xml(f"<p:presentation>{content}</p:presentation>")
    return package


BUILDERS: dict[MetadataKind, Callable[[str], Package]] = {
    MetadataKind.WORKBOOK: excel,
    MetadataKind.SHEET: _sheet,
    MetadataKind.PRESENTATION: _presentation,
}


@pytest.mark.parametrize(
    ("kind", "field"),
    [
        (kind, field)
        for kind in BUILDERS
        for field, category in OFFICE_FIELDS[kind].items()
        if category is not None and not field.startswith("xml-")
    ],
)
def test_every_field_of_the_table_is_found_where_it_stands(kind: MetadataKind, field: str) -> None:
    element, _, attribute = field.partition("@")
    # What goes with a link counts only with an account in it.
    value = MAIL if element == "x:hyperlink" else OWNER
    content = f'<{element} {attribute}="{value}"/>' if attribute else f"<{element}>Z</{element}>"

    raw = BUILDERS[kind](content).build()

    ((key, fields),) = found(raw).items()
    assert key == OFFICE_FIELDS[kind][field]
    assert fields == [(field, value if attribute else "Z")]
    assert unknown(raw) == []


@pytest.mark.parametrize("attribute", ["tooltip", "location", "display"])
def test_an_account_beside_a_link_in_a_sheet_is_found(attribute: str) -> None:
    raw = _sheet(f'<x:hyperlink ref="A1" {attribute}="{MAIL}"/>').build()

    assert found(raw) == {"free_text": [(f"x:hyperlink@{attribute}", MAIL)]}


def test_the_place_and_the_tip_of_an_ordinary_link_in_a_sheet_are_no_finding() -> None:
    link = '<x:hyperlink ref="A1" location="Costs!A1" tooltip="Ida" display="The report"/>'

    assert is_clean(_sheet(link).build())


def test_a_sheet_gives_who_made_a_scenario_and_which_accounts_may_edit_a_range() -> None:
    raw = _sheet(
        "<x:sheetData/><x:protectedRanges>"
        f'<x:protectedRange sqref="A1" name="Budget" securityDescriptor="{ACCOUNT}"/>'
        f"<x:protectedRange><x:securityDescriptor>{ACCOUNT}2</x:securityDescriptor>"
        '</x:protectedRange></x:protectedRanges><x:scenarios current="0"><x:scenario name="Cut"'
        f' count="1" user="{OWNER}" comment="Created by {OWNER}"><x:inputCells r="A1" val="85"/>'
        "</x:scenario></x:scenarios>"
    ).build()

    assert found(raw) == {
        "person": [("x:scenario@user", OWNER)],
        "identifier": [
            ("x:protectedRange@securityDescriptor", ACCOUNT),
            ("x:securityDescriptor", f"{ACCOUNT}2"),
        ],
        "free_text": [
            ("x:protectedRange@name", "Budget"),
            ("x:scenario@name", "Cut"),
            ("x:scenario@comment", f"Created by {OWNER}"),
            ("x:inputCells@val", "85"),
        ],
    }
    assert unknown(raw) == []


@pytest.mark.parametrize("inner", ["x:b", "x:securityDescriptor"])
def test_a_text_that_is_split_by_another_element_is_kept_whole(inner: str) -> None:
    raw = _sheet(
        f"<x:securityDescriptor>Ask <{inner}>Mabel</{inner}> soon</x:securityDescriptor>"
        "<x:f>Quorn</x:f><x:securityDescriptor>Z</x:securityDescriptor>"
    ).build()

    assert found(raw) == {
        "identifier": [("x:securityDescriptor", "Ask Mabel soon"), ("x:securityDescriptor", "Z")]
    }


def test_the_text_and_formulas_of_a_sheet_are_content() -> None:
    raw = _sheet(
        '<x:sheetPr codeName="Sheet1"/><x:sheetData><x:row r="1"><x:c r="A1" t="str">'
        f"<x:f>UPPER(B1)</x:f><x:v>{OWNER}</x:v></x:c></x:row></x:sheetData>"
    ).build()

    assert is_clean(raw)


@pytest.mark.parametrize("root", ["x:worksheet", "x:chartsheet", "x:dialogsheet"])
def test_each_kind_of_sheet_is_read(root: str) -> None:
    kind = root.partition(":")[2]
    package = excel().add(
        f"xl/{kind}s/sheet7.xml",
        xml(f'<{root}><x:webPublishItem title="Costs"/></{root}>'),
        f"{VND}spreadsheetml.{kind}+xml",
        by=f"{OPEN_XML}{kind}",
        source=WORKBOOK,
    )

    assert found(package.build()) == {"free_text": [("x:webPublishItem@title", "Costs")]}
    assert unknown(package.build()) == []


@pytest.mark.parametrize("kind", BUILDERS)
def test_comments_in_the_xml_of_content_that_is_read_are_findings(kind: MetadataKind) -> None:
    raw = BUILDERS[kind]("<!--Ask Mabel--><?quorn Ask Zebedee?>").build()

    assert found(raw) == {
        "free_text": [("xml-comment", "Ask Mabel"), ("xml-instruction", "quorn Ask Zebedee")]
    }


@pytest.mark.parametrize(
    ("build", "part", "kind"),
    [
        (excel, WORKBOOK, MetadataKind.WORKBOOK),
        (excel, SHEET, MetadataKind.SHEET),
        (powerpoint, PRESENTATION, MetadataKind.PRESENTATION),
    ],
)
def test_a_part_that_holds_something_else_than_its_type_says_is_named(
    build: Callable[[], Package], part: str, kind: MetadataKind
) -> None:
    package = build()
    package.parts[part] = xml(f"<x:comments><x:author>{OWNER}</x:author></x:comments>")

    assert unknown(package.build()) == [(kind, "x:comments")]


def test_a_presentation_gives_the_names_of_its_sections_and_shows() -> None:
    def presentation(section: str) -> bytes:
        return _presentation(
            f'<p:custShowLst><p:custShow name="For {OWNER}" id="0"/></p:custShowLst><p:extLst>'
            f'<p:ext uri="Z"><p14:sectionLst><p14:section name="{section}"/></p14:sectionLst>'
            "</p:ext></p:extLst>"
        ).build()

    show = ("p:custShow@name", f"For {OWNER}")

    assert found(presentation("Ask Mabel")) == {
        "free_text": [show, ("p14:section@name", "Ask Mabel")]
    }
    # PowerPoint gives this name by itself.
    assert found(presentation("Default Section")) == {"free_text": [show]}


def test_only_a_section_has_a_name_that_a_program_gives() -> None:
    raw = _sheet('<x:scenario name="Default Section"/>').build()

    assert found(raw) == {"free_text": [("x:scenario@name", "Default Section")]}


def test_a_sheet_that_is_not_read_to_its_end_is_a_gap() -> None:
    package = excel()
    package.parts[SHEET] = b"<!DOCTYPE a><a/>"

    assert gaps(package.build()) == {ReadGap.REFUSED_XML}


def test_two_attributes_with_one_name_of_ours_are_both_kept() -> None:
    usual = "http://schemas.openxmlformats.org/spreadsheetml/2006/main"
    strict = "http://purl.oclc.org/ooxml/spreadsheetml/main"
    package = excel().add(
        "xl/comments1.xml",
        f'<a:comments xmlns:a="{usual}" xmlns:b="{strict}" a:text="Quorn" b:text="Z"/>'.encode(),
        f"{VND}spreadsheetml.comments+xml",
        by=f"{OPEN_XML}comments",
        source=SHEET,
    )

    assert found(package.build()) == {"free_text": [("x:text", "Quorn"), ("x:text", "Z")]}
