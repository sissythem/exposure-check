"""The `dev` command: checks for people and agents working on exposure-check."""

import time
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
    from exposure_check.core.reply import (  # noqa: PLC0415 # see the comment above
        ReplyFormatError,
        parse_reply,
    )
    from exposure_check_dev.render import render_check  # noqa: PLC0415 # see the comment above

    draft_text = _read_text(draft)
    try:
        parsed = parse_reply(_read_text(proposals))
    except ReplyFormatError as error:
        # The message names the place in the file and the problem, never a value.
        typer.echo(f"{proposals}: {error}", err=True)
        raise typer.Exit(2) from None
    typer.echo(render_check(check_proposals(draft_text, parsed)))


# Only the model the example is tried with. It fits a 6 GB graphics card, but no
# model has passed the gates for a default: see "no default model yet" in
# design/decisions.md.
_TRY_DRAFT_MODEL = "qwen3:4b"


@app.command(name="try-draft")
def try_draft(
    draft: Annotated[
        Path, typer.Argument(help="The draft, as UTF-8 text.", exists=True, dir_okay=False)
    ],
    model: Annotated[
        str, typer.Option(help="The Ollama model to read the draft with.")
    ] = _TRY_DRAFT_MODEL,
) -> None:
    """Read a draft with a model in a local Ollama, and print what is kept.

    Exits 1 when something was found, 2 when anything was not checked, 3 for
    both. Needs Ollama running on 127.0.0.1:11434 with the model pulled; see
    examples/README.md.
    """
    # Imported here for the same reason as in check-proposals.
    from exposure_check.adapters.ollama import read_draft  # noqa: PLC0415 # see the comment above
    from exposure_check_dev.render import (  # noqa: PLC0415 # see the comment above
        exit_code,
        render_read,
    )

    read = read_draft(_read_text(draft), model=model)
    typer.echo(render_read(read))
    raise typer.Exit(exit_code(read))


@app.command(name="eval-draft")
def eval_draft(
    directory: Annotated[
        Path,
        typer.Argument(
            help="A folder of drafts (NAME.md) with answer files (NAME.json).",
            exists=True,
            file_okay=False,
        ),
    ],
    model: Annotated[
        list[str], typer.Option(help="An Ollama model to measure. Give it once per model.")
    ],
    details: Annotated[
        bool,
        typer.Option(help="Also list, per draft, the concerns missed and each wrong flag."),
    ] = False,
) -> None:
    """Read every draft three times with each model, and score the reads against the answers.

    Prints recall, wrong flags and speed per run and over the runs, and each
    gate's verdict on the worst run. Writes no file. Exits 0 when every model
    passes every gate, 1 when any gate fails, and 2 when the drafts or answer
    files cannot be used. Needs Ollama on 127.0.0.1:11434; see evals/README.md.
    """
    # Imported here for the same reason as in check-proposals.
    from exposure_check.adapters import ollama  # noqa: PLC0415 # see the comment above
    from exposure_check_dev.eval_render import (  # noqa: PLC0415 # see the comment above
        render_header,
        render_model,
    )
    from exposure_check_dev.eval_run import (  # noqa: PLC0415 # see the comment above
        RUN_SETTINGS,
        EvalSetError,
        Harness,
        load_set,
        prompt_sha256,
        run_once,
    )
    from exposure_check_dev.eval_scoring import judge  # noqa: PLC0415 # see the comment above

    try:
        drafts = load_set(directory)
    except EvalSetError as error:
        # The message names the file and the place, never a value.
        typer.echo(str(error), err=True)
        raise typer.Exit(2) from None
    typer.echo(render_header(directory, drafts, prompt_sha256()))
    harness = Harness(
        read=ollama.read_draft,
        clock=time.monotonic,
        progress=lambda line: typer.echo(line, err=True),
    )
    all_passed = True
    for name in model:
        runs = [
            (setting, run_once(drafts, model=name, setting=setting, harness=harness))
            for setting in RUN_SETTINGS
        ]
        gates = judge([run for _, run in runs])
        all_passed = all_passed and gates.all_passed
        typer.echo(render_model(name, runs, gates, details=details))
    raise typer.Exit(0 if all_passed else 1)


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
