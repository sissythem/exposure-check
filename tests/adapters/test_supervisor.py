import os
import subprocess
import sys
import time
from pathlib import Path

import pytest

from exposure_check.adapters.limits import SEARCH_PRECISION, lowest_accepted_limit
from exposure_check.adapters.supervisor import read_file
from exposure_check.core.file_read import MAX_RESULT_BYTES, FileRead
from exposure_check.core.file_type import FileType
from exposure_check.core.report import ReadFailure

FAKE_WORKER = (sys.executable, "-I", "-B", str(Path(__file__).with_name("fake_worker.py")))
SENTINEL = "Zebedee Quorn"
GIB = 1024**3
FOUND_PDF = FileRead(file_type=FileType.PDF)

# Enough for a busy machine. Only a worker that hangs is given less.
GENEROUS = 25.0
SHORT = 0.5

pytestmark = pytest.mark.usefixtures("time_limit")


@pytest.fixture
def path(tmp_path: Path) -> Path:
    return tmp_path / f"{SENTINEL}.pdf"


def _read(path: Path, behaviour: str, *args: str, timeout: float = GENEROUS) -> object:
    """Have the fake worker do `behaviour`, which is the content of the file."""
    path.write_text(behaviour, encoding="utf-8")
    with path.open("rb") as file:
        return read_file(file, command=(*FAKE_WORKER, *args), timeout=timeout)


def _read_with_code(path: Path, code: str) -> object:
    """Have a worker run `code`, for results that `serve` would not write."""
    path.touch()
    with path.open("rb") as file:
        return read_file(file, command=(sys.executable, "-I", "-c", code), timeout=GENEROUS)


@pytest.mark.parametrize(
    ("raw", "expected"),
    [
        pytest.param(b"%PDF-1.7\n", FileType.PDF, id="PDF"),
        pytest.param(b"Plain text.", None, id="unknown"),
        pytest.param(b"", None, id="empty"),
    ],
)
def test_the_real_worker_tells_the_type(raw: bytes, expected: FileType | None, path: Path) -> None:
    path.write_bytes(raw)

    with path.open("rb") as file:
        assert read_file(file) == FileRead(file_type=expected)


@pytest.mark.parametrize(
    "behaviour",
    [
        "hang",
        "hang, ignoring SIGTERM",
        "leave a child that holds the pipe",
        "leave a child in another session",
    ],
)
def test_a_worker_that_does_not_finish_is_timed_out(behaviour: str, path: Path) -> None:
    assert _read(path, behaviour, timeout=SHORT) is ReadFailure.TIMED_OUT


def test_a_worker_that_closed_its_output_and_hangs_is_timed_out(path: Path) -> None:
    path.touch()
    code = "import os, time; os.close(1); time.sleep(60)"

    with path.open("rb") as file:
        outcome = read_file(file, command=(sys.executable, "-I", "-c", code), timeout=SHORT)

    assert outcome is ReadFailure.TIMED_OUT


def test_a_worker_nobody_stops_is_ended_by_its_alarm_and_counts_as_timed_out(path: Path) -> None:
    started = time.monotonic()

    assert _read(path, "", "--short-alarm") is ReadFailure.TIMED_OUT
    # Ended by itself, long before it would have been stopped.
    assert time.monotonic() - started < GENEROUS


@pytest.mark.parametrize("behaviour", ["raise", "abort", "exit 1"])
def test_a_worker_that_fails_has_crashed(behaviour: str, path: Path) -> None:
    assert _read(path, behaviour) is ReadFailure.CRASHED


def test_a_worker_that_needs_too_much_memory_says_so(path: Path) -> None:
    assert _read(path, "run out of memory", "--little-memory") is ReadFailure.OUT_OF_MEMORY


def test_a_worker_is_limited_before_it_reads_the_file(path: Path) -> None:
    # It may reserve 1 GiB but not much over 2, and leaves no core dump.
    assert _read(path, "check limits") == FOUND_PDF


def test_a_limit_that_is_lower_already_does_not_stop_a_worker(path: Path) -> None:
    path.write_bytes(b"%PDF-1.7\n")
    under_a_lower_limit = ("/bin/sh", "-c", 'ulimit -c 0; exec "$@"', "sh", sys.executable, "-I")

    with path.open("rb") as file:
        command = (*under_a_lower_limit, "-B", "-m", "exposure_check.adapters.worker")
        assert read_file(file, command=command, timeout=GENEROUS) == FOUND_PDF


def test_a_worker_cannot_write_to_a_file(path: Path, tmp_path: Path) -> None:
    written = tmp_path / "copy"

    assert _read(path, "write a file", str(written)) is ReadFailure.CRASHED
    assert written.read_bytes() == b""


def test_a_library_that_prints_does_not_spoil_the_result(
    path: Path, capfd: pytest.CaptureFixture[str]
) -> None:
    assert _read(path, "print") == FOUND_PDF
    assert capfd.readouterr() == ("", "")


def test_a_worker_is_not_told_the_path(path: Path) -> None:
    assert _read(path, "look for the path") == FOUND_PDF


def test_a_worker_that_fails_prints_nothing_even_when_somebody_listens() -> None:
    result = subprocess.run(  # noqa: S603 # our own script, with input written here
        FAKE_WORKER, input=b"raise", capture_output=True, timeout=GENEROUS, check=False
    )

    assert result.returncode == 1
    assert (result.stdout, result.stderr) == (b"", b"")


@pytest.mark.parametrize(
    "printed",
    [
        pytest.param("", id="nothing"),
        pytest.param("not JSON", id="not JSON"),
        pytest.param('["pdf"]', id="a list"),
        pytest.param("{}", id="no type"),
        pytest.param('{"type": "pdf", "name": "memo"}', id="a key too many"),
        pytest.param('{"type": "pdf", "type": null}', id="a key twice"),
        pytest.param('{"type": "Zebedee Quorn"}', id="a type we do not have"),
        pytest.param('{"type": ["pdf"]}', id="a type that is no string"),
        pytest.param('{"type": "pdf"} {}', id="two results"),
        pytest.param("[" * 100_000, id="deep nesting"),
        pytest.param('{"type": "\\udcff"}', id="not UTF-8"),
        pytest.param('{"type": "pdf"}' + " " * MAX_RESULT_BYTES, id="over the cap"),
    ],
)
def test_a_result_of_any_other_shape_is_unusable(printed: str, path: Path, tmp_path: Path) -> None:
    # Handed over in a file: a command line has a limit, and a byte of its own.
    result = tmp_path / "result"
    result.write_bytes(printed.encode(errors="surrogateescape"))
    code = f"import sys; sys.stdout.buffer.write(open({str(result)!r}, 'rb').read())"

    assert _read_with_code(path, code) is ReadFailure.UNUSABLE_RESULT


def test_a_worker_that_exits_with_no_result_gave_an_unusable_one(path: Path) -> None:
    assert _read(path, "exit with no result") is ReadFailure.UNUSABLE_RESULT


def test_a_good_result_from_a_worker_that_then_failed_is_dropped(path: Path) -> None:
    code = """import sys; print('{"type": "pdf"}'); sys.exit(1)"""

    assert _read_with_code(path, code) is ReadFailure.CRASHED


def test_output_without_end_is_stopped_and_no_process_is_left(path: Path, tmp_path: Path) -> None:
    alive = tmp_path / "alive"
    os.mkfifo(alive)
    # Read without blocking until a writer is there, so opened before the worker starts.
    descriptor = os.open(alive, os.O_RDONLY | os.O_NONBLOCK)
    code = f"""
import os, time
os.write(os.open({str(alive)!r}, os.O_WRONLY), b"started")
if os.fork() == 0:
    time.sleep(60)
while True:
    os.write(1, b"x" * 65536)
"""

    outcome = _read_with_code(path, code)

    assert outcome is ReadFailure.UNUSABLE_RESULT
    # The pipe ends once the worker and its child, which both hold it, are gone.
    os.set_blocking(descriptor, True)
    with os.fdopen(descriptor, "rb") as pipe:
        assert pipe.read() == b"started"


def test_a_worker_that_cannot_be_started_says_so(path: Path, tmp_path: Path) -> None:
    path.touch()

    with path.open("rb") as file:
        outcome = read_file(file, command=(str(tmp_path / "absent"),))

    assert outcome is ReadFailure.NOT_STARTED


@pytest.mark.parametrize("reserved", [0, 5 * 1024**2, 3 * GIB + 1, 390 * GIB])
def test_the_search_finds_the_lowest_limit_a_mac_accepts(reserved: int) -> None:
    found = lowest_accepted_limit(lambda limit: limit >= reserved, highest=2**63 - 1)

    assert reserved <= found <= reserved + SEARCH_PRECISION


def test_the_search_goes_no_higher_than_the_hard_limit() -> None:
    asked: list[int] = []

    def refuse(limit: int) -> bool:
        asked.append(limit)
        return False

    with pytest.raises(ValueError, match="accepts no memory limit"):
        lowest_accepted_limit(refuse, highest=3 * GIB)

    assert max(asked) == 3 * GIB
