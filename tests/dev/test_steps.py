from collections.abc import Sequence

import pytest

from exposure_check_dev.steps import Step, command_step, report, run_steps


class FakeRunner:
    """Answers each command with a set exit code and records what was run."""

    def __init__(self, exit_codes: dict[str, int]) -> None:
        self._exit_codes = exit_codes
        self.commands: list[Sequence[str]] = []

    def __call__(self, command: Sequence[str]) -> int:
        self.commands.append(command)
        return self._exit_codes[command[0]]


def test_every_step_runs_and_the_failed_ones_are_named() -> None:
    runner = FakeRunner({"ruff": 1, "pyright": 0, "pytest": 2})
    steps = [
        command_step("lint", ["ruff", "check"]),
        command_step("types", ["pyright"]),
        command_step("tests", ["pytest"]),
    ]

    failed = run_steps(steps, runner)

    assert failed == ["lint", "tests"]
    assert runner.commands == [["ruff", "check"], ["pyright"], ["pytest"]]


def test_a_step_that_is_a_function_counts_like_a_command() -> None:
    steps = [Step(name="suppressions", run=lambda _runner: False)]

    assert run_steps(steps, FakeRunner({})) == ["suppressions"]


def test_failures_are_listed_on_stderr_with_exit_1(capsys: pytest.CaptureFixture[str]) -> None:
    exit_code = report(["lint", "tests"])

    assert exit_code == 1
    assert capsys.readouterr().err == "Failed: lint tests\n"


def test_no_failures_pass_with_exit_0(capsys: pytest.CaptureFixture[str]) -> None:
    exit_code = report([])

    assert exit_code == 0
    assert capsys.readouterr().out == "All checks passed.\n"
