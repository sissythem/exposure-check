import click
from typer.testing import CliRunner

from exposure_check.cli import app

runner = CliRunner()


def test_help_describes_the_command() -> None:
    result = runner.invoke(app, ["--help"], prog_name="exposure-check")

    assert result.exit_code == 0
    assert "Usage: exposure-check" in _plain(result.output)
    assert "Nothing is checked yet" in _plain(result.output)


def test_a_run_with_no_arguments_shows_help_and_does_not_exit_zero() -> None:
    # Exit 0 will mean "everything checked, nothing found", so a run that
    # checked nothing must not return it.
    result = runner.invoke(app, [], prog_name="exposure-check")

    assert result.exit_code == 2
    assert "Usage: exposure-check" in _plain(result.output)


def _plain(output: str) -> str:
    # typer colours its help when GITHUB_ACTIONS is set, as it is in CI.
    return click.unstyle(output)
