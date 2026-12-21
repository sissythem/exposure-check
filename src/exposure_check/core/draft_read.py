"""Combine the model's replies for each chunk into one read of the whole draft.

The adapter sends each chunk and returns, per chunk, either the reply's text
or why the chunk could not be checked. Here each reply is parsed and checked
against its own chunk (the model must quote what it was shown), and each kept
finding is then placed in the whole draft: every place each passage appears,
including copies in other chunks, because a journalist who changes one copy
must see the others. Findings that come out the same from two overlapping
chunks are shown once.

A read either happened, with findings, model errors and the chunks not
checked, or was refused before any chunk was sent. The two are different
types, so a refusal cannot be read as a draft with nothing found.
"""

from collections.abc import Sequence
from dataclasses import dataclass
from enum import StrEnum

from exposure_check.core.chunks import Chunk
from exposure_check.core.draft import (
    Category,
    FoundPassage,
    ModelErrorReason,
    NearMiss,
    check_proposals,
    find_passage,
)
from exposure_check.core.reply import ReplyFormatError, parse_reply


class NotCheckedReason(StrEnum):
    """Why one chunk counts as not checked."""

    REQUEST_FAILED = "request_failed"
    TIMED_OUT = "timed_out"
    REDIRECTED = "redirected"
    REPLY_TOO_LARGE = "reply_too_large"
    MALFORMED_REPLY = "malformed_reply"
    CUT_SHORT = "cut_short"
    OVER_PROPOSAL_CAP = "over_proposal_cap"


class RefusalReason(StrEnum):
    """Why no chunk of the draft was sent at all. An empty draft is one: nothing was checked."""

    HOST_NOT_LOOPBACK = "host_not_loopback"
    MODEL_IS_CLOUD = "model_is_cloud"
    DRAFT_EMPTY = "draft_empty"
    SERVER_UNREACHABLE = "server_unreachable"
    MODEL_NOT_FOUND = "model_not_found"
    MODEL_IS_REMOTE = "model_is_remote"
    SERVER_REPLY_UNUSABLE = "server_reply_unusable"


@dataclass(frozen=True, slots=True)
class Source:
    """Which proposal, in which chunk's reply, a finding came from."""

    chunk: int
    proposal: int


@dataclass(frozen=True, slots=True)
class ReadFinding:
    """A kept proposal, with every place its passages appear in the whole draft."""

    category: Category
    passages: tuple[FoundPassage, ...]
    sources: tuple[Source, ...]


@dataclass(frozen=True, slots=True)
class ChunkModelError:
    """A proposal that was not kept: where it was, and why. Never its text.

    `near_miss` is set only for a passage not in the draft; see `NearMiss`.
    """

    chunk: int
    proposal: int
    reason: ModelErrorReason
    near_miss: NearMiss | None = None


@dataclass(frozen=True, slots=True)
class ChunkNotChecked:
    """A chunk that counts as not checked, and why."""

    chunk: int
    reason: NotCheckedReason


@dataclass(frozen=True, slots=True)
class DraftRead:
    """The read of a draft whose chunks were sent to the model.

    `not_checked` lists the chunks that count as not checked. A chunk over the
    proposal cap is listed there and still gives the findings kept within it.
    """

    chunk_count: int
    findings: tuple[ReadFinding, ...]
    model_errors: tuple[ChunkModelError, ...]
    not_checked: tuple[ChunkNotChecked, ...]


@dataclass(frozen=True, slots=True)
class DraftRefused:
    """No chunk was sent, so nothing in the draft was checked."""

    reason: RefusalReason


# The text of the model's reply for one chunk, or why there is none to use.
type ChunkReply = str | NotCheckedReason


def combine(draft: str, chunks: Sequence[Chunk], replies: Sequence[ChunkReply]) -> DraftRead:
    """Check each chunk's reply against its chunk, and place what is kept in `draft`."""
    if len(chunks) != len(replies):
        msg = "Each chunk needs exactly one reply."
        raise ValueError(msg)
    findings: dict[tuple[str, tuple[str, ...]], ReadFinding] = {}
    model_errors: list[ChunkModelError] = []
    not_checked: list[ChunkNotChecked] = []
    for chunk, reply in zip(chunks, replies, strict=True):
        outcome = _check_chunk(draft, chunk, reply)
        if outcome.not_checked is not None:
            not_checked.append(ChunkNotChecked(chunk=chunk.index, reason=outcome.not_checked))
        model_errors.extend(outcome.model_errors)
        for finding in outcome.findings:
            _add(findings, finding)
    return DraftRead(
        chunk_count=len(chunks),
        findings=tuple(findings.values()),
        model_errors=tuple(model_errors),
        not_checked=tuple(not_checked),
    )


@dataclass(frozen=True, slots=True)
class _ChunkOutcome:
    findings: tuple[ReadFinding, ...] = ()
    model_errors: tuple[ChunkModelError, ...] = ()
    not_checked: NotCheckedReason | None = None


def _check_chunk(draft: str, chunk: Chunk, reply: ChunkReply) -> _ChunkOutcome:
    if isinstance(reply, NotCheckedReason):
        return _ChunkOutcome(not_checked=reply)
    try:
        proposals = parse_reply(reply)
    except ReplyFormatError:
        return _ChunkOutcome(not_checked=NotCheckedReason.MALFORMED_REPLY)
    check = check_proposals(chunk.text, proposals)
    return _ChunkOutcome(
        findings=tuple(
            ReadFinding(
                category=finding.category,
                # Found again in the whole draft, so copies outside this chunk show too.
                passages=tuple(find_passage(draft, passage.text) for passage in finding.passages),
                sources=(Source(chunk=chunk.index, proposal=finding.proposal),),
            )
            for finding in check.findings
        ),
        model_errors=tuple(
            ChunkModelError(
                chunk=chunk.index,
                proposal=error.proposal,
                reason=error.reason,
                near_miss=error.near_miss,
            )
            for error in check.model_errors
        ),
        not_checked=NotCheckedReason.OVER_PROPOSAL_CAP if check.hit_proposal_cap else None,
    )


def _add(findings: dict[tuple[str, tuple[str, ...]], ReadFinding], finding: ReadFinding) -> None:
    """Add a finding, or add its source to the same finding from an earlier chunk."""
    # Sorted, so the same passages in another order are the same finding.
    key = (finding.category.key, tuple(sorted(passage.text for passage in finding.passages)))
    earlier = findings.get(key)
    if earlier is None:
        findings[key] = finding
        return
    findings[key] = ReadFinding(
        category=earlier.category,
        passages=earlier.passages,
        sources=earlier.sources + finding.sources,
    )
