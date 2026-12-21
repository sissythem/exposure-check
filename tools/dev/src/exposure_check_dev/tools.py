"""The real commands behind each step, and the runner that starts them."""

import os
import shutil
import subprocess
import sysconfig
from collections.abc import Sequence
from pathlib import Path

import typer

from exposure_check_dev.steps import Runner, Step, command_step
from exposure_check_dev.suppressions import find_bad_suppressions

# Pinned by digest, because a tag can be moved to a different image. Dependabot
# does not see this pin; it is updated by hand.
ACTIONLINT_IMAGE = (
    "rhysd/actionlint:1.7.12"
    "@sha256:b1934ee5f1c509618f2508e6eb47ee0d3520686341fec936f3b79331f9315667"
)

# The folders whose Python files the suppression check reads.
_PYTHON_FOLDERS = ("src", "tests", "tools")


def run_command(command: Sequence[str]) -> int:
    """Run `command` in the repository root, with its output on the terminal."""
    # Without PYRIGHT_PYTHON_IGNORE_WARNINGS, the pyright package asks pypi.org
    # for a newer version on every run.
    environment = os.environ | {"PYRIGHT_PYTHON_IGNORE_WARNINGS": "1"}
    return subprocess.run(command, cwd=repository_root(), env=environment, check=False).returncode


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


def _suppressions_are_named() -> bool:
    root = repository_root()
    all_named = True
    for path in _python_files(root):
        for bad in find_bad_suppressions(path.read_text(encoding="utf-8")):
            typer.echo(f"{path.relative_to(root)}:{bad.line}: {bad.comment}")
            all_named = False
    if not all_named:
        typer.echo("A suppression must name its rules and give a reason, as in:")
        typer.echo("  # pyright: ignore[reportUnknownVariableType]  # the library is untyped")
    return all_named


def _python_files(root: Path) -> list[Path]:
    return sorted(path for folder in _PYTHON_FOLDERS for path in (root / folder).rglob("*.py"))
