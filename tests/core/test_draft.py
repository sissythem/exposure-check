import pytest

from exposure_check.core.draft import (
    CATEGORIES,
    MAX_PASSAGE_LENGTH,
    MAX_PASSAGES_PER_PROPOSAL,
    MAX_PROPOSALS,
    CategoryKey,
    ModelError,
    ModelErrorReason,
    NearMiss,
    Place,
    Proposal,
    UnknownCategoryError,
    category_for,
    check_proposals,
    find_passage,
)

DRAFT = (
    "The leak was logged by the four-person compliance team.\n"
    'One engineer said: "Keep it quiet until the board meeting."\n'
    "The board meeting was on the third floor."
)


def _proposal(*passages: str, category: str = "small_group") -> Proposal:
    return Proposal(category=category, passages=passages)


@pytest.mark.parametrize(
    ("proposal", "reason"),
    [
        pytest.param(
            _proposal("the five-person audit team"),
            ModelErrorReason.PASSAGE_NOT_IN_DRAFT,
            id="invented passage",
        ),
        pytest.param(
            _proposal("four-person compliance team", "the only woman on the team"),
            ModelErrorReason.PASSAGE_NOT_IN_DRAFT,
            id="one invented passage among real ones",
        ),
        pytest.param(
            _proposal("Four-Person Compliance Team"),
            ModelErrorReason.PASSAGE_NOT_IN_DRAFT,
            id="different case",
        ),
        pytest.param(
            _proposal("four-personcompliance team"),
            ModelErrorReason.PASSAGE_NOT_IN_DRAFT,
            id="whitespace dropped between words",
        ),
        pytest.param(
            _proposal("four - person compliance team"),
            ModelErrorReason.PASSAGE_NOT_IN_DRAFT,
            id="whitespace added inside a word",
        ),
        pytest.param(
            _proposal("\u201cKeep it quiet"),
            ModelErrorReason.PASSAGE_NOT_IN_DRAFT,
            id="curly quote where the draft has a straight one",
        ),
        pytest.param(
            _proposal("board meeting", category="seniority"),
            ModelErrorReason.UNKNOWN_CATEGORY,
            id="unknown category",
        ),
        pytest.param(
            _proposal("board meeting", category="Small_Group"),
            ModelErrorReason.UNKNOWN_CATEGORY,
            id="category in a different case",
        ),
        pytest.param(_proposal(), ModelErrorReason.NO_PASSAGES, id="no passages"),
        pytest.param(
            _proposal("board meeting", ""), ModelErrorReason.EMPTY_PASSAGE, id="empty passage"
        ),
        pytest.param(_proposal("  "), ModelErrorReason.EMPTY_PASSAGE, id="passage of only spaces"),
        pytest.param(
            _proposal(*["board meeting"] * (MAX_PASSAGES_PER_PROPOSAL + 1)),
            ModelErrorReason.TOO_MANY_PASSAGES,
            id="passages over the cap",
        ),
        pytest.param(
            _proposal("x" * (MAX_PASSAGE_LENGTH + 1)),
            ModelErrorReason.PASSAGE_TOO_LONG,
            id="passage over the length cap",
        ),
    ],
)
def test_a_proposal_that_fails_a_check_is_a_model_error(
    proposal: Proposal, reason: ModelErrorReason
) -> None:
    result = check_proposals(DRAFT, [proposal])

    assert result.findings == ()
    assert [(error.proposal, error.reason) for error in result.model_errors] == [(0, reason)]


@pytest.mark.parametrize(
    "proposal",
    [
        pytest.param(
            _proposal(*["board meeting"] * MAX_PASSAGES_PER_PROPOSAL),
            id="passages at the cap",
        ),
        pytest.param(
            _proposal((DRAFT * 3)[:MAX_PASSAGE_LENGTH]),
            id="passage at the length cap",
        ),
    ],
)
def test_a_proposal_at_a_cap_is_kept(proposal: Proposal) -> None:
    result = check_proposals(DRAFT * 3, [proposal])

    assert result.model_errors == ()
    assert len(result.findings) == 1


def test_a_kept_proposal_shows_our_category_and_where_each_passage_is() -> None:
    proposal = _proposal("four-person compliance team", "third floor", category="small_group")

    result = check_proposals(DRAFT, [proposal])

    (finding,) = result.findings
    assert finding.proposal == 0
    assert finding.category == category_for("small_group")
    assert [passage.text for passage in finding.passages] == [
        "four-person compliance team",
        "third floor",
    ]
    assert finding.passages[0].places == (Place(start=27, end=54, line=1),)
    assert finding.passages[1].places[0].line == 3


def test_a_passage_that_appears_twice_gives_both_places() -> None:
    result = check_proposals(DRAFT, [_proposal("board meeting", category="access")])

    (finding,) = result.findings
    places = finding.passages[0].places
    assert [place.line for place in places] == [2, 3]
    assert all(DRAFT[place.start : place.end] == "board meeting" for place in places)


def test_overlapping_occurrences_each_count() -> None:
    result = check_proposals("ha ha ha", [_proposal("ha ha", category="distinctive_wording")])

    (finding,) = result.findings
    assert [place.start for place in finding.passages[0].places] == [0, 3]


WRAPPED = (
    "The emails came from the only\nengineer on the team who joined that spring.\n"
    "\n"
    "She   worked\ton the third floor."
)


@pytest.mark.parametrize(
    ("passage", "draft_text", "line"),
    [
        pytest.param(
            "the only engineer on the team",
            "the only\nengineer on the team",
            1,
            id="across a line end",
        ),
        pytest.param(
            "that spring. She worked",
            "that spring.\n\nShe   worked",
            2,
            id="across a blank line",
        ),
        pytest.param("She worked on", "She   worked\ton", 4, id="doubled spaces and a tab"),
        pytest.param("the  only\tengineer", "the only\nengineer", 1, id="the passage spaced oddly"),
        pytest.param("  third floor.\n", "third floor.", 4, id="spaces at either end"),
    ],
)
def test_a_run_of_whitespace_matches_any_other_and_the_draft_text_is_shown(
    passage: str, draft_text: str, line: int
) -> None:
    result = check_proposals(WRAPPED, [_proposal(passage, category="personal_trait")])

    (finding,) = result.findings
    (found,) = finding.passages
    assert found.text == draft_text
    (place,) = found.places
    assert WRAPPED[place.start : place.end] == draft_text
    assert place.line == line


def test_whitespace_does_not_loosen_quotes_case_or_punctuation() -> None:
    draft = 'He said "keep it quiet" on\nthe night shift.'
    proposals = [
        _proposal("\u201ckeep it quiet\u201d on the night"),
        _proposal('Keep it quiet" on the night'),
        _proposal('keep it quiet" on the night shift,'),
        _proposal('keep it quiet" on the night shift.'),
    ]

    result = check_proposals(draft, proposals)

    assert [error.proposal for error in result.model_errors] == [0, 1, 2]
    assert [finding.proposal for finding in result.findings] == [3]


NEAR = 'She said "keep it quiet" to the night-shift supervisor, Ms Fenwick.'


@pytest.mark.parametrize(
    ("passages", "near_miss"),
    [
        pytest.param(("Keep It Quiet",), NearMiss.CASE, id="case"),
        pytest.param(("ms fenwick", "the night-shift"), NearMiss.CASE, id="case in one of two"),
        pytest.param(("\u201ckeep it quiet\u201d",), NearMiss.QUOTES, id="curly double quotes"),
        pytest.param(("said \u2018keep",), NearMiss.OTHER, id="single for double is other"),
        pytest.param(("night\u2013shift",), NearMiss.DASHES, id="en dash for a hyphen"),
        pytest.param(("night\u2212shift",), NearMiss.DASHES, id="minus sign for a hyphen"),
        pytest.param(("\u201cKeep it",), NearMiss.OTHER, id="case and quotes together"),
        pytest.param(("the day shift",), NearMiss.OTHER, id="changed words"),
        pytest.param(("Ms Fenwick", "the day shift"), NearMiss.OTHER, id="one passage invented"),
    ],
)
def test_a_passage_lost_to_one_kind_of_change_is_counted_as_that_kind(
    passages: tuple[str, ...], near_miss: NearMiss
) -> None:
    result = check_proposals(NEAR, [_proposal(*passages)])

    assert result.findings == ()
    assert result.model_errors == (
        ModelError(proposal=0, reason=ModelErrorReason.PASSAGE_NOT_IN_DRAFT, near_miss=near_miss),
    )


def test_quotes_and_dashes_are_loosened_in_the_draft_too() -> None:
    draft = "The \u201cwhite\u2014room\u201d note"

    result = check_proposals(draft, [_proposal('"white'), _proposal("white-room")])

    assert [error.near_miss for error in result.model_errors] == [
        NearMiss.QUOTES,
        NearMiss.DASHES,
    ]


@pytest.mark.parametrize(
    "proposal",
    [
        pytest.param(_proposal("board meeting", category="seniority"), id="unknown category"),
        pytest.param(_proposal("x" * (MAX_PASSAGE_LENGTH + 1)), id="passage too long"),
    ],
)
def test_only_a_passage_not_in_the_draft_has_a_near_miss(proposal: Proposal) -> None:
    (error,) = check_proposals(DRAFT, [proposal]).model_errors

    assert error.near_miss is None


def test_a_passage_made_of_pattern_syntax_is_matched_as_text() -> None:
    draft = "The file was named (draft) v2.*[final]?"

    result = check_proposals(draft, [_proposal("(draft) v2.*[final]?")])

    (finding,) = result.findings
    assert finding.passages[0].places[0].start == len("The file was named ")
    assert check_proposals(draft, [_proposal("(d.aft)")]).model_errors


def test_overlapping_occurrences_across_different_whitespace_each_count() -> None:
    result = check_proposals("ha ha\nha", [_proposal("ha ha", category="distinctive_wording")])

    (finding,) = result.findings
    assert [(place.start, place.end) for place in finding.passages[0].places] == [(0, 5), (3, 8)]


@pytest.mark.parametrize("passage", ["", " ", "\n\t "])
def test_finding_a_passage_of_only_whitespace_fails_loudly(passage: str) -> None:
    with pytest.raises(ValueError, match="only whitespace"):
        find_passage(DRAFT, passage)


def test_a_passage_not_found_carries_none_of_the_models_words() -> None:
    found = find_passage(DRAFT, "the only\u200bengineer")

    assert found.places == ()
    assert found.text == ""


def test_kept_proposals_and_model_errors_keep_their_index_in_the_reply() -> None:
    proposals = [
        _proposal("board meeting"),
        _proposal("an invented passage"),
        _proposal("third floor", category="place"),
    ]

    result = check_proposals(DRAFT, proposals)

    assert [finding.proposal for finding in result.findings] == [0, 2]
    assert result.model_errors == (
        ModelError(
            proposal=1, reason=ModelErrorReason.PASSAGE_NOT_IN_DRAFT, near_miss=NearMiss.OTHER
        ),
    )
    assert not result.hit_proposal_cap


@pytest.mark.parametrize(
    ("count", "over_cap"),
    [
        pytest.param(MAX_PROPOSALS, 0, id="at the cap"),
        pytest.param(MAX_PROPOSALS + 1, 1, id="one over the cap"),
        pytest.param(MAX_PROPOSALS + 7, 7, id="several over the cap"),
    ],
)
def test_proposals_over_the_cap_are_counted_not_dropped_quietly(count: int, over_cap: int) -> None:
    proposals = [_proposal("board meeting")] * count

    result = check_proposals(DRAFT, proposals)

    assert result.proposals_over_cap == over_cap
    assert result.hit_proposal_cap == (over_cap > 0)
    # The proposals within the cap are still checked and kept.
    assert len(result.findings) == min(count, MAX_PROPOSALS)


def test_no_proposals_gives_no_findings_and_no_errors() -> None:
    result = check_proposals(DRAFT, [])

    assert result.findings == ()
    assert result.model_errors == ()
    assert not result.hit_proposal_cap


def test_model_errors_carry_no_text_from_the_model_or_the_draft() -> None:
    invented_passage = "Wilhelmina Snodgrass of the night shift"
    invented_category = "the_name_of_the_source"
    proposals = [
        _proposal(invented_passage),
        _proposal("board meeting", category=invented_category),
    ]

    result = check_proposals(DRAFT + "\nthe night shift", proposals)

    shown = repr(result.model_errors) + str(result.model_errors)
    assert len(result.model_errors) == 2
    assert invented_passage not in shown
    assert "night shift" not in shown
    assert invented_category not in shown
    assert "board meeting" not in shown


def test_every_category_has_a_description_of_its_own() -> None:
    descriptions = [category.description for category in CATEGORIES]

    assert [category.key for category in CATEGORIES] == list(CategoryKey)
    assert all(description.strip() for description in descriptions)
    assert len(set(descriptions)) == len(descriptions)


def test_no_category_description_calls_anything_safe() -> None:
    for category in CATEGORIES:
        assert "safe" not in category.description.lower()
        assert "clean" not in category.description.lower()


@pytest.mark.parametrize("key", ["seniority", "SMALL_GROUP", "small_group "])
def test_an_unknown_category_key_raises_and_does_not_repeat_the_key(key: str) -> None:
    with pytest.raises(UnknownCategoryError) as raised:
        category_for(key)

    assert key.strip() not in str(raised.value)
    assert key.strip() not in repr(raised.value)


def test_an_empty_category_key_raises() -> None:
    with pytest.raises(UnknownCategoryError):
        category_for("")


def test_a_known_category_key_gives_our_category() -> None:
    category = category_for("place")

    assert category.key is CategoryKey.PLACE
    assert category.description
