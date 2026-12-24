import json
from typing import Any

import pytest

from exposure_check.core.file_read import (
    FileRead,
    Inspection,
    MetadataKind,
    Observation,
    ReadGap,
    ResultFormatError,
    Value,
    ValueForm,
    bytes_value,
    encode_result,
    encoded_length,
    parse_result,
    text_value,
)
from exposure_check.core.file_type import FileType

ARTIST = Observation(MetadataKind.EXIF, "Artist", text_value("Zebedee \U0001f4f7 Quorn\x1b"))
READ = FileRead(
    FileType.JPEG,
    Inspection(
        (
            ARTIST,
            Observation(MetadataKind.EXIF, "CFAPattern", bytes_value(8)),
            Observation(MetadataKind.GPS, "position", Value(ValueForm.NUMBERS, "51.5, -0.125", 12)),
            Observation(
                MetadataKind.PREVIEW, "Thumbnail in EXIF", Value(ValueForm.PIXELS, "4x3", 3)
            ),
        ),
        (ReadGap.DAMAGED, ReadGap.MAKER_NOTES),
    ),
)


@pytest.mark.parametrize(
    "read",
    [READ, FileRead(FileType.PNG, Inspection((), ())), FileRead(FileType.PDF), FileRead(None)],
    ids=["found", "nothing found", "no inspector", "no type"],
)
def test_a_result_survives_the_way_to_the_main_process(read: FileRead) -> None:
    assert parse_result(encode_result(read)) == read


def test_the_length_of_an_observation_is_what_it_adds_to_the_result() -> None:
    none, one, two = (
        len(encode_result(FileRead(FileType.PNG, Inspection((ARTIST,) * count, ()))))
        for count in range(3)
    )

    assert encoded_length(ARTIST) == two - one >= one - none


FIELD: dict[str, object] = {
    "kind": "exif",
    "field": "Artist",
    "form": "text",
    "value": "Zebedee",
    "length": 7,
}


def _result(**changes: object) -> dict[str, Any]:
    return {"type": "png", "inspection": {"observations": [FIELD | changes], "gaps": []}}


def test_the_result_the_cases_below_change_is_a_good_one() -> None:
    assert parse_result(json.dumps(_result()).encode()).inspection is not None


@pytest.mark.parametrize(
    "result",
    [
        pytest.param({"type": "png"}, id="no inspection"),
        pytest.param({"type": "png", "inspection": []}, id="inspection is a list"),
        pytest.param({"type": "png", "inspection": {"observations": []}}, id="no gaps"),
        pytest.param(_result() | {"type": None}, id="inspected without a type"),
        pytest.param(
            {"type": "png", "inspection": {"observations": {}, "gaps": []}}, id="not a list"
        ),
        pytest.param(
            {"type": "png", "inspection": {"observations": [], "gaps": ["Zebedee"]}}, id="odd gap"
        ),
        pytest.param(
            {"type": "png", "inspection": {"observations": [], "gaps": ["damaged"] * 2}},
            id="a gap twice",
        ),
        pytest.param(_result(more=1), id="a key too many"),
        pytest.param(_result(kind="iptc"), id="a kind we do not have"),
        pytest.param(_result(field=""), id="no name"),
        pytest.param(_result(field="a" * 301), id="a long name"),
        pytest.param(_result(field=1), id="a name that is a number"),
        pytest.param(_result(value=None), id="no value"),
        pytest.param(_result(length=True, value="Z"), id="a length that is a bool"),
        pytest.param(_result(length=7.0), id="a length that is a float"),
        pytest.param(_result(length=8), id="a short text that claims to be cut"),
        pytest.param(_result(value="Z" * 301, length=301), id="a text that is not cut"),
        pytest.param(_result(form="bytes"), id="bytes with a value"),
        pytest.param(_result(form="bytes", value="", length=-1), id="less than no bytes"),
        pytest.param(_result(form="numbers"), id="numbers that are words"),
        pytest.param(_result(form="numbers", value="1\n", length=2), id="numbers and a line end"),
        pytest.param(_result(form="numbers", value="1" * 521, length=521), id="a long number"),
        pytest.param(_result(form="pixels", value="4 by 3", length=6), id="pixels in words"),
        pytest.param(_result(form="colour"), id="a form we do not have"),
    ],
)
def test_a_result_of_any_other_shape_is_refused_without_quoting_it(result: object) -> None:
    with pytest.raises(ResultFormatError) as caught:
        parse_result(json.dumps(result).encode())

    assert "Zebedee" not in str(caught.value)
