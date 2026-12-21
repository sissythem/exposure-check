"""Show what the core made of the model's proposals, as plain text.

`render_check` shows one reply checked against a draft (`dev check-proposals`).
`render_read` shows a whole draft read by a model (`dev try-draft`). Both show
our description of each category and the passages with their places, never
the model's own wording, and neither ever calls a draft safe or clean.
"""

import json
from collections.abc import Iterable
from typing import assert_never

from exposure_check.core.draft import (
    MAX_PROPOSALS,
    Category,
    FoundPassage,
    ModelError,
    ModelErrorReason,
    ProposalCheck,
)
from exposure_check.core.draft_read import (
    ChunkModelError,
    ChunkNotChecked,
    DraftRead,
    DraftRefused,
    NotCheckedReason,
    ReadFinding,
    RefusalReason,
)

_FINDINGS = "Draft findings (advisory: the model misses some details):"
_NONE_KEPT = "  None kept. This does not mean the draft cannot expose a source."
_MODEL_ERRORS = "Model errors (proposals not kept):"
_NONE = "  None."

# Exit flags, as the command line will use them: 1 when something was found,
# 2 when anything could not be checked, so 3 means both.
FOUND = 1
NOT_CHECKED = 2


def render_check(check: ProposalCheck) -> str:
    """One reply checked against a draft."""
    lines = [_FINDINGS]
    for finding in check.findings:
        lines.append(_finding_head(f"Proposal {finding.proposal}", finding.category))
        lines.extend(_passage_lines(finding.passages))
    if not check.findings:
        lines.append(_NONE_KEPT)
    lines.append(_MODEL_ERRORS)
    lines.extend(_error_line(f"Proposal {error.proposal}", error) for error in check.model_errors)
    if not check.model_errors:
        lines.append(_NONE)
    if check.hit_proposal_cap:
        noun = "proposal" if check.proposals_over_cap == 1 else "proposals"
        lines.append(
            f"Not checked: {check.proposals_over_cap} {noun} past the cap of {MAX_PROPOSALS}."
            " A reply over the proposal cap counts as not checked."
        )
    return "\n".join(lines)


def render_read(read: DraftRead | DraftRefused) -> str:
    """A whole draft read by the model, or why it was not read at all."""
    if isinstance(read, DraftRefused):
        if read.reason is RefusalReason.DRAFT_EMPTY:
            return "The draft is empty: nothing was sent."
        return f"The draft was not checked: {_refusal_text(read.reason)}"
    noun = "chunk" if read.chunk_count == 1 else "chunks"
    lines = [f"The draft was sent in {read.chunk_count} {noun}.", _FINDINGS]
    for finding in read.findings:
        lines.append(_finding_head(_sources(finding), finding.category))
        lines.extend(_passage_lines(finding.passages))
    if not read.findings:
        lines.append(_NONE_KEPT)
    lines.append(_MODEL_ERRORS)
    lines.extend(_chunk_error_line(error) for error in read.model_errors)
    if not read.model_errors:
        lines.append(_NONE)
    lines.append("Chunks not checked:")
    lines.extend(_not_checked_line(item) for item in read.not_checked)
    if not read.not_checked:
        lines.append(_NONE)
    return "\n".join(lines)


def exit_code(read: DraftRead | DraftRefused) -> int:
    """1 for findings, 2 for anything not checked, 3 for both; a refusal is 2."""
    if isinstance(read, DraftRefused):
        return NOT_CHECKED
    return (FOUND if read.findings else 0) | (NOT_CHECKED if read.not_checked else 0)


def _finding_head(label: str, category: Category) -> str:
    return f"  {label}: {category.description}"


def _passage_lines(passages: Iterable[FoundPassage]) -> list[str]:
    # Each passage is the draft's own text at its first place, never the model's.
    return [
        f"    {json.dumps(passage.text, ensure_ascii=False)}: {_places(passage)}"
        for passage in passages
    ]


def _places(passage: FoundPassage) -> str:
    return ", ".join(f"line {place.line} (offset {place.start})" for place in passage.places)


def _sources(finding: ReadFinding) -> str:
    return ", ".join(
        f"Chunk {source.chunk} proposal {source.proposal}" for source in finding.sources
    )


def _error_line(label: str, error: ModelError) -> str:
    return f"  {label}: {_model_error_text(error.reason)}."


def _chunk_error_line(error: ChunkModelError) -> str:
    return f"  Chunk {error.chunk} proposal {error.proposal}: {_model_error_text(error.reason)}."


def _not_checked_line(item: ChunkNotChecked) -> str:
    return f"  Chunk {item.chunk}: {_not_checked_text(item.reason)}."


def _model_error_text(reason: ModelErrorReason) -> str:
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
            return "a passage does not appear in the draft, even allowing for spacing"
        case _:
            assert_never(reason)


def _not_checked_text(reason: NotCheckedReason) -> str:
    # One return, so the table of seven reasons stays one exhaustive match.
    match reason:
        case NotCheckedReason.REQUEST_FAILED:
            text = "the request to the model server failed"
        case NotCheckedReason.TIMED_OUT:
            text = "the model server did not answer in time"
        case NotCheckedReason.REDIRECTED:
            text = "the model server answered with a redirect, which is not followed"
        case NotCheckedReason.REPLY_TOO_LARGE:
            text = "the reply was larger than the cap allows"
        case NotCheckedReason.MALFORMED_REPLY:
            text = "the reply did not have the expected shape"
        case NotCheckedReason.CUT_SHORT:
            text = "the reply was cut short at its length limit"
        case NotCheckedReason.OVER_PROPOSAL_CAP:
            text = (
                f"the reply had more than {MAX_PROPOSALS} proposals;"
                " those within the cap were still checked"
            )
        case _:
            assert_never(reason)
    return text


def _refusal_text(reason: RefusalReason) -> str:
    # One return, so the table stays one exhaustive match.
    match reason:
        case RefusalReason.DRAFT_EMPTY:
            text = "the draft is empty, so nothing was sent."
        case RefusalReason.MODEL_IS_CLOUD:
            text = "the model's name marks it as a cloud model, so the draft was not sent."
        case RefusalReason.HOST_NOT_LOOPBACK:
            text = "the model server must be at a literal loopback address, such as 127.0.0.1."
        case RefusalReason.SERVER_UNREACHABLE:
            text = "could not reach the model server. Is Ollama running?"
        case RefusalReason.MODEL_NOT_FOUND:
            text = "the model server does not have this model. Pull it with `ollama pull`."
        case RefusalReason.MODEL_IS_REMOTE:
            text = "the model server runs this model somewhere else, so the draft was not sent."
        case RefusalReason.SERVER_REPLY_UNUSABLE:
            text = "the model server's answer about the model could not be used."
        case _:
            assert_never(reason)
    return text
