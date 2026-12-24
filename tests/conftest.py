import signal
from collections.abc import Generator

import pytest
import pytest_socket


def pytest_configure() -> None:
    # --disable-socket acts only while each test runs. Turning sockets off here
    # also covers code that runs when test modules are imported.
    pytest_socket.disable_socket()


@pytest.hookimpl(trylast=True)
def pytest_runtest_teardown() -> None:
    # pytest-socket turns sockets back on after each test; keep them off
    # between tests too.
    pytest_socket.disable_socket()


@pytest.fixture
def time_limit() -> Generator[None]:
    """Interrupts the test after 30 seconds, so a call that blocks fails and does not hang."""

    def stop(*_: object) -> None:
        pytest.fail("The call blocked.")

    before = signal.signal(signal.SIGALRM, stop)
    signal.setitimer(signal.ITIMER_REAL, 30)
    yield
    signal.setitimer(signal.ITIMER_REAL, 0)
    signal.signal(signal.SIGALRM, before)
