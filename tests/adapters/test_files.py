import os
from collections.abc import Callable
from pathlib import Path

import pytest

from exposure_check.adapters.files import open_regular, read_draft_text
from exposure_check.core.report import MAX_DRAFT_BYTES, DraftGap, OpenFailure

type Read = Callable[[Path], str | bytes]


def _open_and_read(path: Path) -> bytes | OpenFailure:
    """Read a file as a worker would, through the open file the command hands it."""
    opened = open_regular(path)
    if isinstance(opened, OpenFailure):
        return opened
    with opened:
        return opened.read()


READERS = pytest.mark.parametrize("read", [_open_and_read, read_draft_text])


@pytest.fixture
def draft(tmp_path: Path) -> Path:
    path = tmp_path / "draft.md"
    path.write_text("The leak was logged at night.", encoding="utf-8")
    return path


def test_a_file_is_opened_at_its_start_and_read_as_it_is(draft: Path) -> None:
    draft.write_bytes(b"%PDF-1.7\r\n\x00")

    assert _open_and_read(draft) == b"%PDF-1.7\r\n\x00"


@READERS
def test_a_link_is_refused_even_when_it_points_at_a_readable_file(read: Read, draft: Path) -> None:
    link = draft.with_name("link.md")
    link.symlink_to(draft)

    assert read(link) is OpenFailure.LINK


@READERS
def test_a_folder_is_refused(read: Read, tmp_path: Path) -> None:
    assert read(tmp_path) is OpenFailure.FOLDER


@READERS
@pytest.mark.usefixtures("time_limit")
def test_a_pipe_is_refused_without_waiting_for_it(read: Read, tmp_path: Path) -> None:
    pipe = tmp_path / "pipe"
    os.mkfifo(pipe)

    assert read(pipe) is OpenFailure.NOT_REGULAR


@READERS
def test_a_path_with_no_file_is_missing(read: Read, draft: Path) -> None:
    assert read(draft.with_name("absent.md")) is OpenFailure.MISSING
    assert read(draft / "page") is OpenFailure.MISSING


@READERS
def test_a_file_that_may_not_be_read_is_reported(
    read: Read, draft: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    # Raised here because file permissions do not stop a test run by root.
    def refuse(*_: object) -> int:
        raise PermissionError

    monkeypatch.setattr(os, "open", refuse)

    assert read(draft) is OpenFailure.UNREADABLE


def _swap_for_file(path: Path) -> None:
    other = path.with_name("other.md")
    other.write_text("Another file.", encoding="utf-8")
    other.replace(path)


def _swap_for_pipe(path: Path) -> None:
    path.unlink()
    os.mkfifo(path)


def _swap_for_link(path: Path) -> None:
    path.rename(path.with_name("moved.md"))
    path.symlink_to(path.with_name("moved.md"))


@READERS
@pytest.mark.parametrize(
    ("swap", "expected"),
    [
        pytest.param(_swap_for_file, OpenFailure.REPLACED, id="another file"),
        pytest.param(_swap_for_pipe, OpenFailure.REPLACED, id="a pipe"),
        pytest.param(_swap_for_link, OpenFailure.UNREADABLE, id="a link to the same file"),
    ],
)
@pytest.mark.usefixtures("time_limit")
def test_a_file_swapped_after_the_first_look_is_refused(
    read: Read,
    swap: Callable[[Path], None],
    expected: OpenFailure,
    draft: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    real_open = os.open

    def swap_then_open(path: Path, flags: int) -> int:
        swap(path)
        return real_open(path, flags)

    monkeypatch.setattr(os, "open", swap_then_open)

    assert read(draft) is expected


@pytest.mark.parametrize(
    ("raw", "expected"),
    [
        pytest.param(b"One\r\n\r\nTwo\r\n", "One\n\nTwo\n", id="Windows line ends"),
        pytest.param(b"One\r\rTwo", "One\n\nTwo", id="old Mac line ends"),
        pytest.param(b"\xef\xbb\xbfOne", "One", id="byte order mark"),
        pytest.param("Café Ω".encode(), "Café Ω", id="accents and Greek"),
        pytest.param(b"", "", id="empty"),
    ],
)
def test_a_draft_is_read_as_text_with_plain_line_ends(
    raw: bytes, expected: str, draft: Path
) -> None:
    draft.write_bytes(raw)

    assert read_draft_text(draft) == expected


def test_a_draft_that_is_not_utf8_is_refused(draft: Path) -> None:
    draft.write_bytes("Café".encode("latin-1"))

    assert read_draft_text(draft) is DraftGap.NOT_UTF8


@pytest.mark.parametrize(
    "raw",
    [
        pytest.param(b"%PDF-1.7\nall ASCII", id="PDF"),
        pytest.param(b"\xef\xbb\xbf%PDF-1.7\n", id="PDF after a byte order mark"),
        pytest.param(b"\r\n \t%PDF-1.7\n", id="PDF after whitespace"),
        pytest.param(b"\n\xef\xbb\xbf\n%PDF-1.7\n", id="PDF after both"),
        pytest.param(b"PK\x03\x04\xff", id="Word"),
        pytest.param(b"{\\rtf1\\ansi The leak.}", id="RTF"),
        pytest.param(b"\xef\xbb\xbf\n{\\rtf1\\ansi The leak.}", id="RTF after a mark and a line"),
        pytest.param("Leak".encode("utf-16"), id="UTF-16 with a byte order mark"),
        pytest.param("Leak".encode("utf-16-le"), id="UTF-16, little-endian"),
        pytest.param("Leak".encode("utf-16-be"), id="UTF-16, big-endian"),
        pytest.param(b"The leak was logged.\x00", id="a NUL at the end"),
    ],
)
def test_a_draft_in_another_format_is_refused(raw: bytes, draft: Path) -> None:
    draft.write_bytes(raw)

    assert read_draft_text(draft) is DraftGap.NOT_PLAIN_TEXT


def test_a_draft_up_to_the_size_cap_is_read_and_one_byte_more_is_refused(draft: Path) -> None:
    draft.write_bytes(b"a" * MAX_DRAFT_BYTES)
    at_the_cap = read_draft_text(draft)
    draft.write_bytes(b"a" * (MAX_DRAFT_BYTES + 1))

    assert at_the_cap == "a" * MAX_DRAFT_BYTES
    assert read_draft_text(draft) is DraftGap.TOO_LARGE
