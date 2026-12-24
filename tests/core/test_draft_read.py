import json

import pytest

from exposure_check.core.chunks import split_draft
from exposure_check.core.draft import (
    MAX_PROPOSALS,
    ModelErrorReason,
    NearMiss,
    Place,
    category_for,
)
from exposure_check.core.draft_read import (
    ChunkModelError,
    ChunkNotChecked,
    NotCheckedReason,
    Source,
    combine,
)

# Three paragraphs, so a small chunk size gives two chunks that share the middle one.
FIRST = "The leak was logged by the four-person compliance team."
MIDDLE = "It was logged on 14 March, during the night shift."
LAST = "The compliance team met again in April."
DRAFT = f"{FIRST}\n\n{MIDDLE}\n\n{LAST}"
CHUNKS = split_draft(DRAFT, max_chars=len(FIRST) + len(MIDDLE) + 2)


def _reply(*proposals: tuple[str, list[str]]) -> str:
    return json.dumps(
        {"proposals": [{"category": c, "passages": passages} for c, passages in proposals]}
    )


def test_the_example_draft_is_two_chunks_sharing_the_middle_paragraph() -> None:
    assert [c.text for c in CHUNKS] == [f"{FIRST}\n\n{MIDDLE}", f"{MIDDLE}\n\n{LAST}"]


def test_a_finding_in_a_later_chunk_has_its_places_in_the_whole_draft() -> None:
    read = combine(DRAFT, CHUNKS, [_reply(), _reply(("timing", ["in April"]))])

    (finding,) = read.findings
    (passage,) = finding.passages
    start = DRAFT.index("in April")
    assert passage.places == (Place(start=start, end=start + len("in April"), line=5),)
    assert finding.sources == (Source(chunk=1, proposal=0),)


def test_a_finding_shows_copies_of_its_passage_outside_its_chunk() -> None:
    read = combine(DRAFT, CHUNKS, [_reply(), _reply(("small_group", ["compliance team"]))])

    (finding,) = read.findings
    assert [place.line for place in finding.passages[0].places] == [1, 5]


def test_the_same_finding_from_overlapping_chunks_is_shown_once() -> None:
    night = ("timing", ["the night shift"])

    read = combine(DRAFT, CHUNKS, [_reply(night), _reply(("place", ["April"]), night)])

    assert [f.category for f in read.findings] == [category_for("timing"), category_for("place")]
    assert read.findings[0].sources == (Source(chunk=0, proposal=0), Source(chunk=1, proposal=1))


def test_the_same_passages_in_another_order_are_the_same_finding() -> None:
    first = ("timing", ["14 March", "the night shift"])
    second = ("timing", ["the night shift", "14 March"])

    read = combine(DRAFT, CHUNKS, [_reply(first), _reply(second)])

    (finding,) = read.findings
    assert finding.sources == (Source(chunk=0, proposal=0), Source(chunk=1, proposal=0))


def test_passages_spaced_differently_are_one_finding_with_the_draft_text() -> None:
    first = ("timing", ["during  the night shift"])
    second = ("timing", ["during the\nnight shift"])

    read = combine(DRAFT, CHUNKS, [_reply(first), _reply(second)])

    (finding,) = read.findings
    assert finding.sources == (Source(chunk=0, proposal=0), Source(chunk=1, proposal=0))
    assert [passage.text for passage in finding.passages] == ["during the night shift"]


def test_a_passage_from_outside_its_chunk_is_a_model_error_even_if_the_draft_has_it() -> None:
    # The model must quote what it was shown: chunk 0 does not hold "April".
    read = combine(DRAFT, CHUNKS, [_reply(("timing", ["in April"])), _reply()])

    assert read.findings == ()
    assert read.model_errors == (
        ChunkModelError(
            chunk=0,
            proposal=0,
            reason=ModelErrorReason.PASSAGE_NOT_IN_DRAFT,
            near_miss=NearMiss.OTHER,
        ),
    )


@pytest.mark.parametrize(
    ("reply", "reason"),
    [
        pytest.param(NotCheckedReason.TIMED_OUT, NotCheckedReason.TIMED_OUT, id="no reply"),
        pytest.param("not JSON", NotCheckedReason.MALFORMED_REPLY, id="malformed reply"),
    ],
)
def test_a_chunk_with_no_usable_reply_is_not_checked_and_the_others_still_count(
    reply: str | NotCheckedReason, reason: NotCheckedReason
) -> None:
    read = combine(DRAFT, CHUNKS, [reply, _reply(("timing", ["in April"]))])

    assert read.not_checked == (ChunkNotChecked(chunk=0, reason=reason),)
    assert len(read.findings) == 1


def test_a_chunk_over_the_proposal_cap_is_not_checked_and_keeps_its_findings() -> None:
    over = [("timing", ["the night shift"])] * (MAX_PROPOSALS + 1)

    read = combine(DRAFT, CHUNKS, [_reply(*over), _reply()])

    assert read.not_checked == (
        ChunkNotChecked(chunk=0, reason=NotCheckedReason.OVER_PROPOSAL_CAP),
    )
    assert [f.category.key for f in read.findings] == ["timing"]


def test_a_draft_with_no_chunks_reads_as_nothing_sent() -> None:
    read = combine("", (), [])

    assert (read.chunk_count, read.findings, read.not_checked) == (0, (), ())


def test_each_chunk_needs_one_reply() -> None:
    with pytest.raises(ValueError, match="exactly one reply"):
        combine(DRAFT, CHUNKS, [_reply()])
