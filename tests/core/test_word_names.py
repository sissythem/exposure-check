"""Which names in a Word file a program gives by itself, and which a person must have."""

import pytest

from exposure_check.core.word_fields import TEXT_FIELDS
from exposure_check.core.word_names import (
    is_program_bookmark,
    is_written_by_programs,
)
from exposure_check.core.word_settings import SETTING_FIELDS


@pytest.mark.parametrize(
    ("name", "expected"),
    [
        ("_GoBack", True),
        ("_Toc216812345", True),
        ("_Ref216812345", True),
        ("_Hlk216812345", True),
        ("_MON_1412345678", True),
        ("OLE_LINK1", True),
        ("_heading=h.gjdgxs", True),
        ("_gjdgxs", True),
        ("_30j0zll", True),
        ("__RefHeading___Toc1234_567890", True),
        ("__DdeLink__85_123456789", True),
        ("move216812345", True),
        ("_TocJaneDoe", False),
        ("_Ref", False),
        ("OLE_LINKida", False),
        ("_heading=h.Ask Ida", False),
        ("_fennel", False),
        ("moveIda", False),
        ("AskIda", False),
        ("", False),
    ],
)
def test_a_bookmark_is_told_by_its_shape(name: str, expected: bool) -> None:
    assert is_program_bookmark(name) is expected


@pytest.mark.parametrize(
    ("field", "usual", "other"),
    [
        ("w:ffData/w:name@val", "Dropdown1", "Surname1"),
        ("w:bookmarkStart@name", "Check1", "Ida"),
        ("w:tag@val", "goog_rdk_12", "ida"),
        ("w:docPart@val", "3B0C1D2E4F504A618B7293A4B5C6D7E8", "Ida"),
        ("w:category/w:name@val", "General", "Quornshire"),
        ("w:smartTag@element", "PersonName", "Informant"),
        ("w:attr@val", "2026", "Ida"),
        ("w:hyperlink@tgtFrame", "_blank", "Ida"),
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
