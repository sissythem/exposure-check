"""Runs inside the worker process that reads one file.

The main process starts this module with the open file as standard input and a
pipe as standard output. The worker never learns the file's path. Every file
starts a new worker, so this module imports as little as it can.
"""

import os
import sys
from collections.abc import Callable
from typing import BinaryIO, Final

from exposure_check.core.file_read import FileRead, encode_result
from exposure_check.core.file_type import HEAD_LENGTH, detect_file_type
from exposure_check.core.report import MAX_READ_MEMORY_BYTES, READ_TIMEOUT_SECONDS

if sys.platform != "win32":
    from exposure_check.adapters import limits

# Not a code that Python or a shell gives a process that failed in another way.
OUT_OF_MEMORY_EXIT_CODE: Final = 77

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
            output.write(encode_result(inspect(sys.stdin.buffer)))
    except MemoryError:
        os._exit(OUT_OF_MEMORY_EXIT_CODE)
    except Exception:  # noqa: BLE001 # the main process reports any failure as a crash
        os._exit(1)


def _take_standard_output() -> BinaryIO:
    """A private copy of the pipe. A library that prints then writes to the null device."""
    output = os.fdopen(os.dup(1), "wb")
    null = os.open(os.devnull, os.O_WRONLY)
    os.dup2(null, 1)
    os.close(null)
    return output


def _read_type(file: BinaryIO) -> FileRead:
    # No type has an inspector yet. The first one is called from here.
    return FileRead(file_type=detect_file_type(file.read(HEAD_LENGTH)))


if __name__ == "__main__":
    serve(_read_type)
