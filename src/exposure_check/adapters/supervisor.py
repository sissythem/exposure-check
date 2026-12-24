"""Start one worker process for one file, and stop it whatever it does.

Nothing the worker does may hang or break the main process. Its result is read
on a thread, because a pipe cannot be read with a timeout in a way that works
on Windows too. The thread owns the pipe and is never waited for without a
bound: a process that left the worker's group can hold the pipe open after
everything we can kill is gone.
"""

import os
import signal
import subprocess
import sys
import threading
import time
from collections.abc import Sequence
from contextlib import suppress
from typing import IO, BinaryIO, Final

from exposure_check.adapters.worker import OUT_OF_MEMORY_EXIT_CODE
from exposure_check.core.file_read import (
    MAX_RESULT_BYTES,
    FileRead,
    ResultFormatError,
    parse_result,
)
from exposure_check.core.report import READ_TIMEOUT_SECONDS, ReadFailure

# -I: without it, `-m` looks for modules in the current folder first, and a
# file named json.py beside the story's files would run. -B: write no .pyc.
_WORKER: Final = (sys.executable, "-I", "-B", "-m", "exposure_check.adapters.worker")

# A killed process ends at once unless the system itself is stuck, for example
# on a network drive that stopped answering.
_SECONDS_TO_END: Final = 5


def read_file(
    file: BinaryIO, *, command: Sequence[str] = _WORKER, timeout: float = READ_TIMEOUT_SECONDS
) -> FileRead | ReadFailure:
    """What a worker process learned from an open file, or why there is no result."""
    deadline = time.monotonic() + timeout
    try:
        worker = subprocess.Popen(  # noqa: S603 # our own command, which holds no input
            command,
            stdin=file,
            stdout=subprocess.PIPE,
            stderr=subprocess.DEVNULL,
            bufsize=0,
            # No terminal to print on, and a process group to kill. Windows ignores it.
            start_new_session=True,
        )
    except OSError:
        return ReadFailure.NOT_STARTED
    try:
        return _result_of(worker, deadline)
    finally:
        # Here for Ctrl-C too.
        _stop(worker)


def _result_of(worker: subprocess.Popen[bytes], deadline: float) -> FileRead | ReadFailure:
    received = bytearray()
    reader = threading.Thread(target=_receive, args=(worker.stdout, received), daemon=True)
    reader.start()
    reader.join(_seconds_until(deadline))
    if reader.is_alive():
        return ReadFailure.TIMED_OUT
    if len(received) > MAX_RESULT_BYTES:
        return ReadFailure.UNUSABLE_RESULT
    try:
        exit_code = worker.wait(_seconds_until(deadline))
    except subprocess.TimeoutExpired:
        return ReadFailure.TIMED_OUT
    failure = _failure_for(exit_code)
    if failure is not None:
        return failure
    try:
        return parse_result(bytes(received))
    except ResultFormatError:
        return ReadFailure.UNUSABLE_RESULT


def _receive(pipe: IO[bytes], received: bytearray) -> None:
    """Read to the end of the pipe, or to one byte past the cap."""
    # An error here ends the read early. What did arrive is then judged as usual.
    with suppress(OSError), pipe:
        while len(received) <= MAX_RESULT_BYTES:
            part = pipe.read(MAX_RESULT_BYTES + 1 - len(received))
            if not part:
                return
            received += part


def _seconds_until(deadline: float) -> float:
    return max(0, deadline - time.monotonic())


def _failure_for(exit_code: int) -> ReadFailure | None:
    if exit_code == 0:
        return None
    if exit_code == OUT_OF_MEMORY_EXIT_CODE:
        return ReadFailure.OUT_OF_MEMORY
    # Popen gives a process ended by a signal the signal's number, negated.
    if sys.platform != "win32" and exit_code == -signal.SIGALRM:
        return ReadFailure.TIMED_OUT
    return ReadFailure.CRASHED


def _stop(worker: subprocess.Popen[bytes]) -> None:
    if sys.platform == "win32":
        worker.kill()
    else:
        # The whole group, even when the worker has ended: a process it started
        # may still run. No such group is the usual case; macOS answers "not
        # permitted" for a group whose only member has ended.
        with suppress(ProcessLookupError, PermissionError):
            os.killpg(worker.pid, signal.SIGKILL)
    with suppress(subprocess.TimeoutExpired):
        worker.wait(_SECONDS_TO_END)
