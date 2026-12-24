"""The `exposure-check` command line.

The exit code is part of the report: 1 for found, 2 for not checked, 3 for
both. So every way of stopping early must end without flag 1, and Python and
typer both use 1 for a failure. `_Command` keeps them from doing so.
"""

import sys
from collections.abc import Generator, Iterable
from contextlib import contextmanager, suppress
from pathlib import Path
from typing import Annotated, Any, TextIO

import typer
from typer.core import TyperCommand

from exposure_check.adapters import files, ollama
from exposure_check.core.report import (
    DraftGap,
    DraftNotChecked,
    DraftReport,
    ExitFlag,
    FileReport,
    OpenFailure,
    Report,
    report_draft,
    report_file,
)
from exposure_check.render import render_json, render_text, visible


@contextmanager
def _failures_exit_2() -> Generator[None]:
    """Turn every exception but `typer.Exit` and Ctrl-C into exit code 2, with no value printed."""
    try:
        yield
    except typer.Exit:
        # A RuntimeError, so it must be let through before `Exception` below.
        raise
    except typer.TyperException as error:
        # A usage error. Its message can repeat a file name that looks like an option.
        _say(f"Usage error: {visible(error.format_message())}\nTry exposure-check --help.")
    except SystemExit:
        # rich exits with 1 when the pipe closes while it prints the help.
        pass
    except Exception as error:  # noqa: BLE001 # an uncaught exception would exit 1, "found"
        # The type only: the message may quote a file or the draft.
        _say(
            f"exposure-check stopped on an unexpected error ({type(error).__name__})."
            " Count everything as not checked."
        )
    else:
        return
    _flush_or_close(sys.stdout)
    raise typer.Exit(ExitFlag.NOT_CHECKED)


class _Command(TyperCommand):
    """Reads the arguments and runs the command, both under `_failures_exit_2`."""

    def make_context(self, *args: Any, **kwargs: Any) -> Any:
        with _failures_exit_2():
            return super().make_context(*args, **kwargs)

    def invoke(self, ctx: Any) -> Any:
        with _failures_exit_2():
            return super().invoke(ctx)


app = typer.Typer(
    # Shell completion is installed by writing to the user's shell profile,
    # and this tool must not write files.
    add_completion=False,
    # Local variables can hold values read from the files being checked.
    # False is typer's default; it is set here so that turning it on is a
    # visible change in review.
    pretty_exceptions_show_locals=False,
)


@app.command(cls=_Command)
def main(  # noqa: PLR0913 # one parameter for each option of the command
    ctx: typer.Context,
    paths: Annotated[
        list[Path] | None,
        typer.Argument(metavar="FILE", help="The files going out with the story."),
    ] = None,
    *,
    scan: Annotated[
        list[Path] | None,
        typer.Option(
            metavar="FILE",
            help="A scan of a printed page, also to be checked for printer tracking dots."
            " Give it once per file.",
        ),
    ] = None,
    draft: Annotated[
        Path | None,
        typer.Option(metavar="FILE", help="The draft of the story, as plain text in UTF-8."),
    ] = None,
    model: Annotated[
        str | None,
        typer.Option(
            metavar="NAME",
            help="The model in your local Ollama that reads the draft. There is no default yet.",
        ),
    ] = None,
    no_draft_read: Annotated[
        bool,
        typer.Option("--no-draft-read", help="Do not read the draft; report it as not checked."),
    ] = False,
    as_json: Annotated[
        bool, typer.Option("--json", help="Print the report as JSON instead of text.")
    ] = False,
) -> None:
    """Check the files and the draft of a story for details that could expose a source.

    This version reads the draft only. It names a file's type, but it cannot
    check any file yet, and the report says so.

    Exit codes, which add up:

    0: everything was checked and nothing was found, which is not a clearance.

    1: something was found.

    2: something was not checked.
    """
    # A blank name, as an unset shell variable gives, counts as none.
    model = None if no_draft_read or model is None or not model.strip() else model
    if model is not None and draft is None:
        message = "--model needs --draft FILE, or the draft would be left out unnoticed."
        raise typer.TyperException(message)
    if not paths and not scan and draft is None:
        # Not exit 0, which would say that everything was checked.
        typer.echo(ctx.get_help())
        raise typer.Exit(ExitFlag.NOT_CHECKED)
    report = Report(
        files=tuple(_check_files(paths or (), scan or ())),
        draft=None if draft is None else _check_draft(draft, model, turned_off=no_draft_read),
    )
    _write(render_json(report) if as_json else render_text(report))
    raise typer.Exit(report.exit_flags)


def _check_files(paths: Iterable[Path], scans: Iterable[Path]) -> Iterable[FileReport]:
    scanned = set(scans)
    # A dictionary keeps the order given and drops a path given twice.
    for path in dict.fromkeys((*paths, *scans)):
        yield report_file(str(path), files.read_head(path), is_scan=path in scanned)


def _check_draft(
    path: Path, model: str | None, *, turned_off: bool
) -> DraftReport | DraftNotChecked:
    # The file is not opened at all unless a model is going to read it.
    if turned_off:
        return DraftNotChecked(path=str(path), reason=DraftGap.READ_TURNED_OFF)
    if model is None:
        return DraftNotChecked(path=str(path), reason=DraftGap.NO_MODEL)
    text = files.read_draft_text(path)
    # Tested for the reasons, not for `str`: each reason is a StrEnum, so a string too.
    if isinstance(text, OpenFailure | DraftGap):
        return DraftNotChecked(path=str(path), reason=text)
    return report_draft(str(path), ollama.read_draft(text, model=model))


def _write(report: str) -> None:
    """Print the whole report, or exit 2 when it cannot be written in full."""
    # None when the shell closed standard output, as `>&-` does. Python would
    # then drop the report without an error.
    if sys.stdout is not None:
        encoding = sys.stdout.encoding
        try:
            # A character the terminal cannot show is printed as an escape.
            sys.stdout.write(report.encode(encoding, "backslashreplace").decode(encoding))
            sys.stdout.flush()
        except OSError:
            pass
        else:
            return
    _say("The report could not be written. Count everything as not checked.")
    _flush_or_close(sys.stdout)
    raise typer.Exit(ExitFlag.NOT_CHECKED)


def _say(message: str) -> None:
    """Print to standard error, or nowhere if that is closed too."""
    with suppress(OSError):
        typer.echo(message, err=True)
    _flush_or_close(sys.stderr)


def _flush_or_close(stream: TextIO | None) -> None:
    """Close a stream that cannot be flushed.

    Python flushes both streams once more as it exits, and turns the exit code
    into 120 if that fails. It leaves a closed stream alone.
    """
    if stream is None or stream.closed:
        return
    try:
        stream.flush()
    except OSError:
        with suppress(OSError):
            stream.close()
