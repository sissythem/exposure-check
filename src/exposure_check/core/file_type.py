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
