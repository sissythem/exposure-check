# exposure-check

exposure-check is a local command-line tool that checks the files and the draft a journalist is
about to publish for details that could expose a source. It is being built piece by piece from the
plan below; so far the command reads the metadata of images, the properties and comments of Office
files, tracked changes and hidden text in Word files, and a draft with a local model. It reads each
file in a worker process, and lists a file of any other type as not checked.

## The check

```sh
uv run --locked dev check
```

Run it before every commit. It runs ruff (format and lint), pyright, a check of suppression
comments, import-linter and pytest, and reports every failure in one run. If you change
`.github/`, also run `uv run --locked dev lint-workflows` (actionlint and zizmor; needs Docker).
CI runs both, and the `CI success` job fails if either fails, unless the only gap is a macOS job
that GitHub cancelled before it got a runner: that passes with a warning. The `dev` command lives in
`tools/dev/` and is not part of the shipped package. After pulling, run `uv sync --locked`, so
packages the lockfile dropped leave your environment too.

## Docs, and when to read them

- `design/overview.md`: what the tool is, the threat model, how the parts fit and the known gaps.
  Read it first.
- `design/decisions.md`: decisions already taken and why. Read it before proposing a different
  approach, and add a dated entry at the bottom when you take a new one.
- `plans/2026-12-20-first-slice.md`: the pieces of the current build, in order, with what "done"
  means for each. Read it before starting a piece, and update its Current state table when a pull
  request opens or merges.

## Project rules

The tool reads the most sensitive files a newsroom has, so most rules are about not leaking them.
Each rule names what enforces it. Rules marked "from piece N" become enforced when that piece of
the plan lands; until then, review holds them.

- **exposure-check connects to nothing but the local model server.** Only a literal loopback
  address, no proxy settings from the environment, no redirects, and no draft sent until
  `/api/show` reports no `remote_host`. C2PA reading runs with `remote_manifest_fetch` and
  `ocsp_fetch` off. (pytest-socket and `tests/conftest.py` fail a test run that opens a socket
  through Python's `socket` module while tests are collected or run, from piece 1; adapter tests,
  from piece 3; a test of the C2PA settings, from piece 12; review of every dependency change)
- **The process opens no file for writing and changes no input.** The report goes to standard
  output; DEDA works in a temporary folder that is removed.
  (`test_a_run_creates_no_file_and_changes_no_input` in `tests/test_cli.py`, with an image that is
  parsed; the same for a PDF, from piece 10; review)
- **No values in logs or error messages.** Logs and errors name the file and the check, never a
  value found, a line of the draft or a library's message, which may quote file content.
  (`test_an_unexpected_error_exits_2_and_prints_only_its_type` in `tests/test_cli.py`;
  `test_a_worker_that_fails_prints_nothing_even_when_somebody_listens` in
  `tests/adapters/test_supervisor.py`; review)
- **A file that could not be checked is never reported as clean.** It is listed as not checked,
  and the exit code carries flag 2. (`tests/test_cli.py`, which goes through every
  `ReadFailure`, `ReadGap`, `RefusalReason` and `NotCheckedReason`; `tests/adapters/test_files.py`
  for files that do not open; `tests/adapters/test_zip.py`, `test_office_package.py`,
  `test_office.py` and `test_word_parts.py` there for Office files; `tests/adapters/test_images.py`,
  `test_hidden_data.py` and `test_image_limits.py` there for images that are damaged or only partly
  read)
- **The model proposes, code decides.** A proposal is kept only if every passage appears in the
  draft exactly, apart from runs of whitespace, and its category is in the core's table. Draft
  findings are shown with our category description and the draft's own text, never the model's
  wording. No output ever calls a file or draft safe. (tests, from piece 2; review)
- **Every input file but the draft is read in a worker process** with a timeout and, on Linux and
  macOS, a memory limit, because files are hostile input to native parsers. The main process only
  opens the file. The draft is plain text and has no parser, so the main process reads it.
  (`tests/adapters/test_supervisor.py`, and
  `test_hostile_files_are_each_not_checked_and_the_next_file_is_still_read` in `tests/test_cli.py`;
  an import-linter contract that keeps the parsers out of the main process: name each new parser and
  inspector in it)
- **Lookups over outside data fail loudly.** A table from a format's field names or the model's
  categories to our meanings raises on an unknown key rather than guessing. The caller may count the
  key and report it as not checked. (`tests/core/test_rules.py`, `tests/core/test_draft.py`; review)
- **`exposure_check.core` does no I/O.** It imports no adapter, the command line, httpx, Pillow,
  pikepdf, c2pa, typer, click, or the standard library's `socket`, `ssl`, `http`, `urllib` or
  `subprocess`, and calls no `importlib.import_module`. (import-linter and ruff, from piece 1;
  review for `open()` and `__import__`, which need no import)
- **No dependency under the GPL or AGPL in the package.** GPL tools such as DEDA run as separate
  programs. (review of every dependency change)
- **Strict types.** pyright in strict mode over every Python file in the repository; a
  suppression names its rule and the reason on the same line, and no comment turns a check off in
  any other way. (pyright, ruff and the suppressions step of `dev check`, from piece 1; review for
  whether the reason holds)
- **Invented data only.** Examples, fixtures and eval drafts use obviously invented people,
  places and devices. The one exception is a published sample file from a format's own project
  (such as the C2PA samples), kept with a note of its source and licence. (review)
- **Conventional Commits** for commit messages and pull request titles. (review)
- **One plan piece per pull request**, branched from an up-to-date `main`, with the docs it makes
  wrong changed in the same pull request. (review)
- **Agents open pull requests; a person reviews and merges them.** Agents never merge and never
  turn on auto-merge. (review)
