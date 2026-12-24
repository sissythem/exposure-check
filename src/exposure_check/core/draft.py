"""Check the model's proposals about a draft against the draft itself.

The model proposes, code decides. A proposal is kept only if its category is
in our table and every passage appears in the draft. Each run of whitespace
in a passage matches any run of whitespace in the draft, so a passage copied
across a line end with a space still matches. Everything else must match
exactly, with no change of case, quotes or punctuation. Code finds every
place each passage appears, and shows the draft's own text there. A
kept finding carries our category and its description, never the model's
words. Every other proposal comes back as a model error that names the
proposal and a fixed reason, and holds no text from the model or the draft.

Nothing here can say that a draft exposes no one. A draft with no findings
has only had no proposal survive these checks.
"""

import re
from collections.abc import Callable, Mapping, Sequence
from dataclasses import dataclass
from enum import StrEnum
from types import MappingProxyType
from typing import Final


class CategoryKey(StrEnum):
    """The kinds of detail the model may name. The values are what the model sends."""

    SMALL_GROUP = "small_group"
    TIMING = "timing"
    PERSONAL_TRAIT = "personal_trait"
    ACCESS = "access"
    PLACE = "place"
    DISTINCTIVE_WORDING = "distinctive_wording"


_DESCRIPTIONS: Final[Mapping[CategoryKey, str]] = MappingProxyType(
    {
        CategoryKey.SMALL_GROUP: (
            "Names a team, role or group small enough that readers could list its members."
        ),
        CategoryKey.TIMING: (
            "Gives a date, time or order of events that only a few people would know."
        ),
        CategoryKey.PERSONAL_TRAIT: (
            "Mentions a personal trait, such as gender, age or length of service,"
            " that could set one person apart from the others who knew."
        ),
        CategoryKey.ACCESS: (
            "Shows who could have seen a document, attended a meeting or used a system."
        ),
        CategoryKey.PLACE: (
            "Points to a specific place, such as an office, a floor or a room,"
            " that only some people use."
        ),
        CategoryKey.DISTINCTIVE_WORDING: (
            "Quotes or echoes wording that may match how one person speaks or writes,"
            " or one copy of a document."
        ),
    }
)


@dataclass(frozen=True, slots=True)
class Category:
    """One of our categories, with the description we show for it."""

    key: CategoryKey
    description: str


# Built from every member of CategoryKey, so a key added without a description
# fails when this module is imported.
CATEGORIES: Final[tuple[Category, ...]] = tuple(
    Category(key=key, description=_DESCRIPTIONS[key]) for key in CategoryKey
)
_CATEGORY_BY_KEY: Final[Mapping[CategoryKey, Category]] = MappingProxyType(
    {category.key: category for category in CATEGORIES}
)


class UnknownCategoryError(LookupError):
    """The model named a category that is not in our table.

    The message is fixed: the key came from the model, and is not repeated.
    """

    def __init__(self) -> None:
        super().__init__("The model named a category that is not in the table.")


def category_for(key: str) -> Category:
    """Our category for a key the model sent. Raises `UnknownCategoryError` for any other key."""
    if key not in CategoryKey:
        raise UnknownCategoryError
    return _CATEGORY_BY_KEY[CategoryKey(key)]


# Caps on one reply from the model, which covers one chunk of the draft.
# A reply that goes over the proposal cap is a model that is looping or being
# steered, so the chunk counts as not checked. 20 is several times what an
# editor would flag in a chunk of a few thousand words.
MAX_PROPOSALS: Final = 20
# A concern is usually two or three details together (a team, a date, a
# gender). More than 5 passages is no longer one concern.
MAX_PASSAGES_PER_PROPOSAL: Final = 5
# About two sentences. A longer passage no longer points at a detail, and a
# model that copies whole paragraphs would make every finding the whole draft.
MAX_PASSAGE_LENGTH: Final = 300


@dataclass(frozen=True, slots=True)
class Proposal:
    """One concern as the model sent it: a category key and the passages it quotes."""

    category: str
    passages: tuple[str, ...]


@dataclass(frozen=True, slots=True)
class Place:
    """Where a passage appears: `draft[start:end]`, starting on line `line` (from 1).

    `end - start` can differ from the passage's length, because a run of
    whitespace in the passage can match a longer or shorter run in the draft.

    Offsets count characters of the draft as text, after its newlines were
    read, not bytes of the file it came from.
    """

    start: int
    end: int
    line: int


@dataclass(frozen=True, slots=True)
class FoundPassage:
    """A passage found in the draft, with every place it appears.

    `text` is the draft's own text at the first place, not the passage as the
    model sent it: the two can differ in whitespace only. It is empty when
    there are no places.
    """

    text: str
    places: tuple[Place, ...]


@dataclass(frozen=True, slots=True)
class DraftFinding:
    """A proposal that passed every check, shown with our category, not the model's words."""

    proposal: int
    category: Category
    passages: tuple[FoundPassage, ...]


class ModelErrorReason(StrEnum):
    """Why a proposal was not kept. Checked in this order; the first that applies is given."""

    UNKNOWN_CATEGORY = "unknown_category"
    NO_PASSAGES = "no_passages"
    TOO_MANY_PASSAGES = "too_many_passages"
    EMPTY_PASSAGE = "empty_passage"
    PASSAGE_TOO_LONG = "passage_too_long"
    PASSAGE_NOT_IN_DRAFT = "passage_not_in_draft"


class NearMiss(StrEnum):
    """Which one loosening of the match would have kept a proposal lost to a missing passage.

    Given only with `PASSAGE_NOT_IN_DRAFT`, so the evals can count how many
    proposals each kind of change loses. The match itself never uses it.
    Tried in this order; the first that would find every passage is given.
    """

    CASE = "case"
    QUOTES = "quotes"
    DASHES = "dashes"
    OTHER = "other"


@dataclass(frozen=True, slots=True)
class ModelError:
    """A proposal that was not kept: its index in the reply, and why. Never its text.

    `near_miss` is set only when the reason is `PASSAGE_NOT_IN_DRAFT`.
    """

    proposal: int
    reason: ModelErrorReason
    near_miss: NearMiss | None = None


@dataclass(frozen=True, slots=True)
class ProposalCheck:
    """The outcome of checking one reply.

    `proposals_over_cap` counts the proposals past `MAX_PROPOSALS`, which were
    not checked. When it is above 0, the chunk they came from counts as not
    checked, even though the proposals within the cap were checked and kept.
    """

    findings: tuple[DraftFinding, ...]
    model_errors: tuple[ModelError, ...]
    proposals_over_cap: int

    @property
    def hit_proposal_cap(self) -> bool:
        return self.proposals_over_cap > 0


def check_proposals(draft: str, proposals: Sequence[Proposal]) -> ProposalCheck:
    """Keep the proposals whose category is ours and whose passages all appear in `draft`.

    Proposals past `MAX_PROPOSALS` are not checked and are counted instead.
    Those within the cap are still checked, because each one that is kept
    points at real words in the draft.
    """
    findings: list[DraftFinding] = []
    model_errors: list[ModelError] = []
    for index, proposal in enumerate(proposals[:MAX_PROPOSALS]):
        outcome = _check_one(draft, index, proposal)
        if isinstance(outcome, DraftFinding):
            findings.append(outcome)
        else:
            model_errors.append(outcome)
    return ProposalCheck(
        findings=tuple(findings),
        model_errors=tuple(model_errors),
        proposals_over_cap=max(0, len(proposals) - MAX_PROPOSALS),
    )


def _check_one(draft: str, index: int, proposal: Proposal) -> DraftFinding | ModelError:
    # An unknown category is the model's mistake, so it is a model error for
    # this proposal rather than an exception that stops the whole check.
    if proposal.category not in CategoryKey:
        return ModelError(proposal=index, reason=ModelErrorReason.UNKNOWN_CATEGORY)
    category = category_for(proposal.category)
    reason = _passage_shape_error(proposal.passages)
    if reason is not None:
        return ModelError(proposal=index, reason=reason)
    found = tuple(find_passage(draft, passage) for passage in proposal.passages)
    if any(not passage.places for passage in found):
        return ModelError(
            proposal=index,
            reason=ModelErrorReason.PASSAGE_NOT_IN_DRAFT,
            near_miss=near_miss(draft, proposal.passages),
        )
    return DraftFinding(proposal=index, category=category, passages=found)


def _passage_shape_error(passages: tuple[str, ...]) -> ModelErrorReason | None:
    if not passages:
        return ModelErrorReason.NO_PASSAGES
    if len(passages) > MAX_PASSAGES_PER_PROPOSAL:
        return ModelErrorReason.TOO_MANY_PASSAGES
    # A passage of only spaces would match between any two words, so it
    # points at nothing.
    if any(not passage.strip() for passage in passages):
        return ModelErrorReason.EMPTY_PASSAGE
    if any(len(passage) > MAX_PASSAGE_LENGTH for passage in passages):
        return ModelErrorReason.PASSAGE_TOO_LONG
    return None


_ONLY_WHITESPACE: Final = "A passage of only whitespace points at nothing."


def find_passage(draft: str, passage: str) -> FoundPassage:
    """Every place `passage` starts in `draft`, overlapping ones included.

    Each run of whitespace in the passage matches any run of whitespace in the
    draft, and whitespace at either end of the passage is left out. Every
    other character matches exactly. Public so that a passage kept against one
    chunk can be found again in the whole draft, where every copy must be shown.

    Overlaps count so that no occurrence is hidden: "ha ha" appears twice in
    "ha ha ha", and the journalist must see both to change either.

    When the passage is not found, `text` is empty, so the model's words are
    never carried on. Raises `ValueError` for a passage of only whitespace,
    which would match between any two words: callers check for that first.
    """
    if not passage.split():
        raise ValueError(_ONLY_WHITESPACE)
    pattern = _whitespace_tolerant(passage)
    places: list[Place] = []
    line, counted_to = 1, 0
    match = pattern.search(draft)
    while match is not None:
        start = match.start()
        # Lines are counted on from the previous place, not from the start.
        line += draft.count("\n", counted_to, start)
        counted_to = start
        places.append(Place(start=start, end=match.end(), line=line))
        match = pattern.search(draft, start + 1)
    text = draft[places[0].start : places[0].end] if places else ""
    return FoundPassage(text=text, places=tuple(places))


def _whitespace_tolerant(passage: str) -> re.Pattern[str]:
    """A pattern for the passage's words in order, with whitespace between them.

    `str.split()` and `\\s` agree on what whitespace is, Unicode spaces and
    line breaks included. Each word is escaped, so nothing in a passage acts as
    pattern syntax. Between literal words, `\\s+` cannot backtrack badly, and a
    passage is at most `MAX_PASSAGE_LENGTH` characters.
    """
    return re.compile(r"\s+".join(re.escape(word) for word in passage.split()))


# Curly and other typographic quotes, each mapped to its straight form.
_STRAIGHT_QUOTES: Final = str.maketrans(
    dict.fromkeys("\u2018\u2019\u201a\u201b", "'") | dict.fromkeys("\u201c\u201d\u201e\u201f", '"')
)
# Hyphens, dashes and the minus sign, each mapped to the hyphen-minus.
_PLAIN_HYPHENS: Final = str.maketrans(
    dict.fromkeys("\u2010\u2011\u2012\u2013\u2014\u2015\u2212", "-")
)
_LOOSENINGS: Final[tuple[tuple[NearMiss, Callable[[str], str]], ...]] = (
    (NearMiss.CASE, str.casefold),
    (NearMiss.QUOTES, lambda text: text.translate(_STRAIGHT_QUOTES)),
    (NearMiss.DASHES, lambda text: text.translate(_PLAIN_HYPHENS)),
)


def near_miss(draft: str, passages: Sequence[str]) -> NearMiss:
    """The one loosening under which every passage would be found in `draft`, or `OTHER`.

    Each loosening is applied to the draft and the passages alike, so it
    works in both directions (a curly quote in the passage and a straight one
    in the draft, or the other way round). A proposal that needs two
    loosenings, or any other change, is `OTHER`. Only an enum comes back, so
    no text leaves the check. Each passage must hold something other than
    whitespace, as `check_proposals` makes sure before it calls this.
    """
    for kind, loosen in _LOOSENINGS:
        loosened = loosen(draft)
        if all(find_passage(loosened, loosen(passage)).places for passage in passages):
            return kind
    return NearMiss.OTHER
