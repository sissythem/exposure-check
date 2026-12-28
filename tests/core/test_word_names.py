"""Which names in a Word file a program gives by itself, and which a person must have."""

import pytest

from exposure_check.core.word_fields import TEXT_FIELDS
from exposure_check.core.word_names import (
    BOOKMARK_SHAPES,
    is_placeholder,
    is_program_bookmark,
    is_written_by_programs,
)
from exposure_check.core.word_settings import SETTING_FIELDS

# For each shape, names that programs give and names that only start like one.
_BOOKMARKS = {
    "the last place edited": ("_GoBack", "_GoBack Ida"),
    "the top of the page": ("_top", "_topIda"),
    "contents, references and links": (
        "_Toc216812345 _TOC_1 _Ref216812345 _Hlk1 _Hlt1 _MON_1412345678",
        "_TocJaneDoe _Ref",
    ),
    "pasted text": ("OLE_LINK1", "OLE_LINKida OLE_LINK6912345678"),
    "pictures of a list": ("_PictureBullets", "_PictureIda"),
    "an e-mail": ("_MailAutoSig _MailOriginal _MailEndCompose", "_MailIda"),
    "notes": ("_ftn1 _ftnref1 _edn1 _ednref12", "_ftnida"),
    "comments on a web page": ("_msoanchor_1 _msocom_12", "_msocom_Ida"),
    "compared versions": ("_DV_M1 _DV_C12 _DV_X3", "_DV_Ida"),
    "a numbered bookmark": ("bookmark1 _bookmark12", "bookmarkIda"),
    "a heading of Google": ("_heading=h.gjdgxs", "_heading=h.ida _heading=h.AskIdaNow"),
    "a bookmark of Google": ("_bookmark=id.abc123 bookmark=kix.abc123", "_bookmark=Ida"),
    "a long number of Google": ("_30j0zll", "_fennel1 _ferrers"),
    "a short number of Google": ("_gjdgxs _a1b2c3", "_fennel _styrby _Ida _smth"),
    "text pasted from Google": (
        "docs-internal-guid-1f2e3d4c-7fff-1a2b-3c4d-5e6f708192a3",
        "docs-internal-guid-Ida",
    ),
    "a mark of LibreOffice": (
        "__RefHeading___Toc1234_567890 __DdeLink__85_123456789 __UnoMark__1_1"
        " __RefNumPara__1_1 __Fieldmark__1_1",
        "__Ida__1_1 __DdeLink__Ida_1",
    ),
    "text moved in LibreOffice": ("move216812345", "moveIda move85"),
}


def test_every_shape_of_a_bookmark_has_examples() -> None:
    assert _BOOKMARKS.keys() == BOOKMARK_SHAPES.keys()


@pytest.mark.parametrize("shape", _BOOKMARKS)
def test_a_bookmark_is_told_by_its_shape(shape: str) -> None:
    by_programs, by_people = _BOOKMARKS[shape]

    for name in [by_programs] if " " not in by_programs else by_programs.split():
        assert is_program_bookmark(name), name
        assert BOOKMARK_SHAPES[shape].fullmatch(name), name
    for name in [by_people] if "GoBack" in by_people else by_people.split():
        assert not is_program_bookmark(name), name


@pytest.mark.parametrize("name", ["AskIda", ""])
def test_any_other_name_is_a_persons(name: str) -> None:
    assert not is_program_bookmark(name)


_PLACEHOLDERS = """
    Click or tap here to enter text.
    Click here to enter text.
    Click or tap to enter a date.
    Click here to enter a date.
    Choose an item.
    Choose a building block.
"""


def test_the_text_of_an_empty_content_control_is_told_from_one_that_somebody_wrote() -> None:
    for text in _PLACEHOLDERS.strip().splitlines():
        assert is_placeholder(text)
        assert not is_placeholder(f"{text.strip()} Ask Ida")


@pytest.mark.parametrize(
    ("field", "usual", "other"),
    [
        ("w:ffData/w:name@val", "Dropdown1", "Surname1"),
        ("w:ffData/w:name@val", "Kontrollkästchen1", "TextIda"),
        ("w:tag@val", "goog_rdk_1", "goog_ida"),
        ("w:listItem@displayText", "Choose an item.", "Ida"),
        ("w:listItem@value", "Choose an item.", "Ida"),
        ("w:docPart@val", "DefaultPlaceholder_-1854013440", "DefaultPlaceholder_Ida"),
        ("w:docPartPr/w:name@val", "DefaultPlaceholder_-1854013440", "Ida"),
        ("w:docPartCategory@val", "Built-In", "Quorn"),
        ("w:smartTag@uri", "urn:schemas-microsoft-com:office:smarttags", "schemas-quorn"),
        ("w:attr@name", "ProductID", "Ida"),
        ("w:attr@val", "True", "6912345678"),
        ("w:attr@val", "85", "Fennelwood"),
        (
            "w:dataBinding@prefixMappings",
            "xmlns:ns0='http://purl.org/dc/terms/'",
            "xmlns:ns0='http://purl.org/dc/Ask Ida'",
        ),
        (
            "w:attachedSchema@val",
            "http://schemas.microsoft.com/a",
            "http://schemas.microsoft.com/a b",
        ),
        ("w:smartTagType@name", "place", "Ida"),
        ("w:smartTagType@url", "http://www.microsoft.com", "http://www.quorn.com"),
        ("w:autoCaption@caption", "Table", "Ida"),
        ("w:autoCaption@name", "Excel.Sheet.12", "Ida"),
        ("w:clickAndTypeStyle@val", "BodyText", "Ida"),
        ("w:bookmarkStart@name", "Check1", "Ida"),
        ("w:tag@val", "goog_rdk_12", "ida"),
        ("w:docPart@val", "3B0C1D2E4F504A618B7293A4B5C6D7E8", "Ida"),
        ("w:category/w:name@val", "General", "Quornshire"),
        ("w:smartTag@element", "PersonName", "Informant"),
        ("w:attr@val", "2026", "Ida"),
        ("w:hyperlink@tgtFrame", "_blank", "_ida"),
        (
            "w:dataBinding@xpath",
            "/ns1:coreProperties[1]/ns0:title[1]",
            "/ns1:coreProperties[1]/ns0:Ida[1]",
        ),
        (
            "w:dataBinding@prefixMappings",
            "xmlns:ns0='http://purl.org/dc/elements/1.1/' ",
            "xmlns:ns0='urn:quornshire' ",
        ),
        ("w:caption@name", "Figure", "Informant"),
        ("w:mappedName@val", "Last Name", "Informant"),
        ("m:mathFont@val", "Cambria Math", "Quorn Math"),
    ],
)
def test_only_the_usual_value_of_a_field_is_a_programs_own(
    field: str, usual: str, other: str
) -> None:
    assert field in TEXT_FIELDS | SETTING_FIELDS
    assert is_written_by_programs(field, usual)
    assert not is_written_by_programs(field, other)
