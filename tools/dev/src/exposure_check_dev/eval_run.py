"""Load a directory of eval drafts and read each one with a model, three times.

Every draft is read through the adapter the tool uses, `read_draft`, so the
evals measure the code that ships. Only the sampling settings differ between
runs; see the decision entry "the gates for the default model".
"""

import hashlib
from collections.abc import Callable
from dataclasses import dataclass
from enum import StrEnum
from importlib import resources
from pathlib import Path
from typing import Final, Protocol

from exposure_check.adapters.ollama import Sampling
from exposure_check.core.draft_read import DraftRead, DraftRefused
from exposure_check_dev.eval_answers import Answer, AnswerFileError, parse_answer
from exposure_check_dev.eval_scoring import DraftScore, RunScore, score_draft


@dataclass(frozen=True, slots=True)
class EvalDraft:
    """A draft of the set: its name (the file name without `.md`), its text and its answer."""

    name: str
    text: str
    answer: Answer


@dataclass(frozen=True, slots=True)
class RunSetting:
    """One of the three runs: its number, counted from 1, and its sampling settings."""

    number: int
    sampling: Sampling


# Run 1 is what the tool ships. At temperature 0 the seed changes nothing, so
# runs 2 and 3 use 0.3 to see whether recall holds off the likeliest reading.
RUN_SETTINGS: Final = (
    RunSetting(number=1, sampling=Sampling(temperature=0.0, seed=0)),
    RunSetting(number=2, sampling=Sampling(temperature=0.3, seed=1)),
    RunSetting(number=3, sampling=Sampling(temperature=0.3, seed=2)),
)


class SetProblem(StrEnum):
    """What can be wrong with a set's files, other than inside an answer file."""

    NO_DRAFTS = "holds no drafts (`*.md`)"
    NO_DRAFT = "has no draft beside it"
    NO_ANSWER = "has no answer file beside it"
    NOT_UTF8 = "is not UTF-8 text"
    UNREADABLE = "could not be read"


class EvalSetError(Exception):
    """The set cannot be used. The message names a file and a place, never a value from it."""

    def __init__(
        self,
        path: Path,
        problem: SetProblem | AnswerFileError,
        cause: type[BaseException] | None = None,
    ) -> None:
        what = problem if isinstance(problem, SetProblem) else f"{problem.where} {problem.problem}"
        because = "" if cause is None else f" ({cause.__name__})"
        super().__init__(f"{path}: {what}{because}.")


class Reader(Protocol):
    """`read_draft`, or a stand-in for it in tests."""

    def __call__(
        self, draft: str, *, model: str, sampling: Sampling
    ) -> DraftRead | DraftRefused: ...


def load_set(directory: Path) -> tuple[EvalDraft, ...]:
    """Every `NAME.md` in `directory` with its `NAME.json`, in name order.

    Raises `EvalSetError` when a draft has no answer file or the other way
    round, when there is no draft at all, or when a file cannot be read or used.
    """
    drafts = sorted(directory.glob("*.md"))
    answers = sorted(directory.glob("*.json"))
    for answer in answers:
        if not answer.with_suffix(".md").is_file():
            raise EvalSetError(answer, SetProblem.NO_DRAFT)
    if not drafts:
        raise EvalSetError(directory, SetProblem.NO_DRAFTS)
    return tuple(_load(draft) for draft in drafts)


def _load(draft: Path) -> EvalDraft:
    answer_path = draft.with_suffix(".json")
    if not answer_path.is_file():
        raise EvalSetError(draft, SetProblem.NO_ANSWER)
    text = _read(draft)
    try:
        answer = parse_answer(text, _read(answer_path))
    except AnswerFileError as error:
        raise EvalSetError(answer_path, error) from None
    return EvalDraft(name=draft.stem, text=text, answer=answer)


def _read(path: Path) -> str:
    # Text mode turns `\r\n` into `\n`, as the tool's draft reader will.
    try:
        return path.read_text(encoding="utf-8")
    except UnicodeDecodeError:
        # The decoder's message names the byte it could not read.
        raise EvalSetError(path, SetProblem.NOT_UTF8) from None
    except OSError as error:
        raise EvalSetError(path, SetProblem.UNREADABLE, type(error)) from None


@dataclass(frozen=True, slots=True)
class Harness:
    """What a run needs from outside: the reader, a clock, and where progress lines go."""

    read: Reader
    clock: Callable[[], float]
    progress: Callable[[str], None]


def run_once(
    drafts: tuple[EvalDraft, ...], *, model: str, setting: RunSetting, harness: Harness
) -> RunScore:
    """Read every draft once with `setting`, timing each read, and score the run."""
    scores: list[DraftScore] = []
    for position, draft in enumerate(drafts, start=1):
        harness.progress(
            f"{model} run {setting.number}: draft {position} of {len(drafts)}, {draft.name}"
        )
        started = harness.clock()
        outcome = harness.read(draft.text, model=model, sampling=setting.sampling)
        seconds = harness.clock() - started
        scores.append(score_draft(draft.name, draft.text, draft.answer, outcome, seconds))
    return RunScore(drafts=tuple(scores))


def prompt_sha256() -> str:
    """The SHA-256 of the prompt file as it ships, so a changed prompt shows as a new version."""
    prompt = resources.files("exposure_check") / "prompts" / "draft_read.md"
    return hashlib.sha256(prompt.read_bytes()).hexdigest()
