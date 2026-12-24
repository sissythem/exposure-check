"""The limits a worker sets on itself before it reads a file, on Linux and macOS."""

import resource
import signal
import sys
from collections.abc import Callable
from typing import Final

if sys.platform == "win32":
    message = "Windows has no `resource` module, so a worker there has no limits of its own."
    raise ImportError(message)

_GIB: Final = 1024**3

# macOS refuses a limit below what the process has already reserved, which is
# about 390 GB for a new process on Apple silicon. Linux takes any limit.
_LIMIT_STARTS_AT_WHAT_IS_RESERVED: Final = sys.platform == "darwin"

# How far above the lowest accepted limit the search may stop.
SEARCH_PRECISION: Final = _GIB // 64


def set_limits(*, memory_bytes: int, alarm_seconds: int) -> None:
    """Limit this process for good. Raises if the system refuses a limit."""
    # 1 byte, not 0: Linux still hands a crash to a core dump program at 0.
    _lower(resource.RLIMIT_CORE, 1)
    # Pipes and the null device are not files here, so the result still goes out.
    _lower(resource.RLIMIT_FSIZE, 0)
    if _LIMIT_STARTS_AT_WHAT_IS_RESERVED:
        _, hard = resource.getrlimit(resource.RLIMIT_AS)
        memory_bytes += lowest_accepted_limit(_accepts_address_space, highest=hard)
    _lower(resource.RLIMIT_AS, memory_bytes)
    # A process can inherit an alarm that is ignored or blocked.
    signal.signal(signal.SIGALRM, signal.SIG_DFL)
    signal.pthread_sigmask(signal.SIG_UNBLOCK, {signal.SIGALRM})
    signal.alarm(alarm_seconds)


def _lower(kind: int, wanted: int) -> None:
    """Set both limits to `wanted`, or to the hard limit where that is lower already."""
    _, hard = resource.getrlimit(kind)
    limit = wanted if hard == resource.RLIM_INFINITY else min(wanted, hard)
    resource.setrlimit(kind, (limit, limit))


def _accepts_address_space(limit: int) -> bool:
    soft, hard = resource.getrlimit(resource.RLIMIT_AS)
    try:
        resource.setrlimit(resource.RLIMIT_AS, (limit, hard))
    except ValueError:
        return False
    # Put back at once: at a limit this tight, Python's next allocation could fail.
    resource.setrlimit(resource.RLIMIT_AS, (soft, hard))
    return True


def lowest_accepted_limit(accepts: Callable[[int], bool], *, highest: int) -> int:
    """The lowest limit that `accepts` takes, or up to `SEARCH_PRECISION` above it.

    Raises `ValueError` if not even `highest` is accepted.
    """
    refused, accepted = 0, min(_GIB, highest)
    while not accepts(accepted):
        if accepted == highest:
            message = "The system accepts no memory limit."
            raise ValueError(message)
        refused, accepted = accepted, min(accepted * 2, highest)
    while accepted - refused > SEARCH_PRECISION:
        middle = (refused + accepted) // 2
        if accepts(middle):
            accepted = middle
        else:
            refused = middle
    return accepted
