"""The `dev` command: checks for people and agents working on exposure-check."""

from pathlib import Path
from typing import Annotated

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


@app.command(name="check-proposals")
def check_proposals_command(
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
    # Imported here, not at the top, so `dev check` still runs and reports
    # every step when the package itself is broken.
    from exposure_check.core.draft import check_proposals  # noqa: PLC0415 # see the comment above
    from exposure_check_dev.proposals import (  # noqa: PLC0415 # see the comment above
        ProposalsFileError,
        parse_proposals,
        render,
    )

    draft_text = _read_text(draft)
    try:
        parsed = parse_proposals(_read_text(proposals))
    except ProposalsFileError as error:
        typer.echo(f"{proposals}: {error}", err=True)
        raise typer.Exit(2) from None
    typer.echo(render(check_proposals(draft_text, parsed)))


def _read_text(path: Path) -> str:
    """The file's text, or exit 2 with a message that names the file and no value from it."""
    try:
        return path.read_text(encoding="utf-8")
    except UnicodeDecodeError:
        # The decoder's message names the byte it could not read.
        typer.echo(f"{path}: is not UTF-8 text.", err=True)
    except OSError as error:
        typer.echo(f"{path}: could not be read ({type(error).__name__}).", err=True)
    raise typer.Exit(2)
