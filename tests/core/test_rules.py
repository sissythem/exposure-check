import pytest

from exposure_check.core.field_tables import FIELDS, FileCategoryKey
from exposure_check.core.file_read import (
    MetadataKind,
    Observation,
    bytes_value,
    text_value,
)
from exposure_check.core.rules import FieldName, UnknownFieldError, category_of, judge


def _field(name: str, value: str = "x", kind: MetadataKind = MetadataKind.EXIF) -> Observation:
    return Observation(kind, name, text_value(value))


# One row for each kind of detail, written out so that a change of meaning is seen.
@pytest.mark.parametrize(
    ("kind", "field", "expected"),
    [
        (MetadataKind.GPS, "position", FileCategoryKey.POSITION),
        (MetadataKind.EXIF, "GPSAltitude", FileCategoryKey.POSITION),
        (MetadataKind.XMP, "exif:GPSLatitude", FileCategoryKey.POSITION),
        (MetadataKind.XMP, "Iptc4xmpExt:City", FileCategoryKey.PLACE),
        (MetadataKind.XMP, "mwg-rs:Name", FileCategoryKey.PERSON),
        (MetadataKind.PNG_TEXT, "Author", FileCategoryKey.PERSON),
        (MetadataKind.XMP, "Iptc4xmpCore:CiEmailWork", FileCategoryKey.CONTACT),
        (MetadataKind.EXIF, "LensSerialNumber", FileCategoryKey.SERIAL_NUMBER),
        (MetadataKind.XMP, "aux:SerialNumber", FileCategoryKey.SERIAL_NUMBER),
        (MetadataKind.EXIF, "Model", FileCategoryKey.DEVICE),
        (MetadataKind.XMP, "xmp:CreatorTool", FileCategoryKey.SOFTWARE),
        (MetadataKind.EXIF, "OffsetTime", FileCategoryKey.TIME),
        (MetadataKind.PNG, "tIME", FileCategoryKey.TIME),
        (MetadataKind.XMP, "stRef:documentID", FileCategoryKey.IDENTIFIER),
        (MetadataKind.XMP, "stEvt:action", FileCategoryKey.EDIT_HISTORY),
        (MetadataKind.XMP, "crs:RawFileName", FileCategoryKey.FILE_NAME),
        (MetadataKind.JPEG, "comment", FileCategoryKey.FREE_TEXT),
        (MetadataKind.PREVIEW, "Thumbnail in EXIF", FileCategoryKey.PREVIEW),
        (MetadataKind.EXIF, "ExposureTime", None),
        (MetadataKind.XMP, "crs:Exposure2012", None),
    ],
)
def test_a_field_has_the_category_of_what_it_gives_away(
    kind: MetadataKind, field: str, expected: FileCategoryKey | None
) -> None:
    category = category_of(kind, field)

    assert (category and category.key) == expected


@pytest.mark.parametrize(
    ("kind", "field"),
    [
        (MetadataKind.EXIF, "0xc4a5"),
        (MetadataKind.EXIF, "crs:Exposure2012"),
        (MetadataKind.PNG_TEXT, "author"),
        (MetadataKind.XMP, "dc:Zebedee"),
    ],
)
def test_a_field_that_is_not_in_the_table_raises_and_is_not_named(
    kind: MetadataKind, field: str
) -> None:
    with pytest.raises(UnknownFieldError) as caught:
        category_of(kind, field)

    assert field not in str(caught.value)


def test_every_category_has_a_field() -> None:
    used = {key for table in FIELDS.values() for key in table.values()}

    assert used == {None, *FileCategoryKey}


def test_empty_values_are_no_finding_and_not_unknown() -> None:
    blank = [_field("CameraOwnerName", " \0 "), _field("Made up", ""), _field("Artist", "\t")]

    assert judge(blank) == ((), None)


def test_a_field_is_shown_once_for_each_of_its_values() -> None:
    (finding,), unknown = judge([_field("Artist", name) for name in ("a", "b", "a")])

    assert [field.value.shown for field in finding.fields] == ["a", "b"]
    assert unknown is None


def test_twenty_fields_are_shown_and_all_are_counted() -> None:
    (finding,), _ = judge([_field("Artist", str(number)) for number in range(25)])

    assert (len(finding.fields), finding.total_fields, finding.fields_left_out) == (20, 25, 5)


def test_ten_unknown_fields_are_named_once_each_and_all_are_counted() -> None:
    fields = [
        Observation(MetadataKind.EXIF, f"0x{number:04x}", bytes_value(1)) for number in range(12)
    ]

    findings, unknown = judge([*fields, *fields])

    assert findings == ()
    assert unknown is not None
    assert (unknown.total, unknown.names_left_out) == (12, 2)
    assert unknown.names[0] == FieldName(MetadataKind.EXIF, "0x0000")
