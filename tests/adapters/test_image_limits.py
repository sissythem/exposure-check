"""The limits that keep the reader of images alive, and what it does when a disk fails.

Each limit is lowered here, so that no test needs a large file.
"""

import errno
import io
import struct
import sys
from types import SimpleNamespace
from typing import BinaryIO

import pytest
from image_files import (
    LONG,
    OWNER,
    XMP_NAME,
    Jpeg,
    Tag,
    chunk,
    creator,
    exif_segment,
    jpeg,
    jpeg_strip,
    page,
    png,
    segment,
    short,
    text,
    tiff,
    webp,
)

from exposure_check.adapters import (
    exif,
    image_blocks,
    images,
    jpeg_blocks,
    tiff_directories,
    worker,
)
from exposure_check.adapters import xmp as xmp_module
from exposure_check.adapters.byte_reader import DiskError, mark_disk_errors
from exposure_check.adapters.exit_codes import DISK_FAILED
from exposure_check.core.file_read import Inspection, ReadGap

HIDDEN = OWNER.encode()
COMMENTED = jpeg(segment(0xFE, HIDDEN))


def _inspect(raw: bytes) -> Inspection:
    inspection = worker.inspect_file(mark_disk_errors(io.BytesIO(raw))).inspection
    assert inspection is not None
    return inspection


def _comments(inspection: Inspection) -> int:
    return sum(item.field == "comment" for item in inspection.observations)


def test_xmp_past_the_limit_for_the_whole_file_is_not_read(monkeypatch: pytest.MonkeyPatch) -> None:
    block = segment(0xE1, XMP_NAME + creator())
    monkeypatch.setattr(images, "MAX_XMP_BYTES_IN_ALL", 2 * len(creator()))

    assert _inspect(jpeg(block, block)).gaps == ()
    assert _inspect(jpeg(block, block, block)).gaps == (ReadGap.TOO_LARGE_PART,)


def _with_thumbnails(count: int) -> bytes:
    thumbnail = segment(0xE0, b"JFXX\0\x10" + jpeg())
    return jpeg(*[thumbnail] * count)


def test_pictures_past_the_limit_in_bytes_are_not_read(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(images, "MAX_PICTURE_BYTES_IN_ALL", 2 * len(jpeg()))

    assert _inspect(_with_thumbnails(2)).gaps == ()
    assert _inspect(_with_thumbnails(3)).gaps == (ReadGap.TOO_MANY_PICTURES,)


def test_pictures_past_the_limit_in_number_are_not_read(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(images, "MAX_PICTURES", 2)

    assert _inspect(_with_thumbnails(2)).gaps == ()
    assert _inspect(_with_thumbnails(3)).gaps == (ReadGap.TOO_MANY_PICTURES,)


@pytest.mark.parametrize("raw", [jpeg(), png(), webp()], ids=["JPEG", "PNG", "WebP"])
def test_a_file_of_too_many_blocks_is_stopped(raw: bytes, monkeypatch: pytest.MonkeyPatch) -> None:
    for module in (image_blocks, jpeg_blocks):
        monkeypatch.setattr(module, "MAX_BLOCKS", 1)

    assert _inspect(raw).gaps == (ReadGap.TOO_MUCH_METADATA,)


def test_a_block_that_is_too_large_is_not_read(monkeypatch: pytest.MonkeyPatch) -> None:
    author = b"Author\0" + HIDDEN
    monkeypatch.setattr(image_blocks, "MAX_BLOCK_BYTES", len(author) - 1)

    for raw in (png(chunk(b"tEXt", author)), webp((b"EXIF", author))):
        assert _inspect(raw) == Inspection((), (ReadGap.TOO_LARGE_PART,))


def test_a_thumbnail_that_is_too_large_is_found_and_not_read(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setattr(exif, "MAX_BLOCK_BYTES", len(COMMENTED) - 1)

    inspection = _inspect(jpeg(exif_segment((), (Jpeg(COMMENTED),))))

    assert [item.field for item in inspection.observations][-1] == "Thumbnail in EXIF"
    assert inspection.gaps == (ReadGap.TOO_LARGE_PART,)


def test_tags_past_the_limit_are_not_read(monkeypatch: pytest.MonkeyPatch) -> None:
    raw = jpeg(exif_segment((text(0x13B, OWNER), short(0x112, 1))))

    monkeypatch.setattr(exif, "MAX_TAGS", 2)
    assert _inspect(raw).gaps == ()
    monkeypatch.setattr(exif, "MAX_TAGS", 1)
    assert _inspect(raw).gaps == (ReadGap.TOO_MUCH_METADATA,)


def test_one_block_of_xmp_that_is_too_large_is_not_read(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(xmp_module, "MAX_XMP_BYTES", len(creator()) - 1)

    assert _inspect(webp((b"XMP ", creator()))) == Inspection((), (ReadGap.TOO_LARGE_PART,))


def test_values_that_overlap_are_stopped(monkeypatch: pytest.MonkeyPatch) -> None:
    # Five tags that share one value, in a file that could hold it once.
    size = 10_000
    tags = [Tag(0x5000 + number, 129, size, struct.pack("<I", 8)) for number in range(5)]
    raw = tiff(page(*tags)) + b"Z" * size

    assert _inspect(raw).gaps == ()
    monkeypatch.setattr(exif, "SHARED_BYTES", 0)
    assert _inspect(raw).gaps == (ReadGap.DAMAGED,)


def test_jpeg_strips_that_overlap_are_stopped(monkeypatch: pytest.MonkeyPatch) -> None:
    count = 100

    def build(offset: int) -> bytes:
        return tiff(
            page(
                short(0x103, 7),
                Tag(0x144, LONG, count, struct.pack("<I", offset) * count),
                Tag(0x145, LONG, count, struct.pack("<I", len(COMMENTED)) * count),
            )
        )

    raw = build(len(build(0))) + COMMENTED

    assert _comments(_inspect(raw)) == count
    monkeypatch.setattr(exif, "SHARED_BYTES", 0)
    stopped = _inspect(raw)
    assert _comments(stopped) < 10
    assert stopped.gaps == (ReadGap.DAMAGED,)


def test_a_strip_that_is_too_large_is_not_read(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(exif, "MAX_BLOCK_BYTES", len(COMMENTED) - 1)

    inspection = _inspect(jpeg_strip(COMMENTED))

    assert _comments(inspection) == 0
    assert inspection.gaps == (ReadGap.TOO_LARGE_PART,)


def test_a_value_of_a_tag_that_is_too_large_is_not_read(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(tiff_directories, "MAX_BLOCK_BYTES", len(HIDDEN))

    inspection = _inspect(tiff(page(Tag(0x13B, 129, len(HIDDEN) + 1, HIDDEN + b"\0"))))

    assert "Artist" not in [item.field for item in inspection.observations]
    assert inspection.gaps == (ReadGap.TOO_LARGE_PART,)


# --- A disk that fails ---


class _FailingDisk(io.BytesIO):
    """Its error quotes a value, as a system's message can quote a path."""

    def __init__(self, raw: bytes, *, fails_on: str) -> None:
        super().__init__(raw)
        self._fails_on = fails_on
        self._seeks = 0

    def read(self, size: int | None = -1, /) -> bytes:
        if self._fails_on == "read":
            raise OSError(errno.EIO, OWNER)
        return super().read(size)

    def seek(self, offset: int, whence: int = io.SEEK_SET, /) -> int:
        # The first two only find how large the file is.
        self._seeks += 1
        if self._fails_on == "seek" and self._seeks > 2:
            raise OSError(errno.EIO, OWNER)
        return super().seek(offset, whence)


def test_a_disk_that_fails_on_a_seek_is_not_taken_for_a_damaged_file() -> None:
    # Larger than one buffer, so that the seek reaches the disk.
    raw = png(chunk(b"IDAT", bytes(1_000_000)))

    with pytest.raises(DiskError):
        worker.inspect_file(mark_disk_errors(_FailingDisk(raw, fails_on="seek")))


class _ExitError(Exception):
    pass


def test_the_worker_marks_the_errors_of_its_own_input(monkeypatch: pytest.MonkeyPatch) -> None:
    codes: list[int] = []

    def leave(code: int) -> None:
        codes.append(code)
        raise _ExitError

    def output() -> BinaryIO:
        return io.BytesIO()

    def no_limits(**_: int) -> None:
        pass

    disk = SimpleNamespace(buffer=_FailingDisk(jpeg(), fails_on="read"))
    monkeypatch.setattr(sys, "stdin", disk)
    monkeypatch.setattr("exposure_check.adapters.worker._take_standard_output", output)
    monkeypatch.setattr("exposure_check.adapters.worker.os._exit", leave)
    if sys.platform != "win32":
        monkeypatch.setattr("exposure_check.adapters.worker.limits.set_limits", no_limits)

    with pytest.raises(_ExitError):
        worker.serve(worker.inspect_file)

    assert codes == [DISK_FAILED]
