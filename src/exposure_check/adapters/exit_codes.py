"""How a worker says why it failed: the exit codes it shares with the supervisor.

A module of its own, so that the main process need not import the worker, and
with it every parser.
"""

from typing import Final

# Not codes that Python or a shell gives a process that failed in another way.
OUT_OF_MEMORY: Final = 77
DISK_FAILED: Final = 78
