"""Score the model's reads of eval drafts against their answer files, and judge the gates.

The rules are the 2026-12-21 entry "the gates for the default model" in
design/decisions.md, and this module is where they are code:

- a concern is found when any place of any passage of a kept finding
  overlaps any of its spans by a character or more; the category need not
  match, and how often it does is counted beside recall;
- a passage at more than `MAX_SCORED_PLACES` places is left out of all of
  this, as "two scoring rules tightened" says, so common words find nothing;
- a wrong flag is a kept finding that overlaps no concern, or that touches a
  decoy; a finding that touches both finds the concern and is a wrong flag;
  each finding counts once;
- a draft that was refused, or has any chunk not checked, misses all its
  concerns and leaves its words out of the wrong-flag rate, while its wrong
  flags still count;
- recall is over all concerns of the set, wrong flags and speed over its
  words; each gate is judged on the worst of the runs.

Only kept findings count. The model's reply and its model errors never do.
"""

import statistics
from collections import Counter
from collections.abc import Iterable, Sequence
from dataclasses import dataclass
from fractions import Fraction
from typing import Final

from exposure_check.core.draft import CategoryKey, ModelErrorReason, NearMiss
from exposure_check.core.draft_read import (
    DraftRead,
    DraftRefused,
    NotCheckedReason,
    ReadFinding,
    RefusalReason,
)
from exposure_check_dev.eval_answers import Answer, Concern

# The gates, as the decision entry sets them. Changing one needs a new entry.
MIN_RECALL: Final = Fraction(70, 100)
MAX_WRONG_FLAGS_PER_1000_WORDS: Final = Fraction(1)
# "Under" a minute: exactly 60 fails.
MAX_SECONDS_PER_1000_WORDS: Final = 60.0
# A passage of a kept finding at more places than this is left out of scoring:
# it finds no concern and touches no decoy. Common words such as "the" would
# otherwise find nearly every concern. See "two scoring rules tightened".
MAX_SCORED_PLACES: Final = 3


@dataclass(frozen=True, slots=True)
class DraftScore:
    """One read of one draft, scored. `checked` is False when the read cannot count as one.

    `found` and `category_matched` are 0 when `checked` is False, and
    `counted_words` is 0 then too.
    """

    name: str
    concerns: int
    found: int
    category_matched: int
    wrong_flags: int
    words: int
    counted_words: int
    seconds: float
    checked: bool
    refusal: RefusalReason | None
    not_checked: Counter[NotCheckedReason]
    model_errors: Counter[ModelErrorReason]
    near_misses: Counter[NearMiss]
    missed: tuple[Concern, ...]
    wrong: tuple[ReadFinding, ...]
    concerns_by_category: Counter[CategoryKey]
    found_by_category: Counter[CategoryKey]


def score_draft(
    name: str, text: str, answer: Answer, read: DraftRead | DraftRefused, seconds: float
) -> DraftScore:
    """Score one read of one draft."""
    words = len(text.split())
    if isinstance(read, DraftRefused):
        return DraftScore(
            name=name,
            concerns=len(answer.concerns),
            found=0,
            category_matched=0,
            wrong_flags=0,
            words=words,
            counted_words=0,
            seconds=seconds,
            checked=False,
            refusal=read.reason,
            not_checked=Counter(),
            model_errors=Counter(),
            near_misses=Counter(),
            missed=answer.concerns,
            wrong=(),
            concerns_by_category=_by_category(answer.concerns),
            found_by_category=Counter(),
        )
    checked = not read.not_checked
    # By index, so two concerns written alike in one file still count as two.
    found = {
        index
        for index, concern in enumerate(answer.concerns)
        if checked and any(_touches(finding, concern) for finding in read.findings)
    }
    matched = [
        index
        for index in found
        if any(
            _touches(finding, answer.concerns[index])
            and finding.category == answer.concerns[index].category
            for finding in read.findings
        )
    ]
    wrong = tuple(f for f in read.findings if _is_wrong_flag(f, answer))
    return DraftScore(
        name=name,
        concerns=len(answer.concerns),
        found=len(found),
        category_matched=len(matched),
        wrong_flags=len(wrong),
        words=words,
        counted_words=words if checked else 0,
        seconds=seconds,
        checked=checked,
        refusal=None,
        not_checked=Counter(item.reason for item in read.not_checked),
        model_errors=Counter(error.reason for error in read.model_errors),
        near_misses=Counter(e.near_miss for e in read.model_errors if e.near_miss is not None),
        missed=tuple(c for index, c in enumerate(answer.concerns) if index not in found),
        wrong=wrong,
        concerns_by_category=_by_category(answer.concerns),
        found_by_category=_by_category(answer.concerns[index] for index in found),
    )


def _by_category(concerns: Iterable[Concern]) -> Counter[CategoryKey]:
    return Counter(concern.category.key for concern in concerns)


def _places(finding: ReadFinding) -> list[tuple[int, int]]:
    """The places that count for scoring: those of passages at no more than 3 places."""
    return [
        (place.start, place.end)
        for passage in finding.passages
        if len(passage.places) <= MAX_SCORED_PLACES
        for place in passage.places
    ]


def _touches(finding: ReadFinding, concern: Concern) -> bool:
    return any(span.overlaps(s, e) for s, e in _places(finding) for span in concern.spans)


def _is_wrong_flag(finding: ReadFinding, answer: Answer) -> bool:
    places = _places(finding)
    touches_decoy = any(decoy.overlaps(s, e) for s, e in places for decoy in answer.decoys)
    return touches_decoy or not any(_touches(finding, c) for c in answer.concerns)


@dataclass(frozen=True, slots=True)
class RunScore:
    """Every draft of the set, read once with one setting, and the totals over them."""

    drafts: tuple[DraftScore, ...]

    @property
    def concerns(self) -> int:
        return sum(d.concerns for d in self.drafts)

    @property
    def found(self) -> int:
        return sum(d.found for d in self.drafts)

    @property
    def category_matched(self) -> int:
        return sum(d.category_matched for d in self.drafts)

    @property
    def wrong_flags(self) -> int:
        return sum(d.wrong_flags for d in self.drafts)

    @property
    def words(self) -> int:
        return sum(d.words for d in self.drafts)

    @property
    def counted_words(self) -> int:
        return sum(d.counted_words for d in self.drafts)

    @property
    def seconds(self) -> float:
        return sum(d.seconds for d in self.drafts)

    @property
    def recall(self) -> Fraction:
        """Found over all concerns. A set with no concerns has nothing to miss."""
        return Fraction(self.found, self.concerns) if self.concerns else Fraction(1)

    @property
    def category_match(self) -> Fraction | None:
        """How many found concerns had a finding in their own category; None if none found."""
        return Fraction(self.category_matched, self.found) if self.found else None

    @property
    def wrong_flags_per_1000_words(self) -> Fraction | None:
        """Wrong flags per 1,000 counted words; None when no draft's words could be counted."""
        if not self.counted_words:
            return None
        return Fraction(self.wrong_flags * 1000, self.counted_words)

    @property
    def seconds_per_1000_words(self) -> float:
        return self.seconds * 1000 / self.words if self.words else 0.0

    @property
    def unchecked_drafts(self) -> int:
        return sum(not d.checked for d in self.drafts)

    def refusals(self) -> Counter[RefusalReason]:
        return Counter(d.refusal for d in self.drafts if d.refusal is not None)

    def not_checked(self) -> Counter[NotCheckedReason]:
        return sum((d.not_checked for d in self.drafts), Counter[NotCheckedReason]())

    def model_errors(self) -> Counter[ModelErrorReason]:
        return sum((d.model_errors for d in self.drafts), Counter[ModelErrorReason]())

    def near_misses(self) -> Counter[NearMiss]:
        return sum((d.near_misses for d in self.drafts), Counter[NearMiss]())

    def concerns_by_category(self) -> Counter[CategoryKey]:
        return sum((d.concerns_by_category for d in self.drafts), Counter[CategoryKey]())

    def found_by_category(self) -> Counter[CategoryKey]:
        return sum((d.found_by_category for d in self.drafts), Counter[CategoryKey]())


@dataclass(frozen=True, slots=True)
class Gate:
    """One gate's verdict on the worst run. `worst` is None when it could not be measured."""

    passed: bool
    worst: Fraction | float | None


@dataclass(frozen=True, slots=True)
class Gates:
    recall: Gate
    wrong_flags: Gate
    speed: Gate

    @property
    def all_passed(self) -> bool:
        return self.recall.passed and self.wrong_flags.passed and self.speed.passed


def judge(runs: Sequence[RunScore]) -> Gates:
    """Judge each gate on the worst run: every run must pass every gate."""
    if not runs:
        msg = "There must be at least one run to judge."
        raise ValueError(msg)
    recall = min(run.recall for run in runs)
    rates = [run.wrong_flags_per_1000_words for run in runs]
    # A run whose words could not be counted at all cannot pass the wrong-flag gate.
    rate = None if None in rates else max(r for r in rates if r is not None)
    speed = max(run.seconds_per_1000_words for run in runs)
    return Gates(
        recall=Gate(passed=recall >= MIN_RECALL, worst=recall),
        wrong_flags=Gate(
            passed=rate is not None and rate <= MAX_WRONG_FLAGS_PER_1000_WORDS, worst=rate
        ),
        speed=Gate(passed=speed < MAX_SECONDS_PER_1000_WORDS, worst=speed),
    )


def mean(values: Sequence[Fraction | float | None]) -> float | None:
    """The mean of the values that could be measured, or None if none could."""
    measured = [float(v) for v in values if v is not None]
    return statistics.fmean(measured) if measured else None
