"""Open the files and the draft, and read no more of them than is needed.

A path is looked at without following a link, opened without blocking, and
looked at again once open. A link could point at a file other than the one
about to be published, a pipe can block for ever, and a device can be read for
ever. No error message from the system is kept.
"""

import os
import stat
import sys
from pathlib import Path
from typing import BinaryIO, Final

from exposure_check.core.file_type import HEAD_LENGTH, looks_like_plain_text
from exposure_check.core.report import MAX_DRAFT_BYTES, DraftGap, OpenFailure

if sys.platform == "win32":
    # Windows has neither flag, and needs O_BINARY to leave the bytes as they
    # are. The second look at the open file still applies.
    _OPEN_FLAGS: Final = os.O_RDONLY | os.O_BINARY | os.O_NOINHERIT
else:
    _OPEN_FLAGS: Final = os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK


def read_head(path: Path) -> bytes | OpenFailure:
    """The first bytes of the file, enough to tell its type, or why it did not open."""
    try:
        opened = _open_regular(path)
        if isinstance(opened, OpenFailure):
            return opened
        with opened:
            return opened.read(HEAD_LENGTH)
    except OSError as error:
        return _failure_for(error)


def read_draft_text(path: Path) -> str | OpenFailure | DraftGap:
    """The draft as text with `\\n` line endings and no byte order mark, or why not."""
    try:
        opened = _open_regular(path)
        if isinstance(opened, OpenFailure):
            return opened
        with opened:
            # One byte past the cap tells a draft that is too large from one that just fits.
            raw = opened.read(MAX_DRAFT_BYTES + 1)
    except OSError as error:
        return _failure_for(error)
    # First, because "not plain text" is the more useful answer for a large PDF.
    if not looks_like_plain_text(raw):
        return DraftGap.NOT_PLAIN_TEXT
    if len(raw) > MAX_DRAFT_BYTES:
        return DraftGap.TOO_LARGE
    try:
        text = raw.decode("utf-8-sig")
    except UnicodeDecodeError:
        # The decoder's message quotes the byte it could not read.
        return DraftGap.NOT_UTF8
    return text.replace("\r\n", "\n").replace("\r", "\n")


def _open_regular(path: Path) -> BinaryIO | OpenFailure:
    before = path.lstat()
    refusal = _refusal_for(before.st_mode)
    if refusal is not None:
        return refusal
    # Not Path.open: it follows links and blocks on a pipe.
    opened = os.fdopen(os.open(path, _OPEN_FLAGS), "rb")
    try:
        after = os.fstat(opened.fileno())
        is_same = stat.S_ISREG(after.st_mode) and os.path.samestat(before, after)
    except OSError:
        opened.close()
        raise
    if not is_same:
        opened.close()
        return OpenFailure.REPLACED
    return opened


def _refusal_for(mode: int) -> OpenFailure | None:
    if stat.S_ISREG(mode):
        return None
    if stat.S_ISLNK(mode):
        return OpenFailure.LINK
    if stat.S_ISDIR(mode):
        return OpenFailure.FOLDER
    return OpenFailure.NOT_REGULAR


def _failure_for(error: OSError) -> OpenFailure:
    # NotADirectoryError: a path such as `memo.pdf/page`, where nothing can be.
    if isinstance(error, FileNotFoundError | NotADirectoryError):
        return OpenFailure.MISSING
    return OpenFailure.UNREADABLE
