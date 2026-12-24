"""Print the report, as text for a journalist or as JSON for a script.

Both forms carry the same facts. Text from the draft and file names can come
from someone hostile, so the text form escapes every character that does not
show: an escape sequence could move the cursor over a finding, and a character
that reverses text could make a name read as another. JSON is ASCII, which
escapes them all.
"""

import json
import unicodedata
from collections import Counter
from collections.abc import Iterator
from typing import Final

from exposure_check.core.report import (
    DraftNotChecked,
    DraftReport,
    FileReport,
    Report,
    ReportedPassage,
)
from exposure_check.core.wording import (
    DRAFT_READ_IS_ADVISORY,
    NOT_A_CLEARANCE,
    draft_not_checked_text,
    file_not_checked_text,
    file_type_name,
    model_error_text,
    part_not_checked_text,
)

# Goes up when a field is removed, renamed or changes meaning, not when one is added.
SCHEMA_VERSION: Final = 1

# Controls, format characters (bidi, zero-width, soft hyphen), lone surrogates,
# and the line and paragraph separators. Spaces (Zs) stay as they are.
_UNSEEN_CATEGORIES: Final = frozenset({"Cc", "Cf", "Cs", "Zl", "Zp"})
# Letters and marks that show as nothing: the grapheme joiner, Hangul fillers,
# Khmer inherent vowels, and the Mongolian and other variation selectors.
_UNSEEN_CHARACTERS: Final = frozenset(
    "\u034f\u115f\u1160\u17b4\u17b5\u180b\u180c\u180d\u180f\u3164\uffa0"
) | {chr(code) for code in (*range(0xFE00, 0xFE10), *range(0xE0100, 0xE01F0))}


def visible(text: str) -> str:
    """`text` with each character that would not show written as an escape, such as `\\x1b`."""
    return "".join(_escape(character) if _is_unseen(character) else character for character in text)


def _is_unseen(character: str) -> bool:
    return unicodedata.category(character) in _UNSEEN_CATEGORIES or character in _UNSEEN_CHARACTERS


def _escape(character: str) -> str:
    return character.encode("unicode_escape").decode("ascii")


def render_text(report: Report) -> str:
    """The report as text, one block per file, then the draft, then what it does not mean."""
    blocks = [_file_lines(file) for file in report.files]
    if report.draft is not None:
        blocks.append(_draft_lines(report.draft))
    blocks.append(_standing_sentences(report))
    return "\n\n".join("\n".join(lines) for lines in blocks) + "\n"


def _standing_sentences(report: Report) -> list[str]:
    if report.draft is None:
        return [NOT_A_CLEARANCE]
    return [DRAFT_READ_IS_ADVISORY, NOT_A_CLEARANCE]


def _file_lines(file: FileReport) -> list[str]:
    kind = "" if file.file_type is None else f" ({file_type_name(file.file_type)})"
    return [
        f"{visible(file.path)}{kind}",
        *(f"  Not checked: {file_not_checked_text(reason)}" for reason in file.not_checked),
    ]


def _draft_lines(draft: DraftReport | DraftNotChecked) -> list[str]:
    head = f"Draft: {visible(draft.path)}"
    if isinstance(draft, DraftNotChecked):
        return [head, f"  Not checked: {draft_not_checked_text(draft.reason)}"]
    return [head, *_read_lines(draft)]


def _read_lines(draft: DraftReport) -> Iterator[str]:
    yield f"  Sent to the model in {_count(draft.part_count, 'part')}."
    for finding in draft.findings:
        yield f"  Found: {finding.category.description}"
        for passage in finding.passages:
            yield f"    {_quoted(passage.text)}: {_places(passage)}"
    # Left out when no part was checked: "nothing" would then sound like a result.
    if not draft.findings and draft.has_result:
        yield "  Nothing was flagged in what was checked."
    for item in draft.not_checked:
        yield (
            f"  Not checked: part {item.part} of {draft.part_count} of the draft:"
            f" {part_not_checked_text(item.reason)}"
        )
    if draft.not_kept:
        yield "  Suggestions from the model that failed our checks and are not shown:"
        for lost in draft.not_kept:
            yield f"    {lost.count}: {model_error_text(lost.reason)}"


def _quoted(text: str) -> str:
    # A backslash or quote in the draft is escaped too, so it cannot be taken
    # for one of our escapes or for the end of the passage.
    escaped = text.replace("\\", "\\\\").replace('"', '\\"')
    return f'"{visible(escaped)}"'


def _places(passage: ReportedPassage) -> str:
    # A draft often has a paragraph to a line, so one line can hold several places.
    by_line = Counter(place.line for place in passage.places)
    shown = ", ".join(
        f"line {line}" + (f" ({count} places)" if count > 1 else "")
        for line, count in by_line.items()
    )
    if not passage.places_left_out:
        return shown
    left_out = _count(passage.places_left_out, "more place")
    return f"{shown}, and {left_out} not shown ({passage.total_places} in all)"


def _count(number: int, noun: str) -> str:
    return f"{number} {noun}{'' if number == 1 else 's'}"


def render_json(report: Report) -> str:
    """The report as ASCII JSON. examples/README.md describes the fields."""
    document = {
        "schema_version": SCHEMA_VERSION,
        "files": [_file_fields(file) for file in report.files],
        "draft": None if report.draft is None else _draft_fields(report.draft),
        "notes": _standing_sentences(report),
    }
    return json.dumps(document, indent=2, ensure_ascii=True) + "\n"


def _file_fields(file: FileReport) -> dict[str, object]:
    return {
        "path": file.path,
        "type": file.file_type,
        "not_checked": [
            {"reason": reason, "message": file_not_checked_text(reason)}
            for reason in file.not_checked
        ],
    }


def _draft_fields(draft: DraftReport | DraftNotChecked) -> dict[str, object]:
    # "findings" is left out when no part of the draft has a result, so a
    # script that looks for it fails rather than seeing an empty list.
    if isinstance(draft, DraftNotChecked):
        message = draft_not_checked_text(draft.reason)
        return {
            "path": draft.path,
            "sent": False,
            "not_checked": [{"reason": draft.reason, "message": message}],
        }
    findings = [
        {
            "category": finding.category.key,
            "description": finding.category.description,
            "passages": [_passage_fields(passage) for passage in finding.passages],
        }
        for finding in draft.findings
    ]
    return {
        "path": draft.path,
        "sent": True,
        "part_count": draft.part_count,
        **({"findings": findings} if draft.has_result else {}),
        "not_checked": [
            {
                "part": item.part,
                "reason": item.reason,
                "message": part_not_checked_text(item.reason),
            }
            for item in draft.not_checked
        ],
        "suggestions_not_kept": [
            {"reason": lost.reason, "message": model_error_text(lost.reason), "count": lost.count}
            for lost in draft.not_kept
        ],
    }


def _passage_fields(passage: ReportedPassage) -> dict[str, object]:
    return {
        "text": passage.text,
        "total_places": passage.total_places,
        "places": [{"line": place.line} for place in passage.places],
    }
