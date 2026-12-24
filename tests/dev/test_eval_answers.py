import json

import pytest

from exposure_check.core.draft import category_for
from exposure_check_dev.eval_answers import AnswerFileError, Problem, Span, parse_answer

DRAFT = (
    "The memo came from the two-person audit unit.\n"
    "It was sent at 7.42am, and again at 7.42am the next day.\n"
    "The Mayor of Tollhurst, Imelda Crane, declined to comment."
)

type Json = dict[str, object]

TEAM = "the two-person audit unit"
MAYOR = "The Mayor of Tollhurst, Imelda Crane"


def _span(text: str = TEAM, **extra: object) -> Json:
    return {"text": text, **extra}


def _concern(*spans: Json, category: object = "small_group") -> Json:
    return {"category": category, "spans": list(spans) or [_span()]}


def _file(
    concerns: object = None, decoys: object = None, *, drop: str = "", **extra: object
) -> Json:
    answer: Json = {
        "about": "An invented brief.",
        "concerns": [_concern()] if concerns is None else concerns,
        "decoys": [_span(MAYOR)] if decoys is None else decoys,
        **extra,
    }
    answer.pop(drop, None)
    return answer


def _parse(answer: Json) -> object:
    return parse_answer(DRAFT, json.dumps(answer))


def test_spans_are_placed_in_the_draft_by_occurrence() -> None:
    second_time = _concern(_span("7.42am", occurrence=2), category="timing")

    answer = parse_answer(DRAFT, json.dumps(_file([_concern(), second_time])))

    team, time = answer.concerns
    assert team.category == category_for("small_group")
    assert team.spans == (Span(text=TEAM, start=19, end=44),)
    (second,) = time.spans
    assert second.start == DRAFT.index("7.42am", DRAFT.index("7.42am") + 1)
    assert answer.decoys[0].start == DRAFT.index(MAYOR)


def test_an_occurrence_counts_overlapping_appearances() -> None:
    draft = "They laughed: ha ha ha."
    answer = _file([_concern(_span("ha ha", occurrence=2), category="distinctive_wording")], [])

    (concern,) = parse_answer(draft, json.dumps(answer)).concerns

    assert concern.spans[0].start == draft.index("ha ha") + 3


def test_a_span_across_a_line_end_is_written_with_the_line_end() -> None:
    answer = _file([_concern(_span("unit.\nIt was sent"), category="access")])

    (concern,) = parse_answer(DRAFT, json.dumps(answer)).concerns

    assert concern.spans[0].text == "unit.\nIt was sent"


@pytest.mark.parametrize(
    ("answer", "where", "problem"),
    [
        pytest.param(_file(extra=1), "The file", Problem.UNKNOWN_KEY, id="unknown key"),
        pytest.param(_file(drop="about"), "about", Problem.MISSING, id="missing about"),
        pytest.param(_file(drop="decoys"), "decoys", Problem.MISSING, id="missing decoys"),
        pytest.param(_file(concerns={}), "concerns", Problem.NOT_A_LIST, id="concerns not a list"),
        pytest.param(
            _file([_concern(category="seniority")]),
            "concerns[0].category",
            Problem.UNKNOWN_CATEGORY,
            id="unknown category",
        ),
        pytest.param(
            _file([_concern(category=3)]),
            "concerns[0].category",
            Problem.NOT_A_STRING,
            id="category not a string",
        ),
        pytest.param(
            _file([{"category": "timing", "spans": list[Json]()}]),
            "concerns[0].spans",
            Problem.EMPTY_LIST,
            id="no spans",
        ),
        pytest.param(
            _file([_concern(_span("the three-person audit unit"))]),
            "concerns[0].spans[0]",
            Problem.NOT_IN_DRAFT,
            id="span not in the draft",
        ),
        pytest.param(
            _file([_concern(_span("audit unit. It"))]),
            "concerns[0].spans[0]",
            Problem.NOT_IN_DRAFT,
            id="a space where the draft has a line end",
        ),
        pytest.param(
            _file([_concern(_span(), _span("7.42am", occurrence=3))]),
            "concerns[0].spans[1]",
            Problem.NOT_IN_DRAFT,
            id="occurrence past the last",
        ),
        pytest.param(
            _file([_concern(_span(occurrence=0))]),
            "concerns[0].spans[0].occurrence",
            Problem.NOT_A_POSITIVE_INTEGER,
            id="occurrence 0",
        ),
        pytest.param(
            _file([_concern(_span(occurrence=True))]),
            "concerns[0].spans[0].occurrence",
            Problem.NOT_A_POSITIVE_INTEGER,
            id="occurrence true",
        ),
        pytest.param(
            _file([_concern(_span(""))]),
            "concerns[0].spans[0].text",
            Problem.EMPTY_STRING,
            id="empty span",
        ),
        pytest.param(
            _file(decoys=[_span(MAYOR), _span("audit unit")]),
            "decoys[1]",
            Problem.OVERLAPS_CONCERN,
            id="decoy inside a concern",
        ),
        pytest.param(
            _file(decoys=[_span("unit.\nIt")]),
            "decoys[0]",
            Problem.OVERLAPS_CONCERN,
            id="decoy overlapping a concern's end",
        ),
        pytest.param(
            _file(decoys=[_span(MAYOR, why="public")]),
            "decoys[0]",
            Problem.UNKNOWN_KEY,
            id="unknown key in a span",
        ),
    ],
)
def test_an_answer_file_that_cannot_be_used_names_the_place_and_no_value(
    answer: Json, where: str, problem: Problem
) -> None:
    with pytest.raises(AnswerFileError) as raised:
        _parse(answer)

    assert (raised.value.where, raised.value.problem) == (where, problem)
    message = str(raised.value)
    for value in ("seniority", "three-person", "audit unit", "Imelda", "public"):
        assert value not in message


@pytest.mark.parametrize(
    ("text", "problem"),
    [
        pytest.param("{", Problem.NOT_JSON, id="not JSON"),
        pytest.param('{"about": "a", "about": "b"}', Problem.DUPLICATE_KEY, id="key twice"),
        pytest.param("[]", Problem.NOT_AN_OBJECT, id="not an object"),
    ],
)
def test_a_file_that_is_not_an_answer_object_is_refused(text: str, problem: Problem) -> None:
    with pytest.raises(AnswerFileError) as raised:
        parse_answer(DRAFT, text)

    assert raised.value.problem is problem
