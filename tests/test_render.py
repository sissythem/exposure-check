import json

import pytest

from exposure_check.core.draft import CATEGORIES, Place
from exposure_check.core.report import (
    DraftGap,
    DraftNotChecked,
    DraftReport,
    FileGap,
    FileReport,
    Report,
    ReportedFinding,
    ReportedPassage,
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
