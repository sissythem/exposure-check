import pytest

from exposure_check.core.file_read import ReadGap
from exposure_check.core.file_type import FileType
from exposure_check.core.office_names import is_usual_name
from exposure_check.core.office_parts import (
    CONTENT_TYPES,
    MAIN_TYPES,
    PartReading,
    UnknownPartError,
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
        (f"{VND}presentationml.presentation.main+xml", PartReading.PRESENTATION),
        (f"{VND}SpreadsheetML.Worksheet+XML", PartReading.SHEET),
        (f"{VND}spreadsheetml.chartsheet+xml", PartReading.SHEET),
        (f"{VND}spreadsheetml.dialogsheet+xml", PartReading.SHEET),
        (f"{VND}spreadsheetml.styles+xml", None),
        ("application/vnd.ms-excel.threadedcomments+xml", PartReading.FIELDS),
        ("application/vnd.ms-excel.person+xml", PartReading.FIELDS),
        ("application/vnd.ms-excel.slicerCache+xml", ReadGap.COPIED_DATA),
        ("application/vnd.ms-excel.timelineCache+xml", ReadGap.COPIED_DATA),
        ("application/vnd.ms-excel.rdrichvaluewebimage+xml", ReadGap.DATA_CONNECTIONS),
        ("application/vnd.ms-office.documenttasks+xml", ReadGap.SHARED_HISTORY),
        (f"{VND}wordprocessingml.comments+xml", PartReading.WORD),
        (f"{VND}presentationml.notesSlide+xml", ReadGap.SPEAKER_NOTES),
        ("image/png", ReadGap.MEDIA),
        ("application/inkml+xml", ReadGap.MEDIA),
        ("application/vnd.ms-office.intelligence2+xml", ReadGap.ADD_IN_DATA),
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


@pytest.mark.parametrize(
    ("name", "expected"),
    [
        ("worksheet", PartReading.SHEET),
        ("ms:2017/10/relationships/threadedComment", PartReading.FIELDS),
        ("ms:2017/10/relationships/person", PartReading.FIELDS),
        ("ms:2007/relationships/slicerCache", ReadGap.COPIED_DATA),
        ("ms:2011/relationships/timelineCache", ReadGap.COPIED_DATA),
        ("ms:2020/07/relationships/rdRichValueWebImage", ReadGap.DATA_CONNECTIONS),
        ("ms:2019/05/relationships/documenttasks", ReadGap.SHARED_HISTORY),
        ("ms:2020/10/relationships/intelligence", ReadGap.ADD_IN_DATA),
        ("customXmlProps", ReadGap.CUSTOM_XML),
        ("notesSlide", ReadGap.SPEAKER_NOTES),
        ("printerSettings", ReadGap.PRINTER_SETTINGS),
        ("ms:2022/10/relationships/richValueRel", None),
    ],
)
def test_a_relationship_says_how_a_part_is_treated(
    name: str, expected: PartReading | ReadGap | None
) -> None:
    assert meaning_of_relationship(name, FileType.EXCEL) == expected


@pytest.mark.parametrize(
    ("name", "in_excel"),
    [("comments", PartReading.FIELDS), ("officeDocument", None), ("styles", None)],
)
def test_a_relationship_can_lead_to_another_kind_of_part_in_word(
    name: str, in_excel: PartReading | None
) -> None:
    assert meaning_of_relationship(name, FileType.EXCEL) is in_excel
    assert meaning_of_relationship(name, FileType.WORD) is PartReading.WORD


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
        ("xl/worksheets/sheet1234.xml", FileType.EXCEL, True),
        # It could be a date.
        ("xl/worksheets/sheet27126.xml", FileType.EXCEL, False),
        ("ppt/comments/modernComment_1A2B3C4D_0.xml", FileType.POWERPOINT, True),
        ("xl/richData/richValueRel.xml", FileType.EXCEL, True),
    ],
)
def test_only_a_name_that_a_program_gives_by_itself_is_usual(
    name: str, file_type: FileType, expected: bool
) -> None:
    assert is_usual_name(name, file_type) is expected
