"""Read an eval draft's answer file: the concerns an editor would flag, and the decoys.

The format is described in evals/README.md. Answer files are written by
people, so they are read strictly: a key that is missing or not allowed, a
value of the wrong type, a category not in the core's table, a span that is
not in the draft as many times as it says, or a decoy that overlaps a concern
stops the eval rather than scoring against a wrong answer. Errors name the
place in the file (`concerns[2].spans[0].text`, counted from 0) and the
problem, never a value, so the same rule holds here as everywhere else.
"""

from dataclasses import dataclass
from enum import StrEnum
from typing import Final, cast

from exposure_check.core.draft import Category, UnknownCategoryError, category_for
from exposure_check.core.json_text import DuplicateKeyError, NotJsonError, parse_json


@dataclass(frozen=True, slots=True)
class Span:
    """`text` is `draft[start:end]`: where a span of an answer file sits in its draft."""

    text: str
    start: int
    end: int

    def overlaps(self, start: int, end: int) -> bool:
        """Whether `[start, end)` shares at least one character with this span."""
        return start < self.end and self.start < end


@dataclass(frozen=True, slots=True)
class Concern:
    """One thing an editor would ask the journalist to change, and the spans that carry it."""

    category: Category
    spans: tuple[Span, ...]


@dataclass(frozen=True, slots=True)
class Answer:
    """What a draft should and should not have flagged."""

    concerns: tuple[Concern, ...]
    decoys: tuple[Span, ...]


class Problem(StrEnum):
    """What can be wrong with an answer file. Each is fixed text, with no value from it."""

    NOT_JSON = "is not valid JSON"
    DUPLICATE_KEY = "has a key more than once"
    NOT_AN_OBJECT = "must be a JSON object"
    UNKNOWN_KEY = "has a key the format does not allow"
    MISSING = "is missing"
    NOT_A_LIST = "must be a list"
    EMPTY_LIST = "must not be empty"
    NOT_A_STRING = "must be a string"
    EMPTY_STRING = "must not be empty"
    NOT_A_POSITIVE_INTEGER = "must be a whole number of 1 or more"
    UNKNOWN_CATEGORY = "is not a category in the table"
    NOT_IN_DRAFT = "does not appear in the draft as many times as `occurrence` says"
    OVERLAPS_CONCERN = "overlaps a concern"


class AnswerFileError(ValueError):
    """An answer file that cannot be used. The message names the place, never a value."""

    def __init__(self, where: str, problem: Problem) -> None:
        self.where = where
        self.problem = problem
        super().__init__(f"{where} {problem}.")


_TOP: Final = "The file"
_ABOUT: Final = "about"
_CONCERNS: Final = "concerns"
_DECOYS: Final = "decoys"
_CATEGORY: Final = "category"
_SPANS: Final = "spans"
_TEXT: Final = "text"
_OCCURRENCE: Final = "occurrence"


def parse_answer(draft: str, text: str) -> Answer:
    """Parse an answer file's text against its draft. Raises `AnswerFileError`."""
    try:
        data = parse_json(text)
    except DuplicateKeyError:
        raise AnswerFileError(_TOP, Problem.DUPLICATE_KEY) from None
    except NotJsonError:
        raise AnswerFileError(_TOP, Problem.NOT_JSON) from None
    fields = _object(data, _TOP, allowed={_ABOUT, _CONCERNS, _DECOYS})
    _string(_required(fields, _ABOUT, _ABOUT), _ABOUT)
    concerns = tuple(
        _concern(draft, item, f"{_CONCERNS}[{index}]")
        for index, item in enumerate(_list(_required(fields, _CONCERNS, _CONCERNS), _CONCERNS))
    )
    decoys = tuple(
        _span(draft, item, f"{_DECOYS}[{index}]")
        for index, item in enumerate(_list(_required(fields, _DECOYS, _DECOYS), _DECOYS))
    )
    for index, decoy in enumerate(decoys):
        if any(span.overlaps(decoy.start, decoy.end) for c in concerns for span in c.spans):
            raise AnswerFileError(f"{_DECOYS}[{index}]", Problem.OVERLAPS_CONCERN)
    return Answer(concerns=concerns, decoys=decoys)


def _concern(draft: str, value: object, where: str) -> Concern:
    fields = _object(value, where, allowed={_CATEGORY, _SPANS})
    key_where = f"{where}.{_CATEGORY}"
    key = _string(_required(fields, _CATEGORY, key_where), key_where)
    try:
        # The core's own lookup, so an answer file and the check share one table.
        category = category_for(key)
    except UnknownCategoryError:
        raise AnswerFileError(key_where, Problem.UNKNOWN_CATEGORY) from None
    spans_where = f"{where}.{_SPANS}"
    items = _list(_required(fields, _SPANS, spans_where), spans_where)
    if not items:
        raise AnswerFileError(spans_where, Problem.EMPTY_LIST)
    spans = tuple(_span(draft, item, f"{spans_where}[{index}]") for index, item in enumerate(items))
    return Concern(category=category, spans=spans)


def _span(draft: str, value: object, where: str) -> Span:
    fields = _object(value, where, allowed={_TEXT, _OCCURRENCE})
    text_where = f"{where}.{_TEXT}"
    text = _string(_required(fields, _TEXT, text_where), text_where)
    if not text:
        raise AnswerFileError(text_where, Problem.EMPTY_STRING)
    occurrence = fields.get(_OCCURRENCE, 1)
    # A bool is an int in Python, and `true` is no occurrence.
    if isinstance(occurrence, bool) or not isinstance(occurrence, int) or occurrence < 1:
        raise AnswerFileError(f"{where}.{_OCCURRENCE}", Problem.NOT_A_POSITIVE_INTEGER)
    start = _nth(draft, text, occurrence)
    if start is None:
        raise AnswerFileError(where, Problem.NOT_IN_DRAFT)
    return Span(text=text, start=start, end=start + len(text))


def _nth(draft: str, text: str, occurrence: int) -> int | None:
    """Where the `occurrence`-th appearance of `text` starts, counting overlapping ones.

    Exact, with no loosening of whitespace: an answer file copies the draft
    character for character. Overlaps count as in the core's own search.
    """
    start = -1
    for _ in range(occurrence):
        start = draft.find(text, start + 1)
        if start == -1:
            return None
    return start


def _object(value: object, where: str, *, allowed: set[str]) -> dict[str, object]:
    if not isinstance(value, dict):
        raise AnswerFileError(where, Problem.NOT_AN_OBJECT)
    # A JSON object's keys are always strings.
    fields = cast(dict[str, object], value)
    if not fields.keys() <= allowed:
        raise AnswerFileError(where, Problem.UNKNOWN_KEY)
    return fields


def _required(fields: dict[str, object], name: str, where: str) -> object:
    if name not in fields:
        raise AnswerFileError(where, Problem.MISSING)
    return fields[name]


def _list(value: object, where: str) -> list[object]:
    if not isinstance(value, list):
        raise AnswerFileError(where, Problem.NOT_A_LIST)
    return cast(list[object], value)


def _string(value: object, where: str) -> str:
    if not isinstance(value, str):
        raise AnswerFileError(where, Problem.NOT_A_STRING)
    return value
