"""Runs inside the worker process that reads one file.

The main process starts this module with the open file as standard input and a
pipe as standard output. The worker is not told the file's path. Every file
starts a new worker, so this module imports as little as it can.
"""

import os
import sys
from collections.abc import Callable
from typing import BinaryIO, Final

from exposure_check.adapters.byte_reader import DiskError, mark_disk_errors
from exposure_check.adapters.exit_codes import DISK_FAILED, OUT_OF_MEMORY
from exposure_check.adapters.images import WALKS, inspect_image
from exposure_check.adapters.office import inspect_zip
from exposure_check.core.file_read import FileRead, encode_result
from exposure_check.core.file_type import HEAD_LENGTH, FileType, detect_file_type
from exposure_check.core.report import MAX_READ_MEMORY_BYTES, READ_TIMEOUT_SECONDS

if sys.platform != "win32":
    from exposure_check.adapters import limits

# The main process stops a worker at the timeout. The alarm is for a worker
# whose main process was itself killed, so it leaves the main process time.
_ALARM_SECONDS: Final = READ_TIMEOUT_SECONDS + 5


def serve(
    inspect: Callable[[BinaryIO], FileRead],
    *,
    memory_bytes: int = MAX_READ_MEMORY_BYTES,
    alarm_seconds: int = _ALARM_SECONDS,
) -> None:
    """Run `inspect` on standard input, within limits, and write its result to standard output.

    A failure ends the process at once, with an exit code and no text: a
    library's message may quote the file.
    """
    try:
        if sys.platform != "win32":
            limits.set_limits(memory_bytes=memory_bytes, alarm_seconds=alarm_seconds)
        with _take_standard_output() as output:
            output.write(encode_result(inspect(mark_disk_errors(sys.stdin.buffer))))
    except MemoryError:
        os._exit(OUT_OF_MEMORY)
    except DiskError:
        os._exit(DISK_FAILED)
    except Exception:  # noqa: BLE001 # the main process reports any failure as a crash
        os._exit(1)


def _take_standard_output() -> BinaryIO:
    """A private copy of the pipe. A library that prints then writes to the null device."""
    output = os.fdopen(os.dup(1), "wb")
    null = os.open(os.devnull, os.O_WRONLY)
    os.dup2(null, 1)
    os.close(null)
    return output


def inspect_file(file: BinaryIO) -> FileRead:
    """Tell the type of a file and, where there is an inspector for it, inspect it."""
    file_type = detect_file_type(file.read(HEAD_LENGTH))
    if file_type is not None and file_type in WALKS:
        return FileRead(file_type, inspect_image(file, file_type))
    if file_type is FileType.ZIP:
        # Only what is in the ZIP tells which kind of file it is.
        return inspect_zip(file)
    return FileRead(file_type)


if __name__ == "__main__":
    serve(inspect_file)
