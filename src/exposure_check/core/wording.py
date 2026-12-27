"""Plain English for every reason in the report, shared with the `dev` command.

Each lookup is an exhaustive match, so a new reason with no wording fails the
type check. Every text is a sentence that follows "Not checked:" or a similar
label, and none holds a value from a file, the draft or the model.
"""

from typing import Final, Literal, assert_never

from exposure_check.core.draft import MAX_PROPOSALS, ModelErrorReason
from exposure_check.core.draft_read import NotCheckedReason, RefusalReason
from exposure_check.core.file_read import MetadataKind, ReadGap
from exposure_check.core.file_type import FileType
from exposure_check.core.office_wording import office_gap_text, office_kind_name
from exposure_check.core.report import (
    MAX_DRAFT_BYTES,
    READ_TIMEOUT_SECONDS,
    DraftGap,
    DraftNotCheckedReason,
    FileGap,
    FileNotCheckedReason,
    OpenFailure,
    ReadFailure,
)

NOT_A_CLEARANCE: Final = (
    "A run with no findings is not a clearance:"
    " these files and this text may still expose a source."
)
DRAFT_READ_IS_ADVISORY: Final = (
    "The draft read is advisory: the model misses some details and flags others wrongly."
)


def file_type_name(file_type: FileType) -> str:
    match file_type:
        case FileType.JPEG:
            name = "JPEG image"
        case FileType.PNG:
            name = "PNG image"
        case FileType.TIFF:
            name = "TIFF image"
        case FileType.WEBP:
            name = "WebP image"
        case FileType.PDF:
            name = "PDF"
        case FileType.ZIP:
            name = "ZIP-based file"
        case FileType.WORD:
            name = "Word file"
        case FileType.EXCEL:
            name = "Excel file"
        case FileType.POWERPOINT:
            name = "PowerPoint file"
        case FileType.OPEN_DOCUMENT:
            name = "OpenDocument file"
        case FileType.OLE:
            name = "Office file with a password, or in the older format (.doc, .xls, .ppt)"
        case _:
            assert_never(file_type)
    return name


def file_not_checked_text(reason: FileNotCheckedReason) -> str:
    match reason:
        case OpenFailure():
            return _open_failure_text(reason)
        case ReadFailure():
            return _read_failure_text(reason)
        case ReadGap():
            return _read_gap_text(reason)
        case FileGap.UNKNOWN_TYPE:
            return "the start of the file does not match any type this tool knows."
        case FileGap.TYPE_NOT_SUPPORTED:
            return "this version cannot check files of this type yet."
        case FileGap.PRINTER_DOTS:
            return "this version cannot look for printer tracking dots yet."
        case _:
            assert_never(reason)


def draft_not_checked_text(reason: DraftNotCheckedReason) -> str:
    # One return, so the table stays one exhaustive match.
    match reason:
        case OpenFailure.FOLDER:
            text = "it is a folder. Give the file that holds the draft."
        case OpenFailure():
            text = _open_failure_text(reason)
        case RefusalReason():
            text = refusal_text(reason)
        case DraftGap.NO_MODEL:
            text = "no model was named to read it. Name one from your Ollama with --model."
        case DraftGap.READ_TURNED_OFF:
            text = "the draft read was turned off with --no-draft-read."
        case DraftGap.NOT_UTF8:
            text = "it is not UTF-8 text. Save it as plain text in UTF-8."
        case DraftGap.NOT_PLAIN_TEXT:
            text = (
                "it is not plain text in UTF-8, but another format or encoding, such as RTF,"
                " a PDF, a Word file or UTF-16. Save it as plain text in UTF-8."
            )
        case DraftGap.TOO_LARGE:
            text = (
                f"it is larger than {MAX_DRAFT_BYTES // (1024 * 1024)} MiB, about 170,000 words."
                " Give only the text of the story."
            )
        case _:
            assert_never(reason)
    return text


def _open_failure_text(reason: OpenFailure) -> str:
    match reason:
        case OpenFailure.MISSING:
            text = "there is no file at this path."
        case OpenFailure.LINK:
            text = "it is a link, which is not followed. Give the path of the file itself."
        case OpenFailure.FOLDER:
            text = "it is a folder. Give the files in it one by one."
        case OpenFailure.NOT_REGULAR:
            text = "it is a pipe, a device or a socket, not an ordinary file."
        case OpenFailure.REPLACED:
            text = "the file was replaced by another while it was being opened."
        case OpenFailure.UNREADABLE:
            text = "the file could not be read. Check its permissions."
        case _:
            assert_never(reason)
    return text


def _read_failure_text(reason: ReadFailure) -> str:
    match reason:
        case ReadFailure.TIMED_OUT:
            text = f"reading it took more than {READ_TIMEOUT_SECONDS} seconds, so it was stopped."
        case ReadFailure.OUT_OF_MEMORY:
            text = "reading it ran out of memory, so it was stopped."
        case ReadFailure.DISK_FAILED:
            text = "the disk or drive it is on gave an error while it was being read."
        case ReadFailure.CRASHED:
            text = "the separate process reading it stopped unexpectedly."
        case ReadFailure.UNUSABLE_RESULT:
            text = "the separate process reading it gave a result that could not be used."
        case ReadFailure.NOT_STARTED:
            text = "the separate process that reads it could not be started."
        case _:
            assert_never(reason)
    return text


def _read_gap_text(reason: ReadGap) -> str:
    # One return, so the table stays one exhaustive match.
    match reason:
        case ReadGap.DAMAGED:
            text = "it is damaged or ends early, so some of its metadata could not be read."
        case ReadGap.MAKER_NOTES:
            text = "it has notes in the camera maker's own format, which this version cannot read."
        case ReadGap.PHOTOSHOP_DATA:
            text = "it has IPTC or other Photoshop data, which this version cannot read."
        case ReadGap.COLOUR_PROFILE:
            text = "it has a colour profile, which can name a device. This version cannot read it."
        case ReadGap.SPLIT_XMP:
            text = "it has XMP metadata split over several parts, which this version cannot read."
        case ReadGap.REFUSED_XMP:
            text = "its XMP metadata has a document type, which can hide text, so it was not read."
        case ReadGap.CONTENT_CREDENTIALS:
            text = (
                "it has C2PA content credentials, or a link to them,"
                " which this version cannot read yet."
            )
        case ReadGap.TOO_LARGE_PART | ReadGap.TOO_MANY_PICTURES | ReadGap.TOO_MUCH_METADATA:
            text = _limit_text(reason)
        case ReadGap.DATA_AFTER_END:
            text = "it has data after the end of the image, which this version cannot read."
        case ReadGap.UNUSED_DATA:
            text = "its EXIF holds data that no field points to, which this version cannot read."
        case _:
            text = office_gap_text(reason)
    return text


def _limit_text(
    reason: Literal[ReadGap.TOO_LARGE_PART, ReadGap.TOO_MANY_PICTURES, ReadGap.TOO_MUCH_METADATA],
) -> str:
    match reason:
        case ReadGap.TOO_LARGE_PART:
            return "a part of its metadata is larger than this version reads."
        case ReadGap.TOO_MANY_PICTURES:
            return "it holds more pictures than this version reads, so the rest were not read."
        case ReadGap.TOO_MUCH_METADATA:
            return "it has more metadata than this version reads, so the rest was not read."
        case _:
            assert_never(reason)


def metadata_kind_name(kind: MetadataKind) -> str:
    """What comes before a field's name. Empty for a preview, whose name says it all."""
    match kind:
        case MetadataKind.EXIF:
            name = "EXIF"
        case MetadataKind.GPS:
            name = "GPS"
        case MetadataKind.XMP:
            name = "XMP"
        case MetadataKind.PNG_TEXT:
            name = "PNG text"
        case MetadataKind.JPEG:
            name = "JPEG"
        case MetadataKind.PNG:
            name = "PNG"
        case MetadataKind.WEBP:
            name = "WebP"
        case MetadataKind.PREVIEW:
            name = ""
        case _:
            name = office_kind_name(kind)
    return name


def unknown_fields_text(total: int) -> str:
    fields = "1 metadata field" if total == 1 else f"{total:,} metadata fields"
    return f"{fields} this version does not know, or whose value it did not expect"


def model_error_text(reason: ModelErrorReason) -> str:
    match reason:
        case ModelErrorReason.UNKNOWN_CATEGORY:
            return "its category is not one of ours."
        case ModelErrorReason.NO_PASSAGES:
            return "it quotes no passage."
        case ModelErrorReason.TOO_MANY_PASSAGES:
            return "it quotes more passages than the cap allows."
        case ModelErrorReason.EMPTY_PASSAGE:
            return "a passage is empty."
        case ModelErrorReason.PASSAGE_TOO_LONG:
            return "a passage is longer than the cap allows."
        case ModelErrorReason.PASSAGE_NOT_IN_DRAFT:
            return "a passage does not appear in the draft, even allowing for spacing."
        case _:
            assert_never(reason)


def part_not_checked_text(reason: NotCheckedReason) -> str:
    # One return, so the table of seven reasons stays one exhaustive match.
    match reason:
        case NotCheckedReason.REQUEST_FAILED:
            text = "the request to the model server failed."
        case NotCheckedReason.TIMED_OUT:
            text = "the model server did not answer in time."
        case NotCheckedReason.REDIRECTED:
            text = "the model server answered with a redirect, which is not followed."
        case NotCheckedReason.REPLY_TOO_LARGE:
            text = "the reply was larger than the cap allows."
        case NotCheckedReason.MALFORMED_REPLY:
            text = "the reply did not have the expected shape."
        case NotCheckedReason.CUT_SHORT:
            text = "the reply was cut short at its length limit."
        case NotCheckedReason.OVER_PROPOSAL_CAP:
            text = (
                f"the reply had more than {MAX_PROPOSALS} proposals;"
                " those within the cap were still checked."
            )
        case _:
            assert_never(reason)
    return text


def refusal_text(reason: RefusalReason) -> str:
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
