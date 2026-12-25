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
from collections.abc import Callable, Generator, Sequence
from contextlib import contextmanager, suppress
from types import FrameType
from typing import IO, BinaryIO, Final

from exposure_check.adapters import exit_codes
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
    _keep_exit_codes()
    with _holding_ctrl_c() as ctrl_c:
        try:
            worker = _start(file, command)
        except OSError:
            return ReadFailure.NOT_STARTED
        try:
            with ctrl_c.allowed():
                return _result_of(worker, deadline)
        finally:
            _stop(worker)


class _CtrlC:
    """A handler that keeps Ctrl-C for later, except inside `allowed`.

    A KeyboardInterrupt while a worker is being started or stopped would leave
    it running. Blocking the signal instead would block it in the worker too.
    """

    def __init__(self, previous: Callable[[int, FrameType | None], object]) -> None:
        self._previous = previous
        self._is_allowed = False
        self._is_waiting = False

    def handle(self, signum: int, frame: FrameType | None) -> None:
        if not self._is_allowed:
            self._is_waiting = True
            return
        # Before the previous handler raises, so that no second Ctrl-C can
        # interrupt the clean-up that follows.
        self._is_allowed = False
        self._previous(signum, frame)
        self._is_allowed = True

    @contextmanager
    def allowed(self) -> Generator[None]:
        try:
            self.release()
            yield
        finally:
            self._is_allowed = False

    def release(self) -> None:
        """Let Ctrl-C through again, starting with one that is waiting."""
        self._is_allowed = True
        if self._is_waiting:
            self._is_waiting = False
            self.handle(signal.SIGINT, None)


@contextmanager
def _holding_ctrl_c() -> Generator[_CtrlC]:
    previous = signal.getsignal(signal.SIGINT)
    ctrl_c = _CtrlC(previous if callable(previous) else signal.default_int_handler)
    # An ignored Ctrl-C stays ignored. Only the main thread gets one, or may set a handler.
    if not callable(previous) or threading.current_thread() is not threading.main_thread():
        yield ctrl_c
        return
    signal.signal(signal.SIGINT, ctrl_c.handle)
    try:
        yield ctrl_c
    finally:
        signal.signal(signal.SIGINT, previous)
        ctrl_c.release()


def _keep_exit_codes() -> None:
    # A process started with SIGCHLD ignored never learns how its children
    # ended, and Popen then reports 0 for a worker that failed.
    if sys.platform != "win32" and signal.getsignal(signal.SIGCHLD) is signal.SIG_IGN:
        signal.signal(signal.SIGCHLD, signal.SIG_DFL)


def _start(file: BinaryIO, command: Sequence[str]) -> subprocess.Popen[bytes]:
    return subprocess.Popen(  # noqa: S603 # our own command, which holds no input
        command,
        stdin=file,
        stdout=subprocess.PIPE,
        stderr=subprocess.DEVNULL,
        bufsize=0,
        # No terminal to print on, and a process group to kill. Windows ignores it.
        start_new_session=True,
    )


def _result_of(worker: subprocess.Popen[bytes], deadline: float) -> FileRead | ReadFailure:
    received = bytearray()
    reader = threading.Thread(target=_receive, args=(worker.stdout, received), daemon=True)
    try:
        reader.start()
    except RuntimeError:
        # The system allows no more threads.
        return ReadFailure.NOT_STARTED
    reader.join(_seconds_until(deadline))
    if reader.is_alive():
        return ReadFailure.TIMED_OUT
    if len(received) > MAX_RESULT_BYTES:
        return ReadFailure.UNUSABLE_RESULT
    try:
        exit_code = worker.wait(_seconds_until(deadline))
    except subprocess.TimeoutExpired:
        return ReadFailure.TIMED_OUT
    return _failure_for(exit_code) or _parsed(bytes(received))


def _parsed(raw: bytes) -> FileRead | ReadFailure:
    try:
        return parse_result(raw)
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
    if exit_code == exit_codes.OUT_OF_MEMORY:
        return ReadFailure.OUT_OF_MEMORY
    if exit_code == exit_codes.DISK_FAILED:
        return ReadFailure.DISK_FAILED
    # Popen gives a process ended by a signal the signal's number, negated.
    if sys.platform != "win32" and exit_code == -signal.SIGALRM:
        return ReadFailure.TIMED_OUT
    return ReadFailure.CRASHED


def _stop(worker: subprocess.Popen[bytes]) -> None:
    if sys.platform == "win32":
        worker.kill()
        with suppress(subprocess.TimeoutExpired):
            worker.wait(_SECONDS_TO_END)
        return
    _kill_group(worker.pid)
    with suppress(subprocess.TimeoutExpired):
        worker.wait(_SECONDS_TO_END)
    # On macOS a child that the worker was starting as its group was killed can
    # miss the signal and keep running in the group. Once the worker has ended,
    # the worker itself can start no more, so a second kill reaches such a
    # child. The group's number cannot be reused while any process is in it.
    _kill_group(worker.pid)


def _kill_group(group: int) -> None:
    # The whole group, even when the worker has ended: a process it started
    # may still run. No such group is the usual case; macOS answers "not
    # permitted" for a group whose only member has ended.
    with suppress(ProcessLookupError, PermissionError):
        os.killpg(group, signal.SIGKILL)
