"""The report as data: what was found, what could not be checked, and the exit flags.

Both renderers print this and nothing else, so text and JSON say the same
things. A draft that was read and a draft that was not are different types, and
only the first has findings, so a refusal cannot come out as a draft with
nothing found. A file says for itself whether "nothing was found" would be true.
"""

from collections import Counter
from collections.abc import Iterable
from dataclasses import dataclass
from enum import IntFlag, StrEnum
from typing import Final

from exposure_check.core.draft import Category, FoundPassage, ModelErrorReason, Place
from exposure_check.core.draft_read import (
    DraftRead,
    DraftRefused,
    NotCheckedReason,
    RefusalReason,
)
from exposure_check.core.file_read import FileRead, ReadGap
from exposure_check.core.file_type import FileType
from exposure_check.core.rules import FileFinding, UnknownFields, judge

# A journalist who changes one copy of a passage must know about the others.
# The total and the passage are enough to search for those past the tenth.
MAX_PLACES_SHOWN: Final = 10

# About 170,000 words, longer than most books, so more is likely the wrong
# file. It is also about 100 parts for the model, at several seconds or more
# each, and a bound on what is held in memory.
MAX_DRAFT_BYTES: Final = 1024 * 1024

# What a worker process gets to read one file. A file of hundreds of megabytes
# on a slow drive needs the time. The memory is address space, which libraries
# reserve well beyond what they use.
READ_TIMEOUT_SECONDS: Final = 60
MAX_READ_MEMORY_BYTES: Final = 2 * 1024**3


class ExitFlag(IntFlag):
    """The parts of the exit code. 0 means nothing was found or left unchecked."""

    FOUND = 1
    NOT_CHECKED = 2


class OpenFailure(StrEnum):
    """Why a file, or the draft, could not be opened and read."""

    MISSING = "missing"
    LINK = "link"
    FOLDER = "folder"
    NOT_REGULAR = "not_regular"
    REPLACED = "replaced"
    UNREADABLE = "unreadable"


class ReadFailure(StrEnum):
    """Why the worker process that reads a file gave no result."""

    TIMED_OUT = "timed_out"
    OUT_OF_MEMORY = "out_of_memory"
    DISK_FAILED = "disk_failed"
    CRASHED = "crashed"
    UNUSABLE_RESULT = "unusable_result"
    NOT_STARTED = "not_started"


class FileGap(StrEnum):
    """What was not checked in a file that did open."""

    UNKNOWN_TYPE = "unknown_type"
    TYPE_NOT_SUPPORTED = "type_not_supported"
    PRINTER_DOTS = "printer_dots"


class DraftGap(StrEnum):
    """Why the draft was not handed to the model, other than a failure to open it."""

    NO_MODEL = "no_model"
    READ_TURNED_OFF = "read_turned_off"
    NOT_UTF8 = "not_utf8"
    NOT_PLAIN_TEXT = "not_plain_text"
    TOO_LARGE = "too_large"


type FileNotCheckedReason = OpenFailure | ReadFailure | FileGap | ReadGap
type DraftNotCheckedReason = OpenFailure | DraftGap | RefusalReason


@dataclass(frozen=True, slots=True)
class FileReport:
    """One file. `file_type` is None when the file was not read or its type is unknown."""

    path: str
    file_type: FileType | None
    not_checked: tuple[FileNotCheckedReason, ...]
    findings: tuple[FileFinding, ...] = ()
    unknown_fields: UnknownFields | None = None
    was_inspected: bool = False

    @property
    def has_result(self) -> bool:
        """Whether "nothing was found" would mean something.

        Not for a damaged file: what was lost could be the one thing to find.
        Nor for a ZIP that stayed a ZIP: nobody could tell what it holds.
        """
        is_whole = (
            self.was_inspected
            and ReadGap.DAMAGED not in self.not_checked
            and self.file_type is not FileType.ZIP
        )
        return bool(self.findings) or is_whole

    @property
    def exit_flags(self) -> ExitFlag:
        found = ExitFlag.FOUND if self.findings else ExitFlag(0)
        has_gap = bool(self.not_checked) or self.unknown_fields is not None
        return found | (ExitFlag.NOT_CHECKED if has_gap else ExitFlag(0))


@dataclass(frozen=True, slots=True)
class ReportedPassage:
    """A passage in the draft's own words, its first places, and how many there are in all."""

    text: str
    places: tuple[Place, ...]
    total_places: int

    @property
    def places_left_out(self) -> int:
        return self.total_places - len(self.places)


@dataclass(frozen=True, slots=True)
class ReportedFinding:
    category: Category
    passages: tuple[ReportedPassage, ...]


@dataclass(frozen=True, slots=True)
class NotKept:
    """How many of the model's suggestions failed our checks for one reason."""

    reason: ModelErrorReason
    count: int


@dataclass(frozen=True, slots=True)
class PartNotChecked:
    """A part of the draft, counted from 1, that counts as not checked."""

    part: int
    reason: NotCheckedReason


@dataclass(frozen=True, slots=True)
class DraftReport:
    """A draft that was sent to the model."""

    path: str
    part_count: int
    findings: tuple[ReportedFinding, ...]
    not_kept: tuple[NotKept, ...]
    not_checked: tuple[PartNotChecked, ...]

    @property
    def has_result(self) -> bool:
        """Whether "nothing was found" would mean something: a part was checked in full."""
        return bool(self.findings) or len(self.not_checked) < self.part_count


@dataclass(frozen=True, slots=True)
class DraftNotChecked:
    """A draft none of which was checked. It has no findings field, on purpose."""

    path: str
    reason: DraftNotCheckedReason


@dataclass(frozen=True, slots=True)
class Report:
    """One run. `draft` is None when no draft was given."""

    files: tuple[FileReport, ...]
    draft: DraftReport | DraftNotChecked | None

    @property
    def exit_flags(self) -> ExitFlag:
        flags = ExitFlag(0)
        for file in self.files:
            flags |= file.exit_flags
        if isinstance(self.draft, DraftNotChecked):
            flags |= ExitFlag.NOT_CHECKED
        elif self.draft is not None:
            flags |= read_flags(self.draft)
        return flags


def read_flags(read: DraftRead | DraftReport) -> ExitFlag:
    """The flags for a draft that was read. Suggestions that were not kept set none."""
    found = ExitFlag.FOUND if read.findings else ExitFlag(0)
    return found | (ExitFlag.NOT_CHECKED if read.not_checked else ExitFlag(0))


def report_file(
    path: str, outcome: FileRead | OpenFailure | ReadFailure, *, is_scan: bool
) -> FileReport:
    """The report on one file, from what was read or the reason nothing was."""
    dots = (FileGap.PRINTER_DOTS,) if is_scan else ()
    if isinstance(outcome, OpenFailure | ReadFailure):
        return FileReport(path=path, file_type=None, not_checked=(outcome, *dots))
    file_type, inspection = outcome.file_type, outcome.inspection
    if inspection is None:
        gap = FileGap.TYPE_NOT_SUPPORTED if file_type else FileGap.UNKNOWN_TYPE
        return FileReport(path=path, file_type=file_type, not_checked=(gap, *dots))
    findings, unknown_fields = judge(inspection.observations)
    return FileReport(
        path=path,
        file_type=file_type,
        not_checked=(*inspection.gaps, *dots),
        findings=findings,
        unknown_fields=unknown_fields,
        was_inspected=True,
    )


def report_draft(path: str, outcome: DraftRead | DraftRefused) -> DraftReport | DraftNotChecked:
    """The report on a draft that was handed to the model's adapter."""
    if isinstance(outcome, DraftRefused):
        return DraftNotChecked(path=path, reason=outcome.reason)
    return DraftReport(
        path=path,
        part_count=outcome.chunk_count,
        findings=tuple(
            ReportedFinding(
                category=finding.category,
                passages=tuple(_first_places(passage) for passage in finding.passages),
            )
            for finding in outcome.findings
        ),
        not_kept=_count_by_reason(error.reason for error in outcome.model_errors),
        not_checked=tuple(
            PartNotChecked(part=item.chunk + 1, reason=item.reason) for item in outcome.not_checked
        ),
    )


def _first_places(passage: FoundPassage) -> ReportedPassage:
    return ReportedPassage(
        text=passage.text,
        places=passage.places[:MAX_PLACES_SHOWN],
        total_places=len(passage.places),
    )


def _count_by_reason(reasons: Iterable[ModelErrorReason]) -> tuple[NotKept, ...]:
    counts = Counter(reasons)
    # In the enum's order, so two runs that lose the same suggestions print the same.
    return tuple(
        NotKept(reason=reason, count=counts[reason])
        for reason in ModelErrorReason
        if counts[reason]
    )
