from importlib.metadata import entry_points

import click
from typer.testing import CliRunner

from exposure_check.cli import app

# A fixed width keeps the help's line breaks the same on every terminal.
runner = CliRunner(env={"COLUMNS": "100"})


def test_help_describes_the_command() -> None:
    result = runner.invoke(app, ["--help"], prog_name="exposure-check")

    help_text = _plain(result.output)
    assert result.exit_code == 0
    assert "Usage: exposure-check" in help_text
    assert "Nothing is checked yet" in help_text


def test_help_offers_no_shell_completion() -> None:
    # Installing completion writes to the shell profile, and this tool writes
    # no files.
    result = runner.invoke(app, ["--help"], prog_name="exposure-check")

    assert "--install-completion" not in _plain(result.output)


def test_a_run_with_no_arguments_shows_help_and_does_not_exit_zero() -> None:
    # Exit 0 will mean "everything checked, nothing found", so a run that
    # checked nothing must not return it.
    result = runner.invoke(app, [], prog_name="exposure-check")

    assert result.exit_code == 2
    assert "Usage: exposure-check" in _plain(result.output)


def test_the_installed_command_is_named_exposure_check() -> None:
    (script,) = entry_points(group="console_scripts", name="exposure-check")

    assert script.value == "exposure_check.cli:app"


def _plain(output: str) -> str:
    # typer colours its help when GITHUB_ACTIONS is set, as it is in CI.
    return click.unstyle(output)
