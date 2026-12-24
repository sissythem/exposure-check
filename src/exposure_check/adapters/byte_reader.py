"""Read a hostile file piece by piece, never past its end and never by guessing.

A length written in a file is a claim. Python reserves the memory for a read
before it looks how much there is, so each length is compared with what is
left first.
"""

import io
from typing import BinaryIO, Final

# More than any metadata block needs. A file can hold a larger one, which is then not read.
MAX_BLOCK_BYTES: Final = 16 * 1024 * 1024

_STEP: Final = 1024 * 1024


class DamagedError(Exception):
    """The file ends early, or does not have the shape its format demands."""


class DiskError(Exception):
    """The file itself could not be read.

    Not an `OSError`: Pillow raises those for bad data and catches them too.
    """


class _Marked(io.RawIOBase):
    """Passes reads on to a file, and turns an error of that file into a `DiskError`."""

    def __init__(self, file: BinaryIO) -> None:
        super().__init__()
        self._file = file
        try:
            self._size = file.seek(0, io.SEEK_END)
            file.seek(0)
        except OSError:
            raise DiskError from None

    def readable(self) -> bool:
        return True

    def seekable(self) -> bool:
        return True

    def readinto(self, buffer: memoryview, /) -> int:  # pyright: ignore[reportIncompatibleMethodOverride] # BufferedReader hands over a memoryview
        try:
            data = self._file.read(len(buffer))
        except OSError:
            raise DiskError from None
        buffer[: len(data)] = data
        return len(data)

    def seek(self, offset: int, whence: int = io.SEEK_SET, /) -> int:
        # A made-up offset can be more than the system takes, which is no fault of the disk.
        if whence == io.SEEK_SET:
            offset = min(offset, self._size)
        try:
            return self._file.seek(offset, whence)
        except OSError:
            raise DiskError from None


def mark_disk_errors(file: BinaryIO) -> BinaryIO:
    """The same file from its start, with every error of its own raised as a `DiskError`."""
    return io.BufferedReader(_Marked(file))


class ByteReader:
    """Reads a file in order. Raises `DamagedError` where the file ends too early."""

    def __init__(self, file: BinaryIO) -> None:
        self.file = file
        self.size = file.seek(0, io.SEEK_END)
        self.position = file.seek(0)

    @property
    def left(self) -> int:
        return self.size - self.position

    def seek(self, position: int) -> None:
        if not 0 <= position <= self.size:
            raise DamagedError
        self.position = self.file.seek(position)

    def skip(self, length: int) -> None:
        self.seek(self.position + length)

    def read(self, length: int) -> bytes:
        if length > self.left:
            raise DamagedError
        data = self.file.read(length)
        if len(data) != length:
            raise DamagedError
        self.position += length
        return data

    def read_up_to(self, length: int) -> bytes:
        return self.read(min(length, self.left))

    def skip_zeros(self) -> None:
        """Move to the next byte that is not zero, or to the end."""
        while part := self.read_up_to(_STEP):
            rest = part.lstrip(b"\0")
            if rest:
                self.seek(self.position - len(rest))
                return
