"""The `dev` command: checks for people and agents working on exposure-check."""

from pathlib import Path
from typing import Annotated

import typer

from exposure_check.core.draft import check_proposals as check_draft_proposals
from exposure_check_dev.proposals import ProposalsFileError, parse_proposals, render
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


@app.command()
def check_proposals(
    draft: Annotated[
        Path, typer.Argument(help="The draft, as UTF-8 text.", exists=True, dir_okay=False)
    ],
    proposals: Annotated[
        Path, typer.Argument(help="The model's proposals, as JSON.", exists=True, dir_okay=False)
    ],
) -> None:
    """Check a file of model proposals against a draft, and print what is kept.

    Shows the core's check without a model. See examples/README.md.
    """
    try:
        parsed = parse_proposals(proposals.read_text(encoding="utf-8"))
    except ProposalsFileError as error:
        typer.echo(f"{proposals}: {error}", err=True)
        raise typer.Exit(2) from None
    typer.echo(render(check_draft_proposals(draft.read_text(encoding="utf-8"), parsed)))
