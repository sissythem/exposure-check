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
