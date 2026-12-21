"""Run a list of steps, each to the end, and report which failed.

A step is a name and a function that is given a way to run a command. Tests
pass a fake runner, so no real tool is started.
"""

from collections.abc import Callable, Sequence
from dataclasses import dataclass

import typer

# Runs a command and returns its exit code.
type Runner = Callable[[Sequence[str]], int]


@dataclass(frozen=True)
class Step:
    name: str
    run: Callable[[Runner], bool]


def command_step(name: str, command: Sequence[str]) -> Step:
    """A step that passes when `command` exits with code 0."""
    return Step(name=name, run=lambda runner: runner(command) == 0)


def run_steps(steps: Sequence[Step], runner: Runner) -> list[str]:
    """Run every step, even after one fails, and return the names of those that failed."""
    failed: list[str] = []
    for step in steps:
        typer.echo(f"==> {step.name}")
        if not step.run(runner):
            failed.append(step.name)
    return failed


def report(failed: Sequence[str]) -> int:
    """Print the outcome and return the exit code."""
    if failed:
        typer.echo(f"Failed: {' '.join(failed)}", err=True)
        return 1
    typer.echo("All checks passed.")
    return 0
