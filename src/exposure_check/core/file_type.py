"""Tell a file's type from its first bytes.

The name of a file is never used: an extension is whatever someone typed. A
signature counts only at the very start of the file. Some readers accept a PDF
with other bytes before its header; here such a file has no known type, so it
is reported as not checked, which is the safe way to be wrong.
"""

from enum import StrEnum
from typing import Final


class FileType(StrEnum):
    """The types this tool recognises. Word, Excel and PowerPoint files are all `ZIP`."""

    JPEG = "jpeg"
    PNG = "png"
    TIFF = "tiff"
    WEBP = "webp"
    PDF = "pdf"
    ZIP = "zip"


_SIGNATURES: Final[tuple[tuple[bytes, FileType], ...]] = (
    (b"\xff\xd8\xff", FileType.JPEG),
    (b"\x89PNG\r\n\x1a\n", FileType.PNG),
    # Little-endian and big-endian, then the same two for BigTIFF.
    (b"II*\x00", FileType.TIFF),
    (b"MM\x00*", FileType.TIFF),
    (b"II+\x00", FileType.TIFF),
    (b"MM\x00+", FileType.TIFF),
    (b"%PDF-", FileType.PDF),
    (b"PK\x03\x04", FileType.ZIP),
)

# What may come before a signature in a draft: a UTF-8 byte order mark and
# ASCII whitespace, in any order. No signature starts with any of these bytes.
_BEFORE_A_DRAFT: Final = b"\xef\xbb\xbf \t\r\n\v\f"
_RTF: Final = b"{\\rtf"

# How many bytes `detect_file_type` needs. WebP's signature is the longest:
# "RIFF", four bytes of size, then "WEBP".
HEAD_LENGTH: Final = 12


def detect_file_type(head: bytes) -> FileType | None:
    """The type of a file that starts with `head`, or None when it is not one we know."""
    if head[:4] == b"RIFF" and head[8:12] == b"WEBP":
        return FileType.WEBP
    for signature, file_type in _SIGNATURES:
        if head.startswith(signature):
            return file_type
    return None


def looks_like_plain_text(raw: bytes) -> bool:
    """Whether a draft that starts with `raw` could be plain text in UTF-8.

    Some other formats are valid UTF-8, and the model would be reading their
    source and finding nothing. Stricter than `detect_file_type`, because here
    the careful answer is to refuse: a signature counts after whitespace too.
    A NUL is never in plain text, and is every other byte of English in UTF-16.
    """
    start = raw.lstrip(_BEFORE_A_DRAFT)
    return b"\x00" not in raw and not start.startswith(_RTF) and detect_file_type(start) is None
