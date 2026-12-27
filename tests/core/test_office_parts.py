import pytest

from exposure_check.core.file_read import ReadGap
from exposure_check.core.file_type import FileType
from exposure_check.core.office_parts import (
    CONTENT_TYPES,
    MAIN_TYPES,
    PartReading,
    UnknownPartError,
    is_usual_name,
    meaning_of_content_type,
    meaning_of_relationship,
    relationship_name,
)

VND = "application/vnd.openxmlformats-officedocument."
OPEN_XML = "http://schemas.openxmlformats.org/officeDocument/2006/relationships/"


@pytest.mark.parametrize(
    ("content_type", "expected"),
    [
        (f"{VND}extended-properties+xml", PartReading.FIELDS),
        (f"{VND}spreadsheetml.comments+xml", PartReading.FIELDS),
        (f"{VND}presentationml.slide+xml", PartReading.SLIDE),
        (f"{VND}spreadsheetml.sheet.main+xml", PartReading.WORKBOOK),
        (f"{VND}SpreadsheetML.Worksheet+XML", None),
        (f"{VND}wordprocessingml.comments+xml", ReadGap.WORD_REVISIONS),
        (f"{VND}presentationml.notesSlide+xml", ReadGap.SPEAKER_NOTES),
        ("image/png", ReadGap.MEDIA),
    ],
)
def test_a_content_type_says_how_a_part_is_treated(
    content_type: str, expected: PartReading | ReadGap | None
) -> None:
    assert meaning_of_content_type(content_type) == expected


@pytest.mark.parametrize("content_type", ["", "application/x-quill", "image/png; note=Mabel"])
def test_a_content_type_that_is_not_in_the_table_raises(content_type: str) -> None:
    with pytest.raises(UnknownPartError):
        meaning_of_content_type(content_type)


def test_a_relationship_that_is_not_in_the_table_raises() -> None:
    with pytest.raises(UnknownPartError):
        meaning_of_relationship("http://quornshire.example/a", FileType.EXCEL)


def test_every_main_type_has_a_meaning() -> None:
    assert set(MAIN_TYPES) <= set(CONTENT_TYPES)


@pytest.mark.parametrize(
    ("address", "expected"),
    [
        (f"{OPEN_XML}worksheet", "worksheet"),
        ("http://schemas.openxmlformats.org/officedocument/2006/relationships/image", "image"),
        ("http://purl.oclc.org/ooxml/officeDocument/relationships/comments", "comments"),
        (
            "http://purl.oclc.org/ooxml/officeDocument/relationships/extendedProperties",
            "extended-properties",
        ),
        (
            "http://purl.oclc.org/ooxml/officeDocument/relationships/metadata/core-properties",
            "metadata/core-properties",
        ),
        (f"{OPEN_XML}zebedee", f"{OPEN_XML}zebedee"),
    ],
)
def test_the_usual_and_the_strict_address_have_one_name(address: str, expected: str) -> None:
    assert relationship_name(address) == expected


@pytest.mark.parametrize(
    ("name", "file_type", "expected"),
    [
        ("docProps/app.xml", FileType.WORD, True),
        ("xl/worksheets/sheet12.xml", FileType.EXCEL, True),
        ("ppt/slides/slide1.xml", FileType.EXCEL, False),
        ("xl/worksheets/costs.xml", FileType.EXCEL, False),
        ("xl/worksheets/sheet1.xml/quorn", FileType.EXCEL, False),
        ("xl/worksheets/sheet12345678.xml", FileType.EXCEL, False),
    ],
)
def test_only_a_name_that_a_program_gives_by_itself_is_usual(
    name: str, file_type: FileType, expected: bool
) -> None:
    assert is_usual_name(name, file_type) is expected
