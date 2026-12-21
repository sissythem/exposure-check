"""The `dev` command: checks for people and agents working on exposure-check."""

import typer

from exposure_check_dev.steps import report, run_steps
from exposure_check_dev.tools import check_steps, run_command, workflow_steps

app = typer.Typer(
    help="Checks for working on exposure-check. Run with `uv run --locked dev ...`.",
    add_completion=False,
    no_args_is_help=True,
)


@app.command()
def check() -> None:
    """Run ruff, pyright, the suppression check, import-linter and pytest.

    Every step runs, then the failed ones are listed. Run before every commit.
    """
    raise typer.Exit(report(run_steps(check_steps(), run_command)))


@app.command()
def lint_workflows() -> None:
    """Lint .github/ with actionlint (in Docker) and zizmor.

    Run when you change .github/. CI runs it on every pull request.
    """
    raise typer.Exit(report(run_steps(workflow_steps(), run_command)))
