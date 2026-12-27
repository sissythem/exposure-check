"""The `exposure-check` command line.

The exit code is part of the report: 1 for found, 2 for not checked, 3 for
both. Python and typer both use 1 for a failure, so `_Command` turns any
failure while the arguments are read or the command runs into 2. Two things
are outside its reach: a failure before the command starts (a broken install,
a PYTHONIOENCODING that names no encoding), which exits 1, and a signal that
kills the process.
"""

import sys
from collections.abc import Generator, Iterable
from contextlib import contextmanager, suppress
from pathlib import Path
from typing import Annotated, Any, TextIO

import typer
from typer.core import TyperCommand

from exposure_check.adapters import files, ollama, supervisor
from exposure_check.core.file_read import FileRead
from exposure_check.core.report import (
    DraftGap,
    DraftNotChecked,
    DraftReport,
    ExitFlag,
    FileReport,
    OpenFailure,
    ReadFailure,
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


def _path(raw: str) -> Path:
    # `Path("")` is the current folder, so an unset shell variable would be
    # reported as a folder that nobody named.
    if not raw:
        message = "the path is empty. If it came from a variable, check that it is set."
        raise typer.BadParameter(message)
    return Path(raw)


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
        typer.Argument(metavar="FILE", parser=_path, help="The files going out with the story."),
    ] = None,
    *,
    scan: Annotated[
        list[Path] | None,
        typer.Option(
            metavar="FILE",
            parser=_path,
            help="A scan of a printed page, also to be checked for printer tracking dots."
            " Give it once per file.",
        ),
    ] = None,
    # Lists, so that a second one is seen: for a single value, typer keeps the
    # last and says nothing, and a draft would go unchecked unnoticed.
    drafts: Annotated[
        list[Path] | None,
        typer.Option(
            "--draft",
            metavar="FILE",
            parser=_path,
            help="The draft of the story, as plain text in UTF-8. Give it once.",
        ),
    ] = None,
    models: Annotated[
        list[str] | None,
        typer.Option(
            "--model",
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

    This version reads the draft, the metadata of JPEG, PNG, TIFF and WebP
    images, and the properties of Word, Excel and PowerPoint files. It cannot
    check other files yet, and the report says so.

    Exit codes, which add up:

    0: nothing was found and no part we noticed was left unchecked; not a clearance.

    1: something was found.

    2: something was not checked.
    """
    draft = _at_most_one("--draft", drafts)
    model = _at_most_one("--model", models)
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


def _at_most_one[Value](option: str, values: list[Value] | None) -> Value | None:
    if not values:
        return None
    if len(values) > 1:
        message = f"{option} was given more than once. Run the command once for each."
        raise typer.TyperException(message)
    return values[0]


def _check_files(paths: Iterable[Path], scans: Iterable[Path]) -> Iterable[FileReport]:
    scanned = set(scans)
    # A dictionary keeps the order given and drops a path given twice.
    for path in dict.fromkeys((*paths, *scans)):
        yield report_file(str(path), _read_file(path), is_scan=path in scanned)


def _read_file(path: Path) -> FileRead | OpenFailure | ReadFailure:
    opened = files.open_regular(path)
    if isinstance(opened, OpenFailure):
        return opened
    with opened:
        return supervisor.read_file(opened)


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
