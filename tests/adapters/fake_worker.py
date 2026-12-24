"""A worker whose inspector does what the file's content says, so a test picks it by the file.

Run as a program: `python -I -B fake_worker.py [ARGUMENT]`. It plugs in through
`serve`, as a real inspector does. The argument is a path that some need.
"""

import mmap
import os
import resource
import signal
import sys
import time
from collections.abc import Callable
from pathlib import Path
from typing import BinaryIO, Final

from exposure_check.adapters import limits
from exposure_check.adapters.byte_reader import DiskError
from exposure_check.adapters.worker import serve
from exposure_check.core.file_read import FileRead
from exposure_check.core.file_type import FileType
from exposure_check.core.report import MAX_READ_MEMORY_BYTES

SENTINEL: Final = "Zebedee Quorn"
GIB: Final = 1024**3
FOUND_PDF: Final = FileRead(file_type=FileType.PDF)


def _hang() -> None:
    # Longer than any test waits, but not for ever, should a test leave it running.
    time.sleep(60)


def _hang_and_ignore_sigterm() -> None:
    signal.signal(signal.SIGTERM, signal.SIG_IGN)
    _hang()


def _hang_and_say_so() -> None:
    # The pipe stays open for as long as this process, or a child of it, lives.
    signal.signal(signal.SIGTERM, signal.SIG_IGN)
    os.write(os.open(sys.argv[1], os.O_WRONLY), b"started")
    os.fork()
    _hang()


def _leave_a_child_that_holds_the_pipe() -> None:
    if os.fork() == 0:
        _hang()


def _leave_a_child_in_another_session() -> None:
    # Out of reach of the kill, so it ends by itself.
    if os.fork() == 0:
        os.setsid()
        time.sleep(3)
        os._exit(0)


def _raise() -> None:
    raise ValueError(SENTINEL)


def _exit_with_no_result() -> None:
    os._exit(0)


def _exit_1() -> None:
    sys.exit(1)


def _run_out_of_memory() -> None:
    # Zeroed by the system, so no memory is used even if the limit is broken.
    bytes(2 * GIB)


def _fail_as_a_disk_does() -> None:
    raise DiskError


def _print() -> None:
    print(SENTINEL)  # noqa: T201 # a library that prints is what this stands for
    os.write(1, SENTINEL.encode())
    os.write(2, SENTINEL.encode())


def _look_for_the_path() -> None:
    if SENTINEL in repr((sys.argv, os.environ, sys.stdin.buffer.name)):
        raise ValueError


def _check_limits() -> None:
    # The soft and the hard limit. 1 and not 0, which would still hand Linux a crash to log.
    assert resource.getrlimit(resource.RLIMIT_CORE) == (1, 1)
    assert resource.getrlimit(resource.RLIMIT_FSIZE) == (0, 0)
    soft, hard = resource.getrlimit(resource.RLIMIT_AS)
    assert soft == hard
    # Longer than the main process waits, and not off.
    assert 60 < signal.getitimer(signal.ITIMER_REAL)[0] <= 65
    # Reserved only, never written to, so no memory is used even if the limit is broken.
    mmap.mmap(-1, GIB).close()
    try:
        mmap.mmap(-1, MAX_READ_MEMORY_BYTES + GIB // 32)
    except OSError:
        return
    raise AssertionError


def _write_a_file() -> None:
    Path(sys.argv[1]).write_text(SENTINEL, encoding="utf-8")


BEHAVIOURS: Final[dict[str, Callable[[], None]]] = {
    "hang": _hang,
    "hang, ignoring SIGTERM": _hang_and_ignore_sigterm,
    "hang, with a child, and say so": _hang_and_say_so,
    "leave a child that holds the pipe": _leave_a_child_that_holds_the_pipe,
    "leave a child in another session": _leave_a_child_in_another_session,
    "raise": _raise,
    "abort": os.abort,
    "exit with no result": _exit_with_no_result,
    "exit 1": _exit_1,
    "run out of memory": _run_out_of_memory,
    "fail as a disk does": _fail_as_a_disk_does,
    "print": _print,
    "look for the path": _look_for_the_path,
    "check limits": _check_limits,
    "write a file": _write_a_file,
}


def _inspect(file: BinaryIO) -> FileRead:
    BEHAVIOURS[file.read().decode()]()
    return FOUND_PDF


def _inspect_until_the_alarm(_: BinaryIO) -> FileRead:
    _hang()
    return FOUND_PDF


def _refuse(**_: int) -> None:
    raise OSError


if __name__ == "__main__":
    if sys.argv[1:] == ["--short-alarm"]:
        serve(_inspect_until_the_alarm, alarm_seconds=1)
    elif sys.argv[1:] == ["--little-memory"]:
        serve(_inspect, memory_bytes=GIB // 2)
    elif sys.argv[1:] == ["--limits-refused"]:
        limits.set_limits = _refuse
        serve(_inspect)
    else:
        serve(_inspect)
