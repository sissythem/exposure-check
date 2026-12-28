import pytest

from exposure_check.core.field_table import FileCategoryKey
from exposure_check.core.field_tables import FIELDS
from exposure_check.core.file_read import (
    MetadataKind,
    Observation,
    Value,
    ValueForm,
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
        (MetadataKind.XMP, "crs:LensProfileMatchKeyExifModel", FileCategoryKey.DEVICE),
        (MetadataKind.XMP, "crs:NegativeCachePath", FileCategoryKey.FILE_NAME),
        (MetadataKind.XMP, "xmpMM:SaveID", FileCategoryKey.IDENTIFIER),
        (MetadataKind.XMP, "xmpMM:DerivedFrom", FileCategoryKey.FILE_NAME),
        (MetadataKind.PNG, "iTXt/language", FileCategoryKey.FREE_TEXT),
        (MetadataKind.EXIF, "CompositeImageExposureTimes", None),
        (MetadataKind.XMP, "plus:CreditLineRequired", None),
        (MetadataKind.XMP, "mwg-rs:Type", None),
        (MetadataKind.CUSTOM_PROPERTY, "Asked by Mabel", FileCategoryKey.FREE_TEXT),
        (MetadataKind.LINK, "attachedTemplate", FileCategoryKey.FILE_NAME),
        (MetadataKind.LINK, "other", FileCategoryKey.FILE_NAME),
        (MetadataKind.WORKBOOK, "x15ac:absPath@url", FileCategoryKey.FILE_NAME),
        (MetadataKind.ZIP, "date", FileCategoryKey.TIME),
        (MetadataKind.OFFICE_PROPERTY, "ep:Words", None),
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
        (MetadataKind.XMP, "crs:Owner"),
        (MetadataKind.PART, "xl/worksheets/Zebedee.xml"),
        (MetadataKind.PACKAGE, "application/x-quill"),
        (MetadataKind.ZIP, "extra 0x5455"),
        (MetadataKind.OFFICE_PROPERTY, "cp:zebedee"),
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
    blank = [_field("CameraOwnerName", " \0 "), _field("Artist", "\t")]

    assert judge(blank) == ((), None)


def test_a_field_is_shown_once_for_each_of_its_values() -> None:
    (finding,), unknown = judge([_field("Artist", name) for name in ("a", "b", "a")])

    assert [field.value.shown for field in finding.fields] == ["a", "b"]
    assert unknown is None


@pytest.mark.parametrize(("name", "limit"), [("Software", 20), ("Artist", 100)])
def test_so_many_fields_are_shown_and_all_are_counted(name: str, limit: int) -> None:
    (finding,), _ = judge([_field(name, str(number)) for number in range(limit + 5)])

    assert (len(finding.fields), finding.total_fields) == (limit, limit + 5)
    assert finding.fields_left_out == 5


def test_a_new_value_comes_before_one_that_was_shown_under_another_name() -> None:
    dates = [
        _field(name, str(number))
        for number in range(15)
        for name in ("DateTime", "DateTimeOriginal")
    ]

    (finding,), _ = judge(dates)

    shown = [(field.field, field.value.shown) for field in finding.fields]
    # Every value, and what still fits of the rest, in the order of the file.
    assert {value for _, value in shown} == {str(number) for number in range(15)}
    assert shown[:11:2] == [("DateTime", str(number)) for number in range(6)]
    assert shown[1] == ("DateTimeOriginal", "0")
    assert shown[-1] == ("DateTime", "14")
    assert (len(shown), finding.total_fields) == (20, 30)


def test_custom_properties_with_one_value_are_told_apart_by_their_names() -> None:
    same = [_field(str(n), "Yes", MetadataKind.CUSTOM_PROPERTY) for n in range(18)]
    titles = [_field("dc:title", str(n), MetadataKind.OFFICE_PROPERTY) for n in range(10)]

    (finding,), _ = judge([*same, *titles])

    assert [field.field for field in finding.fields[:18]] == [str(n) for n in range(18)]


def test_ten_unknown_fields_are_named_once_each_and_all_are_counted() -> None:
    fields = [
        Observation(MetadataKind.EXIF, f"0x{number:04x}", bytes_value(1)) for number in range(12)
    ]

    findings, unknown = judge([*fields, *fields])

    assert findings == ()
    assert unknown is not None
    assert (unknown.total, unknown.names_left_out) == (12, 2)
    assert unknown.names[0] == FieldName(MetadataKind.EXIF, "0x0000")


def test_an_unknown_field_is_named_even_when_it_is_empty() -> None:
    _, unknown = judge([_field("Zebedee Quorn", "", MetadataKind.PNG_TEXT)])

    assert unknown is not None
    assert unknown.names == (FieldName(MetadataKind.PNG_TEXT, "Zebedee Quorn"),)


@pytest.mark.parametrize(
    ("kind", "field", "value"),
    [
        (MetadataKind.EXIF, "ExifVersion", "0232"),
        (MetadataKind.EXIF, "InteropIndex", "R98"),
        (MetadataKind.EXIF, "GPSImgDirectionRef", "T"),
        (MetadataKind.XMP, "xmp:Rating", "-1"),
        (MetadataKind.XMP, "xmpRights:Marked", "True"),
        (MetadataKind.XMP, "dc:format", "image/jpeg"),
        (MetadataKind.XMP, "tiff:XResolution", "720000/10000"),
        (MetadataKind.XMP, "crs:WhiteBalance", "As Shot"),
        (MetadataKind.XMP, "crs:ToneCurvePV2012", "255, 255"),
        (MetadataKind.XMP, "crs:Dabs", "d 0.501465 0.391602"),
        (MetadataKind.XMP, "plus:CreditLineRequired", "http://ns.useplus.org/ldf/vocab/CR-NRQ"),
        (MetadataKind.XMP, "mwg-rs:Type", "Face"),
        (MetadataKind.XMP, "stArea:unit", "normalized"),
        (MetadataKind.OFFICE_PROPERTY, "ep:ScaleCrop", "false"),
        (MetadataKind.OFFICE_PROPERTY, "xsi:type", "dcterms:W3CDTF"),
        (MetadataKind.COMMENT, "x:color@rgb", "FF112233"),
        (MetadataKind.COMMENT, "mc:Ignorable", "x14ac xr xr2 xr3"),
        (MetadataKind.COMMENT, "p188:cm@status", "resolved"),
        (MetadataKind.COMMENT, "p188:reply@status", "active"),
        (MetadataKind.COMMENT, "tc:threadedComment@ref", "XFD1048576"),
        (MetadataKind.COMMENT, "tc:person@providerId", "Windows Live"),
        (MetadataKind.COMMENT, "x:sz@val", "10.5"),
        (MetadataKind.PACKAGE, "rel:Relationship@Id", "rId12"),
        (MetadataKind.PACKAGE, "rel:Relationship@Id", "R0123456789abcdef"),
    ],
)
def test_a_setting_that_holds_what_it_is_for_is_harmless(
    kind: MetadataKind, field: str, value: str
) -> None:
    assert judge([_field(field, value, kind)]) == ((), None)


@pytest.mark.parametrize(
    "observation",
    [
        _field("Compression", "Zebedee Quorn"),
        _field("xmp:Rating", "Zebedee Quorn", MetadataKind.XMP),
        _field("crs:Exposure2012", "Zebedee Quorn", MetadataKind.XMP),
        _field("crs:ToneCurve", "1" * 300 + "Zebedee Quorn", MetadataKind.XMP),
        Observation(MetadataKind.EXIF, "FileSource", bytes_value(26)),
        _field("ep:Words", "Zebedee Quorn", MetadataKind.OFFICE_PROPERTY),
        # A word that a photo's settings may hold means nothing here.
        _field("ep:Words", "Face", MetadataKind.OFFICE_PROPERTY),
        _field("rel:Relationship@Id", "rIdZebedee", MetadataKind.PACKAGE),
        _field("mc:Ignorable", "zebedee", MetadataKind.COMMENT),
        # What is shown fits the shape, and the rest is not shown.
        _field("mc:Ignorable", "xr2 " * 75 + "zebedee", MetadataKind.COMMENT),
        _field("cp:coreProperties", "Zebedee Quorn", MetadataKind.OFFICE_PROPERTY),
        *(
            _field(name, "Zebedee", MetadataKind.COMMENT)
            for name in (
                "x:color@rgb",
                "p188:cm@status",
                "p188:reply@status",
                "tc:threadedComment@ref",
                "tc:person@providerId",
                "p188:author@providerId",
                "p15:presenceInfo@providerId",
            )
        ),
        # Too long for a number that a program would write.
        _field("ep:Words", "1" * 21, MetadataKind.OFFICE_PROPERTY),
        _field("x:sz@val", "0." + "1" * 21, MetadataKind.COMMENT),
    ],
)
def test_a_setting_that_holds_anything_else_is_named_as_not_checked(
    observation: Observation,
) -> None:
    findings, unknown = judge([observation])

    assert findings == ()
    assert unknown is not None
    assert unknown.names == (FieldName(observation.kind, observation.field),)


def test_data_is_expected_only_where_the_format_has_it() -> None:
    fields = ("CFAPattern", "StripOffsets", "JPEGTables")

    assert judge([Observation(MetadataKind.EXIF, field, bytes_value(500)) for field in fields]) == (
        (),
        None,
    )


@pytest.mark.parametrize(
    "observation",
    [
        Observation(
            MetadataKind.PREVIEW, "Picture after the first", Value(ValueForm.PIXELS, "4x3", 3)
        ),
        _field("Artist", "Z" * 301),
        Observation(MetadataKind.EXIF, "ImageUniqueID", bytes_value(16)),
    ],
    ids=["pictures of one size", "texts with one start", "data of one length"],
)
def test_two_fields_that_may_differ_are_both_counted(observation: Observation) -> None:
    (finding,), _ = judge([observation, observation])

    assert finding.total_fields == 2


def test_two_unknown_names_that_were_cut_are_both_counted() -> None:
    _, unknown = judge([_field("Z" * 300, kind=MetadataKind.PNG_TEXT)] * 2)

    assert unknown is not None
    assert unknown.total == 2
