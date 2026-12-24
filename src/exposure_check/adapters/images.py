"""Inspect one image: everything its metadata says, and what was not read.

This runs only inside a worker process. It decides nothing about what a field
gives away; `core/rules.py` does that.
"""

from collections import deque
from collections.abc import Callable, Iterator, Mapping
from typing import BinaryIO, Final

from exposure_check.adapters.byte_reader import ByteReader, DamagedError
from exposure_check.adapters.exif import walk_exif, walk_tiff
from exposure_check.adapters.image_blocks import (
    MAX_PICTURES,
    Block,
    ExifBlock,
    JpegBlock,
    XmpBlock,
    reader_of,
    walk_png,
    walk_webp,
)
from exposure_check.adapters.jpeg_blocks import walk_jpeg
from exposure_check.adapters.xmp import walk_xmp
from exposure_check.core.file_read import (
    MAX_RESULT_BYTES,
    MAX_TEXT_LENGTH,
    Inspection,
    Observation,
    ReadGap,
    encoded_length,
)
from exposure_check.core.file_type import FileType

# Leaves room for the gaps and the shape around the observations.
_MAX_OBSERVED_BYTES: Final = MAX_RESULT_BYTES - 4096
# All of it together. A JPEG can repeat its blocks for hundreds of megabytes.
MAX_XMP_BYTES_IN_ALL: Final = 16 * 1024 * 1024
MAX_PICTURE_BYTES_IN_ALL: Final = 64 * 1024 * 1024

WALKS: Final[Mapping[FileType, Callable[[ByteReader], Iterator[Block]]]] = {
    FileType.JPEG: walk_jpeg,
    FileType.PNG: walk_png,
    FileType.TIFF: walk_tiff,
    FileType.WEBP: walk_webp,
}


def inspect_image(file: BinaryIO, file_type: FileType) -> Inspection:
    """Everything found in an image of a type in `WALKS`. Damage keeps what came before it."""
    inspector = _Inspector()
    try:
        inspector.take(WALKS[file_type](ByteReader(file)))
        inspector.take_waiting()
    except _FullError:
        inspector.gaps.add(ReadGap.TOO_MUCH_METADATA)
    return inspector.result()


class _FullError(Exception):
    """The result holds as much as it may."""


class _Inspector:
    def __init__(self) -> None:
        self.gaps: set[ReadGap] = set()
        self._observations: list[Observation] = []
        self._bytes_left = _MAX_OBSERVED_BYTES
        self._xmp_bytes_left = MAX_XMP_BYTES_IN_ALL
        # Pictures inside other blocks, which can hold more pictures in turn.
        self._pictures: deque[bytes] = deque()
        self._picture_count = 0
        self._picture_bytes_left = MAX_PICTURE_BYTES_IN_ALL

    def result(self) -> Inspection:
        # In the enum's order, so that two runs on one file agree.
        gaps = tuple(gap for gap in ReadGap if gap in self.gaps)
        return Inspection(tuple(self._observations), gaps)

    def take(self, blocks: Iterator[Block]) -> None:
        """Take in every block, and what is inside it, up to where the walk meets damage."""
        try:
            for block in blocks:
                self._take_block(block)
        except DamagedError:
            self.gaps.add(ReadGap.DAMAGED)

    def take_waiting(self) -> None:
        while self._pictures:
            self.take(walk_jpeg(reader_of(self._pictures.popleft())))

    def _take_block(self, block: Block) -> None:
        match block:
            case Observation():
                self._observe(block)
            case ReadGap():
                self.gaps.add(block)
            case ExifBlock():
                self.take(walk_exif(block.data))
            case XmpBlock():
                self._take_xmp(block.data)
            case JpegBlock():
                self._take_picture(block.data)

    def _take_picture(self, data: bytes) -> None:
        self._picture_count += 1
        self._picture_bytes_left -= len(data)
        if self._picture_count > MAX_PICTURES or self._picture_bytes_left < 0:
            self.gaps.add(ReadGap.TOO_MANY_PICTURES)
        else:
            self._pictures.append(data)

    def _take_xmp(self, data: bytes) -> None:
        self._xmp_bytes_left -= len(data)
        if self._xmp_bytes_left < 0:
            self.gaps.add(ReadGap.TOO_LARGE_PART)
        else:
            self.take(walk_xmp(data))

    def _observe(self, observation: Observation) -> None:
        # A file can give a field any name, or none.
        field = observation.field[:MAX_TEXT_LENGTH] or "(no name)"
        kept = Observation(observation.kind, field, observation.value)
        self._bytes_left -= encoded_length(kept)
        if self._bytes_left < 0:
            raise _FullError
        self._observations.append(kept)
