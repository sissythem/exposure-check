"""Show what the core made of the model's proposals, as plain text.

`render_check` shows one reply checked against a draft (`dev check-proposals`).
`render_read` shows a whole draft read by a model (`dev try-draft`). Both show
our description of each category and the passages with their places, never
the model's own wording, and neither ever calls a draft safe or clean.
"""

import json
from collections.abc import Iterable

from exposure_check.core.draft import (
    MAX_PROPOSALS,
    Category,
    FoundPassage,
    ModelError,
    ProposalCheck,
)
from exposure_check.core.draft_read import (
    ChunkModelError,
    ChunkNotChecked,
    DraftRead,
    DraftRefused,
    ReadFinding,
    RefusalReason,
)
from exposure_check.core.report import ExitFlag, read_flags
from exposure_check.core.wording import model_error_text, part_not_checked_text, refusal_text

_FINDINGS = "Draft findings (advisory: the model misses some details):"
_NONE_KEPT = "  None kept. This does not mean the draft cannot expose a source."
_MODEL_ERRORS = "Model errors (proposals not kept):"
_NONE = "  None."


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
        return f"The draft was not checked: {refusal_text(read.reason)}"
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
    return ExitFlag.NOT_CHECKED if isinstance(read, DraftRefused) else read_flags(read)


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
    return f"  {label}: {model_error_text(error.reason)}"


def _chunk_error_line(error: ChunkModelError) -> str:
    return f"  Chunk {error.chunk} proposal {error.proposal}: {model_error_text(error.reason)}"


def _not_checked_line(item: ChunkNotChecked) -> str:
    return f"  Chunk {item.chunk}: {part_not_checked_text(item.reason)}"
