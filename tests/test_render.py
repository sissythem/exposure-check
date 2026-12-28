import json

import pytest

from exposure_check.core.draft import CATEGORIES, Place
from exposure_check.core.file_read import (
    FileRead,
    Inspection,
    MetadataKind,
    Observation,
    Value,
    ValueForm,
    bytes_value,
    text_value,
)
from exposure_check.core.file_type import FileType
from exposure_check.core.report import (
    DraftGap,
    DraftNotChecked,
    DraftReport,
    FileGap,
    FileReport,
    Report,
    ReportedFinding,
    ReportedPassage,
    report_file,
)
from exposure_check.render import render_json, render_text, visible


@pytest.mark.parametrize(
    ("text", "expected"),
    [
        pytest.param("a\x1b[2Jb", r"a\x1b[2Jb", id="escape sequence"),
        pytest.param("a\r\n\tb", r"a\r\n\tb", id="line ends and tabs"),
        pytest.param("a\x7fb", r"a\x7fb", id="delete"),
        pytest.param("a\x9b2Jb", r"a\x9b2Jb", id="C1 control"),
        pytest.param("a\u202eb\u2066c", r"a\u202eb\u2066c", id="direction of text"),
        pytest.param("a\u200bb\u200dc\ufeffd", r"a\u200bb\u200dc\ufeffd", id="zero width"),
        pytest.param("a\u2028b\u2029c", r"a\u2028b\u2029c", id="line and paragraph separators"),
        pytest.param("a\udcffb", r"a\udcffb", id="lone surrogate"),
        pytest.param("a\xadb", r"a\xadb", id="soft hyphen"),
        pytest.param("a\ufe0fb\U000e0101c", r"a\ufe0fb\U000e0101c", id="variation selectors"),
        pytest.param("a\u3164b", r"a\u3164b", id="Hangul filler"),
        pytest.param("a\U000e0041b", r"a\U000e0041b", id="tag character"),
    ],
)
def test_characters_that_do_not_show_are_escaped(text: str, expected: str) -> None:
    assert visible(text) == expected


@pytest.mark.parametrize(
    "text", ["10\u00a0km", "10\u202f000", "Café", "Ωμέγα", "रिसाव", "e\u0301", "漏水", "“so”"]
)
def test_spaces_accents_and_other_alphabets_stay_readable(text: str) -> None:
    assert visible(text) == text


def test_a_hostile_file_name_is_escaped_in_text_and_kept_whole_in_ascii_json() -> None:
    path = "memo\x1b[2J\u202e\udcffé.pdf"
    file = FileReport(path=path, file_type=None, not_checked=(FileGap.UNKNOWN_TYPE,))
    report = Report(files=(file,), draft=None)

    as_json = render_json(report)

    assert render_text(report).startswith("memo\\x1b[2J\\u202e\\udcffé.pdf\n")
    assert as_json.isascii()
    assert json.loads(as_json)["files"][0]["path"] == path


def test_a_hostile_draft_path_is_escaped_in_text() -> None:
    draft = DraftNotChecked(path="draft\x1b[2J\u202e.md", reason=DraftGap.NO_MODEL)

    assert render_text(Report(files=(), draft=draft)).startswith("Draft: draft\\x1b[2J\\u202e.md\n")


def test_a_backslash_or_quote_in_a_passage_cannot_pass_for_an_escape_or_its_end() -> None:
    passage = ReportedPassage(text=r'\x1b": line 9', places=(Place(0, 13, 1),), total_places=1)
    finding = ReportedFinding(category=CATEGORIES[0], passages=(passage,))
    draft = DraftReport(
        path="draft.md", part_count=1, findings=(finding,), not_kept=(), not_checked=()
    )

    assert '    "\\\\x1b\\": line 9": line 1\n' in render_text(Report(files=(), draft=draft))


def _image_report(*observations: Observation) -> Report:
    read = FileRead(FileType.PNG, Inspection(observations, ()))
    return Report(files=(report_file("photo.png", read, is_scan=False),), draft=None)


@pytest.mark.parametrize(
    ("kind", "field", "value", "expected"),
    [
        pytest.param(
            MetadataKind.EXIF,
            "Artist",
            text_value('a"\x1b[2J\n  Found: b'),
            r'EXIF Artist: "a\"\x1b[2J\n  Found: b"',
            id="hostile text",
        ),
        pytest.param(
            MetadataKind.EXIF,
            "Artist",
            text_value("a" * 1_234),
            f'EXIF Artist: "{"a" * 300}" (the first 300 of 1,234 characters.'
            " See the file itself for the rest)",
            id="long text",
        ),
        pytest.param(
            MetadataKind.EXIF,
            "ImageUniqueID",
            bytes_value(1_234),
            "EXIF ImageUniqueID: 1,234 bytes of data, not shown",
            id="bytes",
        ),
        pytest.param(
            MetadataKind.GPS,
            "position",
            Value(ValueForm.NUMBERS, "51.5, -0.125", 12),
            "GPS position: 51.5, -0.125",
            id="position",
        ),
        pytest.param(
            MetadataKind.PREVIEW,
            "Thumbnail in EXIF",
            Value(ValueForm.PIXELS, "40x30", 5),
            "Thumbnail in EXIF: 40 by 30 pixels",
            id="picture",
        ),
        pytest.param(
            MetadataKind.PREVIEW,
            "Thumbnail in EXIF",
            bytes_value(0),
            "Thumbnail in EXIF: of unknown size",
            id="picture without a size",
        ),
        pytest.param(
            MetadataKind.EXIF,
            "Artist",
            text_value(f"Z{' ' * 60}Nothing was found{chr(0x2800) * 4}."),
            'EXIF Artist: "Z [60 spaces] Nothing was found [4 spaces] ."',
            id="blanks that wrap",
        ),
    ],
)
def test_a_field_is_shown_by_the_form_of_its_value(
    kind: MetadataKind, field: str, value: Value, expected: str
) -> None:
    assert f"    {expected}\n" in render_text(_image_report(Observation(kind, field, value)))


def test_a_made_up_field_name_cannot_pass_for_a_line_of_ours() -> None:
    name = "x.\n  Nothing was found\x1b[2J"
    report = _image_report(Observation(MetadataKind.PNG_TEXT, name, text_value("y")))

    text = render_text(report)

    assert r'PNG text "x.\n  Nothing was found\x1b[2J".' in text
    assert "\x1b" not in text


def test_fields_past_the_shown_ones_are_counted_in_text_and_json() -> None:
    names = [Observation(MetadataKind.EXIF, "Software", text_value(f"n{n}")) for n in range(22)]
    unknown = [Observation(MetadataKind.EXIF, f"0x{n:04x}", text_value("y")) for n in range(12)]
    report = _image_report(*names, *unknown)

    text = render_text(report)
    (file,) = json.loads(render_json(report))["files"]

    assert "    2 more fields not shown (22 in all). See the file itself for the rest.\n" in text
    assert (
        "12 metadata fields this version does not know,"
        " or whose value it did not expect: EXIF 0x0000, " in text
    )
    assert "EXIF 0x0009, and 2 more.\n" in text
    assert (file["findings"][0]["total_fields"], len(file["findings"][0]["fields"])) == (22, 20)
    assert file["findings"][0]["fields"][0] == {
        "kind": "exif",
        "field": "Software",
        "form": "text",
        "value": "n0",
        "full_length": 2,
    }
    assert (file["not_checked"][0]["total_fields"], len(file["not_checked"][0]["fields"])) == (
        12,
        10,
    )
