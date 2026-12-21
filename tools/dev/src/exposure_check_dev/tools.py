"""The real commands behind each step, and the runner that starts them."""

import os
import shutil
import subprocess
import sysconfig
from collections.abc import Mapping, Sequence
from pathlib import Path

import typer

from exposure_check_dev.steps import Runner, Step, command_step
from exposure_check_dev.suppressions import suppression_problems

# Pinned by digest, because a tag can be moved to a different image. Dependabot
# does not see this pin; it is updated by hand.
ACTIONLINT_IMAGE = (
    "rhysd/actionlint:1.7.12"
    "@sha256:b1934ee5f1c509618f2508e6eb47ee0d3520686341fec936f3b79331f9315667"
)


def run_command(command: Sequence[str]) -> int:
    """Run `command` in the repository root, with its output on the terminal."""
    environment = child_environment(os.environ)
    return subprocess.run(command, cwd=repository_root(), env=environment, check=False).returncode


def child_environment(base: Mapping[str, str]) -> dict[str, str]:
    """The environment each tool runs with: `base`, plus what the checks need."""
    # Without PYRIGHT_PYTHON_IGNORE_WARNINGS, the pyright package asks pypi.org
    # for a newer version on every run.
    return {**base, "PYRIGHT_PYTHON_IGNORE_WARNINGS": "1"}


def repository_root() -> Path:
    """The nearest folder above the working directory that holds `uv.lock`."""
    for folder in (Path.cwd(), *Path.cwd().parents):
        if (folder / "uv.lock").is_file():
            return folder
    typer.echo("No uv.lock found: run this inside the exposure-check repository.", err=True)
    raise typer.Exit(1)


def check_steps() -> list[Step]:
    return [
        command_step("format", [_tool("ruff"), "format", "--check"]),
        command_step("lint", [_tool("ruff"), "check"]),
        command_step("types", [_tool("pyright")]),
        Step(name="suppressions", run=lambda _runner: _suppressions_are_named()),
        command_step("imports", [_tool("lint-imports")]),
        command_step("tests", [_tool("pytest")]),
    ]


def workflow_steps() -> list[Step]:
    return [
        Step(name="actionlint", run=_run_actionlint),
        # zizmor runs its online audits only when GH_TOKEN is set, as it is in CI.
        command_step("zizmor", [_tool("zizmor"), ".github"]),
    ]


def _tool(name: str) -> str:
    # The tools come from uv.lock and sit beside this Python, so the path is
    # absolute and nothing else on PATH can stand in for them.
    return str(Path(sysconfig.get_path("scripts")) / name)


def _run_actionlint(runner: Runner) -> bool:
    docker = shutil.which("docker")
    if docker is None:
        typer.echo("actionlint runs in Docker, and docker was not found on PATH.", err=True)
        return False
    # No network, and the repository mounted read-only: actionlint only reads.
    mount = f"{repository_root()}:/repo:ro"
    command = [docker, "run", "--rm", "--network", "none", "--volume", mount]
    return runner([*command, "--workdir", "/repo", ACTIONLINT_IMAGE]) == 0


def python_files(root: Path) -> list[Path]:
    """Every Python file in the repository that git does not ignore, committed or not."""
    git = shutil.which("git")
    if git is None:
        typer.echo("The suppression check lists files with git, which was not found.", err=True)
        raise typer.Exit(1)
    listed = subprocess.run(
        [git, "ls-files", "--cached", "--others", "--exclude-standard", "-z", "--", "*.py"],
        cwd=root,
        capture_output=True,
        text=True,
        check=True,
    ).stdout
    # --cached also lists a committed file that has since been deleted.
    return sorted(root / name for name in listed.split("\0") if name and (root / name).is_file())


def _suppressions_are_named() -> bool:
    root = repository_root()
    problems = suppression_problems(root, python_files(root))
    for problem in problems:
        typer.echo(problem)
    if problems:
        typer.echo("A suppression must name its rules and give a reason, as in:")
        typer.echo("  # pyright: ignore[reportUnknownVariableType]  # the library is untyped")
    return not problems
