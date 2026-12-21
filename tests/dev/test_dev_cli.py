import click
from typer.testing import CliRunner

from exposure_check_dev.cli import app

runner = CliRunner(env={"COLUMNS": "100"})


def test_help_lists_both_commands() -> None:
    result = runner.invoke(app, ["--help"], prog_name="dev")

    help_text = click.unstyle(result.output)
    assert result.exit_code == 0
    assert "Run ruff, pyright" in help_text
    assert "lint-workflows" in help_text
