"""Read a file of model proposals and show what `check_proposals` makes of them.

This lets the core's check be seen on an invented draft before the model
adapter exists. The file has the shape the model will be asked for:
`{"proposals": [{"category": "...", "passages": ["...", ...]}, ...]}`.
Parsing is strict, and its errors name the place in the file, never a value.
"""

import json
from enum import StrEnum
from typing import Final, assert_never, cast

from exposure_check.core.draft import (
    MAX_PROPOSALS,
    DraftFinding,
    FoundPassage,
    ModelError,
    ModelErrorReason,
    Proposal,
    ProposalCheck,
)


class Problem(StrEnum):
    """What can be wrong with the proposals file. Each is fixed text, with no value from it."""

    NOT_JSON = "is not valid JSON"
    NOT_AN_OBJECT = "must be a JSON object"
    UNKNOWN_KEY = "has a key the format does not allow"
    MISSING = "is missing"
    NOT_A_LIST = "must be a list"
    NOT_A_STRING = "must be a string"
    NOT_A_LIST_OF_STRINGS = "must be a list of strings"


class ProposalsFileError(ValueError):
    """The proposals file does not have the expected shape.

    The message names the place in the file and the problem, never a value.
    """

    def __init__(self, where: str, problem: Problem, *, key: str | None = None) -> None:
        place = where if key is None else f"{where} `{key}`"
        super().__init__(f"{place} {problem}.")


# Where in the file a problem is, for the top level.
_FILE: Final = "The file"


def parse_proposals(text: str) -> tuple[Proposal, ...]:
    """Parse the proposals file. Raises `ProposalsFileError` on any other shape."""
    try:
        data: object = json.loads(text)
    except json.JSONDecodeError:
        # The decoder's message can quote the file, so it is not passed on.
        raise ProposalsFileError(_FILE, Problem.NOT_JSON) from None
    fields = _object(data, _FILE, allowed={"proposals"})
    items = _required(fields, "proposals", _FILE)
    if not isinstance(items, list):
        raise ProposalsFileError(_FILE, Problem.NOT_A_LIST, key="proposals")
    return tuple(_proposal(item, index) for index, item in enumerate(cast(list[object], items)))


def _proposal(item: object, index: int) -> Proposal:
    where = f"Proposal {index}"
    fields = _object(item, where, allowed={"category", "passages"})
    category = _required(fields, "category", where)
    if not isinstance(category, str):
        raise ProposalsFileError(where, Problem.NOT_A_STRING, key="category")
    passages = _required(fields, "passages", where)
    return Proposal(category=category, passages=_strings(passages, where, key="passages"))


def _object(value: object, where: str, *, allowed: set[str]) -> dict[str, object]:
    if not isinstance(value, dict):
        raise ProposalsFileError(where, Problem.NOT_AN_OBJECT)
    # A JSON object's keys are always strings.
    fields = cast(dict[str, object], value)
    if not fields.keys() <= allowed:
        raise ProposalsFileError(where, Problem.UNKNOWN_KEY)
    return fields


def _required(fields: dict[str, object], name: str, where: str) -> object:
    if name not in fields:
        raise ProposalsFileError(where, Problem.MISSING, key=name)
    return fields[name]


def _strings(value: object, where: str, *, key: str) -> tuple[str, ...]:
    if not isinstance(value, list):
        raise ProposalsFileError(where, Problem.NOT_A_LIST_OF_STRINGS, key=key)
    strings: list[str] = []
    for item in cast(list[object], value):
        if not isinstance(item, str):
            raise ProposalsFileError(where, Problem.NOT_A_LIST_OF_STRINGS, key=key)
        strings.append(item)
    return tuple(strings)


def render(check: ProposalCheck) -> str:
    """The outcome as text. It never calls the draft safe or clean."""
    lines = ["Draft findings (advisory: the model misses some details):"]
    lines.extend(_finding_lines(finding) for finding in check.findings)
    if not check.findings:
        lines.append("  None kept. This does not mean the draft cannot expose a source.")
    lines.append("Model errors (proposals not kept):")
    lines.extend(_error_line(error) for error in check.model_errors)
    if not check.model_errors:
        lines.append("  None.")
    if check.hit_proposal_cap:
        noun = "proposal" if check.proposals_over_cap == 1 else "proposals"
        lines.append(
            f"Not checked: {check.proposals_over_cap} {noun} past the cap of {MAX_PROPOSALS}."
            " A reply over the proposal cap counts as not checked."
        )
    return "\n".join(lines)


def _finding_lines(finding: DraftFinding) -> str:
    lines = [f"  Proposal {finding.proposal}: {finding.category.description}"]
    lines.extend(f"    {_quoted(passage)}: {_places(passage)}" for passage in finding.passages)
    return "\n".join(lines)


def _quoted(passage: FoundPassage) -> str:
    # The passage is the draft's own text, found there exactly.
    return json.dumps(passage.text, ensure_ascii=False)


def _places(passage: FoundPassage) -> str:
    return ", ".join(f"line {place.line} (offset {place.start})" for place in passage.places)


def _error_line(error: ModelError) -> str:
    return f"  Proposal {error.proposal}: {_reason_text(error.reason)}."


def _reason_text(reason: ModelErrorReason) -> str:
    match reason:
        case ModelErrorReason.UNKNOWN_CATEGORY:
            return "its category is not in the table"
        case ModelErrorReason.NO_PASSAGES:
            return "it quotes no passage"
        case ModelErrorReason.TOO_MANY_PASSAGES:
            return "it quotes more passages than the cap allows"
        case ModelErrorReason.EMPTY_PASSAGE:
            return "a passage is empty"
        case ModelErrorReason.PASSAGE_TOO_LONG:
            return "a passage is longer than the cap allows"
        case ModelErrorReason.PASSAGE_NOT_IN_DRAFT:
            return "a passage does not appear in the draft exactly"
        case _:
            assert_never(reason)
