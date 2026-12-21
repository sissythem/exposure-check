# exposure-check

**Check what your files and your draft give away about a source, before you publish.**

Status: early build. The command exists and prints its help; it checks nothing yet. Do not rely
on it.

exposure-check will be a command-line tool that reads the photos, scans, PDFs and Office files
going out with a story, and the draft of the story, and lists what could help someone identify a
source: GPS positions and camera serial numbers, author names in tracked changes, PDF producer
fields, C2PA content credentials, printer tracking dots, and details in the text that narrow a
source down to a few people. It runs entirely on your machine, using a local language model for
the draft.

- The design and threat model: [`design/overview.md`](design/overview.md)
- Decisions and their reasons: [`design/decisions.md`](design/decisions.md)
- The plan for the first version, and how far it has got:
  [`plans/2026-12-20-first-slice.md`](plans/2026-12-20-first-slice.md)

## Try it

You need [uv](https://docs.astral.sh/uv/) 0.14. It installs Python 3.14 if you do not have it.

```sh
git clone https://github.com/sissythem/exposure-check.git
cd exposure-check
uv run exposure-check --help
```

[`examples/`](examples/README.md) has a command for each part as it is built.

## Layout

| Path                           | What is there                                               |
| ------------------------------ | ----------------------------------------------------------- |
| `src/exposure_check/cli.py`    | The `exposure-check` command                                |
| `src/exposure_check/core/`     | Decisions over plain data, with no I/O (empty so far)       |
| `src/exposure_check/adapters/` | Code that reads files and talks to the model (empty so far) |
| `tests/`                       | pytest tests                                                |
| `scripts/`                     | The check commands below                                    |
| `examples/`                    | A command per part that shows its output                    |

## Checking a change

```sh
scripts/check
```

This runs, in order:

- ruff's formatter and linter;
- pyright in strict mode;
- a check that every `pyright: ignore` and `noqa` names its rule and gives a reason;
- import-linter: the core may not import the adapters, the command line, typer, click, the file
  and network libraries, or the standard library's `socket`, `ssl`, `http`, `urllib` and
  `subprocess`. `open()` and `__import__` need no import, so review holds those;
- pytest, with sockets turned off.

Every step runs even if an earlier one fails, and the script exits non-zero if any did.

```sh
scripts/check-workflows
```

This lints what CI runs: actionlint and zizmor over `.github/`, and shellcheck over the shell
scripts in `scripts/`. It needs Docker, for actionlint and shellcheck.

CI runs both scripts on every pull request and on `main`. The `CI success` job fails unless both
pass. Dependabot proposes updates to the Python dependencies and the pinned actions weekly.

## Licence

Licensed under the Apache License 2.0.
