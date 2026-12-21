"""The `exposure-check` command line.

Only the help exists so far. The checks arrive with later pieces of
`plans/2026-12-20-first-slice.md`.
"""

import typer

app = typer.Typer(
    # Shell completion is installed by writing to the user's shell profile,
    # and this tool must not write files.
    add_completion=False,
    # Local variables can hold values read from the files being checked.
    # False is typer's default; it is set here so that turning it on is a
    # visible change in review.
    pretty_exceptions_show_locals=False,
)


# With no arguments, click prints the help and exits with code 2, which keeps
# exit 0 for "everything checked, nothing found".
@app.command(no_args_is_help=True)
def main() -> None:
    """Check the files and the draft of a story for details that could expose a source.

    Nothing is checked yet: this version only prints this help.
    """
