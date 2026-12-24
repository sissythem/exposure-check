from collections import Counter
from dataclasses import replace
from fractions import Fraction
from typing import Any

import pytest

from exposure_check.core.draft import (
    CategoryKey,
    FoundPassage,
    ModelErrorReason,
    NearMiss,
    Place,
    category_for,
)
from exposure_check.core.draft_read import (
    ChunkModelError,
    ChunkNotChecked,
    DraftRead,
    DraftRefused,
    NotCheckedReason,
    ReadFinding,
    RefusalReason,
    Source,
)
from exposure_check_dev.eval_answers import Answer, Concern, Span
from exposure_check_dev.eval_scoring import DraftScore, RunScore, judge, mean, score_draft

# Ten words. Offsets below are into this text.
TEXT = "aaaa bbbb cccc dddd eeee ffff gggg hhhh iiii jjjj"

TEAM = Concern(category=category_for("small_group"), spans=(Span("bbbb cccc", 5, 14),))
DATE = Concern(category=category_for("timing"), spans=(Span("ffff", 25, 29), Span("hhhh", 35, 39)))
ANSWER = Answer(concerns=(TEAM, DATE), decoys=(Span("jjjj", 45, 49),))


def _finding(*places: tuple[int, int], category: str = "small_group") -> ReadFinding:
    passages = tuple(
        FoundPassage(text=TEXT[start:end], places=(Place(start=start, end=end, line=1),))
        for start, end in places
    )
    return ReadFinding(
        category=category_for(category), passages=passages, sources=(Source(chunk=0, proposal=0),)
    )


def _read(*findings: ReadFinding, not_checked: bool = False) -> DraftRead:
    return DraftRead(
        chunk_count=1,
        findings=findings,
        model_errors=(),
        not_checked=(ChunkNotChecked(chunk=0, reason=NotCheckedReason.CUT_SHORT),)
        if not_checked
        else (),
    )


def _score(read: DraftRead | DraftRefused) -> DraftScore:
    return score_draft("01-invented", TEXT, ANSWER, read, seconds=2.0)


@pytest.mark.parametrize(
    ("finding", "found", "wrong_flags"),
    [
        pytest.param(_finding((13, 14)), 1, 0, id="one character of a concern"),
        pytest.param(_finding((14, 15)), 0, 1, id="next to a concern, not on it"),
        pytest.param(_finding((0, 4), (26, 27)), 1, 0, id="any place of any passage"),
        pytest.param(_finding((36, 37)), 1, 0, id="any span of a concern"),
        pytest.param(_finding((5, 9), (25, 29)), 2, 0, id="two concerns by one finding"),
        pytest.param(_finding((10, 30)), 2, 0, id="one passage over two concerns"),
        pytest.param(_finding((5, 9), (45, 49)), 1, 1, id="a concern and a decoy"),
        pytest.param(_finding((46, 47)), 0, 1, id="a decoy alone"),
        pytest.param(_finding((0, 4), (15, 19), (40, 44)), 0, 1, id="many places count once"),
    ],
)
def test_a_finding_finds_the_concerns_it_overlaps_and_wrong_flags_count_once(
    finding: ReadFinding, found: int, wrong_flags: int
) -> None:
    score = _score(_read(finding))

    assert (score.found, score.wrong_flags) == (found, wrong_flags)
    assert score.counted_words == 10


def test_a_concern_found_under_another_category_counts_as_found_not_matched() -> None:
    score = _score(_read(_finding((5, 9), category="place"), _finding((25, 29), category="timing")))

    assert (score.found, score.category_matched) == (2, 1)


def test_a_concern_found_twice_counts_once() -> None:
    score = _score(_read(_finding((5, 9)), _finding((10, 14), category="access")))

    assert (score.found, score.category_matched, score.wrong_flags) == (1, 1, 0)
    assert score.missed == (DATE,)


def test_a_chunk_not_checked_misses_every_concern_and_leaves_its_words_out() -> None:
    score = _score(_read(_finding((5, 9)), _finding((0, 4)), not_checked=True))

    assert (score.found, score.category_matched) == (0, 0)
    assert score.missed == (TEAM, DATE)
    assert (score.words, score.counted_words) == (10, 0)
    assert score.wrong_flags == 1
    assert not score.checked
    assert score.not_checked == Counter({NotCheckedReason.CUT_SHORT: 1})


def test_a_concern_found_only_by_a_later_finding_counts() -> None:
    score = _score(
        _read(_finding((0, 4)), _finding((40, 44)), _finding((25, 29), category="timing"))
    )

    assert (score.found, score.category_matched, score.wrong_flags) == (1, 1, 2)
    assert score.missed == (TEAM,)
    assert score.found_by_category == Counter({CategoryKey.TIMING: 1})


def test_a_refused_draft_misses_every_concern_and_still_counts_its_time() -> None:
    score = _score(DraftRefused(reason=RefusalReason.MODEL_NOT_FOUND))

    assert (score.concerns, score.missed) == (2, (TEAM, DATE))
    assert score.concerns_by_category == Counter(
        {CategoryKey.SMALL_GROUP: 1, CategoryKey.TIMING: 1}
    )
    assert (score.found, score.wrong_flags, score.counted_words) == (0, 0, 0)
    assert score.refusal is RefusalReason.MODEL_NOT_FOUND
    assert score.seconds == 2.0
    assert not score.checked


def _passage(*places: tuple[int, int]) -> FoundPassage:
    """A passage the core found at each of `places`, as a common word would be."""
    start, end = places[0]
    return FoundPassage(
        text=TEXT[start:end], places=tuple(Place(start=s, end=e, line=1) for s, e in places)
    )


def _finding_of(*passages: FoundPassage, category: str = "small_group") -> ReadFinding:
    return ReadFinding(
        category=category_for(category), passages=passages, sources=(Source(chunk=0, proposal=0),)
    )


# Four places, one on each of: nothing, the team, the date and the decoy.
COMMON = ((0, 4), (5, 9), (25, 29), (45, 49))


@pytest.mark.parametrize(
    ("finding", "found", "wrong_flags"),
    [
        pytest.param(_finding_of(_passage(*COMMON[:3])), 2, 0, id="exactly 3 places count"),
        pytest.param(_finding_of(_passage(*COMMON)), 0, 1, id="4 places do not"),
        pytest.param(
            _finding_of(_passage(*COMMON), _passage((35, 39))),
            1,
            0,
            id="a common passage beside a precise one scores on the precise one",
        ),
        pytest.param(
            _finding_of(_passage((0, 4), (15, 19), (40, 44), (45, 49)), _passage((5, 9))),
            1,
            0,
            id="a common passage does not touch a decoy",
        ),
        pytest.param(
            _finding_of(*[_passage(*COMMON)] * 5),
            0,
            1,
            id="five common words find nothing",
        ),
    ],
)
def test_a_passage_at_more_than_3_places_is_left_out_of_scoring(
    finding: ReadFinding, found: int, wrong_flags: int
) -> None:
    score = _score(_read(finding))

    assert (score.found, score.wrong_flags) == (found, wrong_flags)


def test_a_common_passage_does_not_match_a_category() -> None:
    # The common passage sits on the team in its own category; the date is found by the other.
    finding = _finding_of(_passage(*COMMON), _passage((35, 39)), category="small_group")

    score = _score(_read(finding))

    assert (score.found, score.category_matched) == (1, 0)


def test_model_errors_and_lost_passages_are_counted_by_kind() -> None:
    lost = ModelErrorReason.PASSAGE_NOT_IN_DRAFT
    read = DraftRead(
        chunk_count=1,
        findings=(),
        model_errors=(
            ChunkModelError(chunk=0, proposal=0, reason=lost, near_miss=NearMiss.CASE),
            ChunkModelError(chunk=0, proposal=1, reason=lost, near_miss=NearMiss.CASE),
            ChunkModelError(chunk=0, proposal=2, reason=ModelErrorReason.PASSAGE_TOO_LONG),
        ),
        not_checked=(),
    )

    score = _score(read)

    assert score.model_errors == Counter({lost: 2, ModelErrorReason.PASSAGE_TOO_LONG: 1})
    assert score.near_misses == Counter({NearMiss.CASE: 2})


# A checked draft of 1,000 words, with all 10 concerns found in 1 second.
FULL = DraftScore(
    name="01-invented",
    concerns=10,
    found=10,
    category_matched=10,
    wrong_flags=0,
    words=1000,
    counted_words=1000,
    seconds=1.0,
    checked=True,
    refusal=None,
    not_checked=Counter(),
    model_errors=Counter(),
    near_misses=Counter(),
    missed=(),
    wrong=(),
    concerns_by_category=Counter(),
    found_by_category=Counter(),
)


def _draft(**changes: Any) -> DraftScore:
    draft = replace(FULL, **changes)
    # Every word is counted unless the test says otherwise.
    return replace(draft, counted_words=changes.get("counted_words", draft.words))


def _run(*drafts: DraftScore) -> RunScore:
    return RunScore(drafts=drafts)


def test_a_run_totals_recall_over_concerns_and_rates_over_words() -> None:
    run = _run(
        _draft(concerns=4, found=3, wrong_flags=1, words=1500, seconds=30.0),
        _draft(
            concerns=6,
            found=0,
            wrong_flags=2,
            words=500,
            counted_words=0,
            seconds=10.0,
            checked=False,
        ),
    )

    assert run.recall == Fraction(3, 10)
    # Wrong flags over the words counted; speed over every word.
    assert run.wrong_flags_per_1000_words == 2
    assert run.seconds_per_1000_words == 20.0
    assert run.unchecked_drafts == 1


@pytest.mark.parametrize(
    ("draft", "recall", "wrong_flags", "speed"),
    [
        pytest.param(_draft(found=7), True, True, True, id="recall exactly 70% passes"),
        pytest.param(_draft(concerns=100, found=69), False, True, True, id="recall 69% fails"),
        pytest.param(_draft(wrong_flags=1), True, True, True, id="exactly 1 per 1,000 passes"),
        pytest.param(_draft(wrong_flags=1, words=999), True, False, True, id="over 1 fails"),
        pytest.param(_draft(seconds=59.99), True, True, True, id="under 60 s passes"),
        pytest.param(_draft(seconds=60.0), True, True, False, id="exactly 60 s fails"),
        pytest.param(
            _draft(counted_words=0, checked=False), True, False, True, id="no words counted fails"
        ),
    ],
)
def test_gates_at_their_boundaries(
    draft: DraftScore,
    recall: bool,
    wrong_flags: bool,
    speed: bool,
) -> None:
    gates = judge([_run(draft)])

    assert (gates.recall.passed, gates.wrong_flags.passed, gates.speed.passed) == (
        recall,
        wrong_flags,
        speed,
    )
    assert gates.all_passed == (recall and wrong_flags and speed)


def test_each_gate_is_judged_on_its_worst_run() -> None:
    good = _run(_draft())
    low_recall = _run(_draft(found=6))
    slow = _run(_draft(seconds=61.0))

    gates = judge([good, low_recall, slow])

    assert gates.recall.worst == Fraction(6, 10)
    assert not gates.recall.passed
    assert gates.speed.worst == 61.0
    assert not gates.speed.passed
    assert gates.wrong_flags.passed


def test_the_mean_leaves_out_what_could_not_be_measured() -> None:
    assert mean([Fraction(1, 2), None, 1.0]) == 0.75
    assert mean([None]) is None
