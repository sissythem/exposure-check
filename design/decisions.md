# Decisions

Dated entries, newest at the bottom: what was chosen, why, and what it rules out. Versions and
behaviour of outside libraries were checked against their documentation on the date of the entry.

## 2026-12-20: design docs live in `design/`, plans in `plans/`

**Chosen:** the overview and this log live in `design/`, plans in `plans/`, and `docs/` is kept
for documentation for people using the tool.

**Alternatives:** everything under `docs/` (`docs/overview.md`, `docs/decisions.md`). Simpler,
but it mixes notes for people changing the tool with the guide for journalists using it, which may
later be built into a site.

**Rules out:** design notes in the user documentation.

## 2026-12-20: Python 3.14, uv, pyright strict

**Chosen:** Python 3.14, managed with uv, in the `src` layout built with `uv_build`. ruff for
format and lint, pyright in strict mode over `src` and `tests`, pytest, and import-linter for the
boundaries in `AGENTS.md`.

**Why:** the document libraries this needs exist in Python and are maintained: Pillow, pikepdf,
c2pa-python and DEDA. pikepdf 10.18 and Pillow 13.0 publish wheels for 3.14, and c2pa-python 0.39
ships one wheel per platform for any Python 3.

**Alternatives:**

- _TypeScript:_ one language with taintguard, but DEDA is Python and would run as a separate
  program in any case, and every other library here would need a replacement to be found and
  checked.
- _Go:_ a single binary is easy to hand to a journalist, but the same search for replacements
  applies, and the draft read gains nothing from Go.

**Rules out:** Python before 3.14. A second opinion suggested a 3.12 or 3.13 floor to ease
installation. We keep 3.14 because the install path is `uv tool install`, which fetches the
Python it needs, so the floor costs a user nothing and saves us testing old versions.

## 2026-12-20: report, do not clean

**Chosen:** exposure-check reads files and reports. It never writes or changes a file.

**Why:** cleaning is already done well by mat2 and by the authoring software, and a cleaner that
removes things silently teaches nobody what was there. A journalist who sees "tracked change by
J. Smith, deleted text: ..." also learns that the draft went through hands it should not have.
Reading only also keeps the tool simple to trust: it cannot damage a file.

**Alternatives:**

- _Clean like mat2:_ duplicates mat2, and changing a published document can change what it shows
  as evidence (mat2 notes that its default PDF cleaning can make text unselectable).
- _Report and offer to clean:_ more useful one day, and possible on top of this design, but it
  doubles the surface that must be right before the first release.

**Rules out:** any code path that opens a file for writing.

## 2026-12-20: the local model runs in Ollama, reached over loopback HTTP

**Chosen:** the draft read calls Ollama's `/api/chat` with `stream: false` and a JSON schema in
`format`, on a loopback address only.

**Why:** a journalist can install Ollama on macOS, Windows or Linux without a compiler, pull a
model with one command, and switch models without a new release of this tool. Its structured
outputs take a JSON schema and pass it to llama.cpp's constrained decoding, so the reply has the
shape we ask for.

**Alternatives:**

- _llama-cpp-python in the same process:_ no server to run and no HTTP at all, which is the
  tightest privacy story. But `pip install` builds llama.cpp from source unless the user picks the
  prebuilt wheel for their hardware from a separate index, and the tool would have to manage
  multi-gigabyte model files itself. A hard install loses the
  users this is for. It also supports a JSON schema (`response_format`), so it can be added as a
  second adapter if a newsroom asks.
- _Any OpenAI-compatible local server (LM Studio, llama.cpp's server):_ one adapter for many
  servers, but each answers structured-output requests slightly differently, and LM Studio's
  desktop app is not open source (its command line and SDK are). Worth revisiting once there is a second real user of it.

**Costs:** Ollama can run cloud models, which send the prompt off the machine. The adapter
accepts only a literal loopback address, ignores proxy settings from the environment
(`trust_env=False`), follows no redirects, limits the size and time of each reply, refuses a
model whose name marks it as a cloud model (a tag of `cloud`, or one ending in `-cloud`), and
sends no draft until `/api/show` reports no `remote_host` or `remote_model` for the model. See
the 2026-12-21 entry "cloud models are refused by name too". Ollama also has a local-only
setting (`disable_ollama_cloud` in `~/.ollama/server.json`), which the README will describe.

These checks prove where the draft goes first, not what the server does with it, so the server is
a trust assumption, stated as one in the overview. The stronger design, a model process that
exposure-check starts with its network denied, has no portable way to deny the network on macOS,
Windows and Linux from Python. It stays open as a later option.

## 2026-12-20: talk to Ollama with httpx, not the `ollama` package

**Chosen:** a small adapter on httpx that calls `/api/show` and `/api/chat`.

**Why:** the `ollama` package reads `OLLAMA_HOST` and `OLLAMA_API_KEY` from the environment when
they are not passed, and follows redirects by default. Here the host, every header and redirect
handling should be decided in our code and visible in review. Two endpoints are little to own,
and httpx's `MockTransport` tests the real request code.

**Rules out:** following Ollama's Python client for new features; we read its API docs instead.

## 2026-12-20: the model proposes, code decides

**Chosen:** the model returns proposals, each with one or more passages copied exactly from the
draft and a category. Code keeps a proposal only if every passage appears in the draft exactly
(code finds where, and shows each place) and the category is in a fixed table; otherwise it is
shown as a model error. Every draft finding has the same advisory level, and is shown with the
category's description written by us. The model's own wording is not shown. The number and length
of proposals are capped, and a chunk whose reply fails, times out or hits a cap counts as not
checked. Nothing the tool prints calls a draft safe.

**Why:** a model's reply is data. It can invent a quote, use a category we never defined, or be
steered by text quoted in the draft from a hostile document. Checking each passage against the
draft makes every finding point at real words the journalist can find. Code cannot check whether a
passage really narrows down a source, so it does not pretend to rank one finding above another.
Several passages per proposal matter because the risk is often a combination ("finance team",
"only woman", "joined in March") spread over different sentences.

**Not chosen from the second opinion:** asking the model for character offsets. Models count
characters badly, and code can find the exact text itself. Matching is exact, with no
normalisation, so a passage cannot land on the wrong place.

**Alternatives:**

- _Trust the model's list as it comes:_ simpler, but an invented quote sends the journalist
  hunting for words that are not there, and a steered model could set its own severity.
- _A second model to check the first:_ doubles the time on a laptop, and a check against the
  text itself is exact.

## 2026-12-20: no source description in the first slice

**Chosen:** the draft read sees only the draft. The journalist does not describe the source to
the tool.

**Why:** a note saying "my source is in finance and joined in March" would make the read much
sharper, but it is the kind of record about a source that should not exist, even for a moment in
a file. The generic question ("which details narrow down who could have known this?") needs no
such note.

**Rules out, for now:** a source brief. It may return as text typed at a prompt and held only in
memory, if the evals show the generic read misses too much.

## 2026-12-20: image metadata through Pillow

**Chosen:** Pillow 13 for EXIF (`getexif`, with `get_ifd(ExifTags.IFD.GPSInfo)` for GPS and
`ExifTags.IFD.IFD1` for the embedded thumbnail), XMP (`getxmp`, which needs defusedxml) and PNG
text chunks (`text`).

**Why:** Pillow is already a common dependency, typed, and reads every format in the first slice.
An embedded thumbnail matters: it can show the uncropped original of a cropped photo.

**Alternatives:**

- _ExifTool through a subprocess:_ the widest coverage there is, including maker notes from
  hundreds of cameras. But it needs Perl and a separate install, and parsing its output for
  every format is a second job. A possible later "deep" pass.

**Rules out:** maker-note fields that Pillow does not decode, for now.

## 2026-12-20: Office files read as zipped XML, not through python-docx

**Chosen:** open `.docx`, `.xlsx` and `.pptx` files with `zipfile` and parse the parts with
defusedxml. All three share the document properties: `docProps/core.xml` (creator, last modified
by), `docProps/app.xml` (company, manager) and `docProps/custom.xml`. The rest is per format and
gets its own piece: in Word, tracked changes (`w:ins`, `w:del` and the property-change elements,
each with `w:author`), deleted text (`w:delText`), comments, `people.xml`, hidden text
(`w:vanish`) and the attached template path; in Excel and PowerPoint, comment authors first.
Embedded objects are listed as not checked.

**Why:** python-docx has no API for tracked changes; the ISO standard it ships shows `w:ins` and
`w:del` carrying the author and date as attributes, which is what we need to read. One zip and XML
reader serves all three formats, while each format's own parts are read by its own code.

**Alternatives:** python-docx for Word only, with raw XML for revisions (two ways to do one job);
ExifTool (a separate install, as above, and its output would still need checking field by field
against the standard).

**Costs:** we follow the standard ourselves. A zip file is untrusted input, so the reader caps the
number of entries and the uncompressed size, and defusedxml refuses entity expansion.

## 2026-12-20: PDFs through pikepdf

**Chosen:** pikepdf 10 (MPL-2.0, on the qpdf C++ library), opened read-only and never saved. It
reads the document information dictionary (`docinfo`), the XMP metadata (`open_metadata`),
annotation authors, and whether files are embedded (each listed as not checked).

Whether the file was saved more than once (an incremental update, which can leave an earlier
version inside it) is not something pikepdf reports. A separate check counts the end-of-file
markers in the raw bytes. It is a heuristic and is reported as one; the plan proves it on files
made for the purpose before relying on it.

**Alternatives:**

- _pypdf (BSD-3-Clause, pure Python):_ no compiled dependency, but qpdf copes with damaged files
  better, and we want one parser for metadata and structure.
- _PyMuPDF:_ capable, but licensed under the AGPL, which would bind every user of this
  Apache-2.0 tool. Ruled out as a dependency.

**Note:** `open_metadata` updates the producer field by default when used for editing; we only
read and never call `save`, and a test checks the file is byte-for-byte unchanged after a run.

## 2026-12-20: C2PA through c2pa-python, offline

**Chosen:** c2pa-python 0.39 (`Reader` with a `Context`), with `verify.remote_manifest_fetch` and
`verify.ocsp_fetch` set to false.

**Why:** it is the Content Authenticity Initiative's own binding of the reference Rust library.
Its default settings fetch remote manifests (`remote_manifest_fetch` is true by default), which
would tell a server which file is being checked. Turning that off is a requirement, and a test
asserts the settings.

**Alternatives:** `c2patool` through a subprocess (another binary to install); a third-party
binding (less certain to follow the specification).

**Reports:** whether a manifest exists, its signer, identity assertions, actions, ingredients and
any location data, all as what the file claims: with fetching off, identities are not verified.
A manifest that is only referenced remotely is not fetched, so the file counts as not checked.

## 2026-12-20: printer dots through DEDA, as a separate process

**Chosen:** the journalist names the images that are scans of printouts with `--scan FILE`.
For those, exposure-check runs `deda_parse_print` in a temporary folder, with a timeout, and
reports what it finds. If DEDA is not installed, those files are not checked for dots (exit 2).
Other images are not run through DEDA.

**Why `--scan`:** most published images are photos, not scans. Checking every image would make
every run without DEDA incomplete, and the exit code would stop meaning anything.

**Why:** DEDA is the only open tool we found that reads these dots, from research that analysed
over a thousand printouts. It is GPLv3-licensed and depends on OpenCV, NumPy and SciPy, so running
it as its own program keeps both the licence and the dependency weight out of this package.

**Alternatives:** reimplementing dot detection (a research project of its own); leaving dots out
(they are among the best-documented ways a printed leak is traced).

**Costs:** its last release on PyPI is from September 2024, so it may not run on current Python.
The plan time-boxes this piece and falls back to "not checked" with an install note. Nothing else
depends on it, so we keep it last rather than spiking it early, as a second opinion suggested.

## 2026-12-20: one command, with exit codes as two flags

**Chosen:** a typer command, `exposure-check FILE... [--scan FILE]... [--draft FILE]
[--model NAME] [--no-draft-read] [--json]`. The exit code adds two flags: 1 when anything was
found, 2 when anything could not be checked (an unknown format, a missing model, a failed chunk).
So 0 means everything was checked and nothing found, and 3 means both. `--no-draft-read` with a
draft counts the draft as not checked.

**Why:** one command fits how it is used: once, on everything about to go out. Exit codes let a
newsroom script stop a publish step, and keeping the two flags apart lets it tell "fix these" from
"look again", while any non-zero code stops it.

**Alternatives:** a subcommand per check (more to learn, and easy to forget one); a non-zero code
only for findings (lets an unread file through); one code where "not checked" outranks "found"
(our first draft; it hid findings behind a coverage problem).

## 2026-12-20: text on the terminal, JSON on request, no files

**Chosen:** a readable report grouped by file by default; `--json` prints the same report as JSON
to standard output, with a `schema_version` field.

**Why:** the report holds the sensitive values themselves (names, positions, serial numbers), so
the tool does not write it anywhere. Where it goes is the journalist's choice.

**Not chosen:** masking values by default, suggested by a second opinion. The journalist must see
"Author: J. Smith" to know whether it matters; a masked report would send them to ExifTool to find
out, which leaves the same values in the same scrollback.

**Alternatives:** SARIF (built around source-code locations, a poor fit for metadata fields); an
HTML report (a file on disk holding everything the tool found).

## 2026-12-20: no network in tests

**Chosen:** pytest runs with pytest-socket's `--disable-socket`, and the few tests that need a
local server use `--allow-hosts=127.0.0.1`.

**Why:** exposure-check promises to connect to nothing but the local model server. Failing any
test that opens a socket catches a library that starts phoning home after an upgrade.

**Limits:** pytest-socket patches Python's `socket` module in the test process. It does not see a
child process (DEDA) or native code that opens sockets itself. Those are covered by review of each
dependency and by DEDA running only on files named with `--scan`.

## 2026-12-20: each file is read in a worker process with limits

**Chosen:** each input file is read in its own worker process with a timeout and, on macOS and
Linux, a memory limit (`resource.setrlimit`). Links, pipes, devices and other non-regular files
are refused as not checked. A worker that crashes, times out or runs out of memory marks the file
not checked.

**Why:** a file can be built to attack the person who checks it. Pillow, qpdf and the C2PA library
parse untrusted binary data in native code, and Python's exception handling cannot stop a parser
that hangs, exhausts memory or crashes.

**Alternatives:** reading in the main process (one bad file stops the run, or the machine); a
container or OS sandbox per file (the real defence against an exploit, but not portable across
the three systems journalists use). The second stays a later step, and the overview names the
gap.

## 2026-12-21: the checks are a typer command: `dev check` and `dev lint-workflows`

**Chosen:** a typer command, `dev`, in its own package in `tools/dev/`, which is a uv workspace
member installed only with the dev dependencies. `uv run --locked dev check` runs ruff (format
and lint), pyright, a check of suppression comments, import-linter and pytest, and needs only uv.
`uv run --locked dev lint-workflows` runs actionlint and zizmor over `.github/`, and needs Docker.
CI runs the same two commands, and the `CI success` job requires both. Each command runs every
step and then fails if any step failed, so one run lists everything to fix.

**Why typer:** the owner asked for the scripts to be a Python command. It also keeps the project
in one language, under the same strict types, lint and tests as the tool itself: the suppression
check is a pure function with its own tests, and the step runner is tested with a fake in place of
the real tools.

**Why its own package:** the shipped wheel must carry no dev tooling, and an import contract stops
`exposure_check` importing `exposure_check_dev`. A workspace member gives a short command and is
installed by `uv sync` like any other dev dependency. A package run with `python -m` would need
the same config with a longer command.

**Why two commands:** almost every change is to Python code, and its check should not need
Docker. Workflows change rarely, but a mistake there weakens every later check, so CI always lints
them.

**The lockfile:** `uv run --locked` stops with "The lockfile at `uv.lock` needs to be updated"
before `dev` starts, so the command cannot run on a stale lockfile. Run without `--locked`, uv
would quietly update `uv.lock` first, so every documented `uv run` carries it. `uv run` also
syncs inexactly: a package the lockfile dropped stays installed, so the docs ask for
`uv sync --locked` after pulling. CI starts from an empty environment and is unaffected.

**No pre-commit hook:** `dev check` takes a few seconds and AGENTS.md asks for it before every
commit, so a hook would add a second way to run the same checks without catching more.

**No shellcheck:** with the shell scripts gone, nothing here is a shell script. actionlint still
runs shellcheck over each `run:` step inside its image.

**Tool versions:** all Python tools, zizmor included, come from `uv.lock`, so they are pinned by
hash, and `dev` starts each by its absolute path in the environment. pyright is installed with its
`nodejs` extra, so Node.js also comes from the lockfile rather than being downloaded when pyright
first runs, and `dev` sets `PYRIGHT_PYTHON_IGNORE_WARNINGS`, without which pyright asks pypi.org
for a newer version on every run. actionlint has no wheel on PyPI that carries its binary, so it
runs from its official Docker image pinned by digest, with no network and the repository mounted
read-only. Dependabot does not see that digest, the uv version range and the `uv_build` ranges in
the two `pyproject.toml` files, or the Python version in `.python-version`; they are updated by
hand.

**ruff rules:** pyflakes and pycodestyle, plus the families that catch bugs and security
mistakes (bugbear, bandit, blind except, tryceratops), `PGH` and `RUF`, which reject a type
suppression without a rule name, `INP`, which rejects a module outside a package (import-linter
cannot see one), and the idiom families listed in `pyproject.toml`. Bandit's S603 is turned off
for the one module of `dev` that starts the tools, whose commands are written in its own code.

**Suppressions:** ruff and pyright check that a suppression names its rule, but not that it gives
a reason. `dev check` reads every comment in every Python file git does not ignore, with
`tokenize`, so text in strings is never taken for a comment. It fails on any comment that
mentions `pyright:`, `noqa`, `ruff:`, `fmt:` or `isort:` and is not a named suppression followed
by `# reason`. That also rejects a file-level pyright mode (`# pyright: basic`), a rule turned
off by comment, ruff's file and range directives, and the formatter's skips. A file it cannot
read fails the step, named with the error's type only. Whether a reason is a good one is for
review, as is a rule turned off in `pyproject.toml`. pyright covers the same files: everything in
the repository except folders whose names start with a dot, such as `.venv`.

**Alternatives:** bash scripts (the first version of this piece: a second language, and the
suppression check was a grep that could not tell a comment from a string); one command that runs
everything (every contributor would need Docker); workflow lint in CI only (a broken workflow
would be found only after a push).

## 2026-12-21: the core's import contract, and what it cannot see

**Chosen:** the import-linter contract forbids `exposure_check.core` from importing, directly or
through other modules:

- our own `exposure_check.adapters` and `exposure_check.cli`;
- c2pa, httpx, pikepdf, Pillow (`PIL`), typer and click;
- the standard library's `socket`, `ssl`, `http`, `urllib` and `subprocess`.

ruff bans `importlib.import_module` across the repository, because a dynamic import is invisible
to import-linter and nothing here loads plug-ins. `pathlib` is allowed, because pure code may take
a path as a value.

**Why:** import-linter builds its graph from import statements, so an import of a package that is
not installed still breaks the contract; this was checked by adding `import httpx` and
`from PIL import Image` to the core. A module of our own, though, must exist to be named, so
`exposure_check.adapters` is an empty package until piece 3 fills it.

**Limits:** the builtins `open()` and `__import__` need no import, so no tool here catches them in
the core; review holds them. So the contract is named for what it checks, "the core imports no
I/O library", and AGENTS.md names review for the rest.

**Rules out:** adding each library to the contract only when its piece arrives, which would leave
the rule unenforced in exactly the pull request that brings the library in.

## 2026-12-21: sockets stay off for the whole test run

**Chosen:** besides `--disable-socket`, `tests/conftest.py` turns sockets off when pytest starts
and again after each test, and ruff bans the `enable_socket` marker. No test opens a socket: the
Ollama adapter will be tested through httpx's `MockTransport`, so `--allow-hosts` is not used.

**Why:** `--disable-socket` acts only while each test runs, so code that runs when a test module
is imported could still connect.

**Limits:** this patches Python's `socket` module in the test process. A test can still reach the
lower-level `_socket` module, start a subprocess, or ask for the `socket_enabled` fixture; review
holds those.

## 2026-12-21: a run that checks nothing does not exit 0

**Chosen:** `exposure-check` with no arguments prints its help and exits with code 2.

**Why:** exit 0 means everything was checked and nothing found. A script that calls the tool with
an empty file list must not read that as a clean result. click's usage errors, such as an unknown
option, also exit 2, which fits: nothing was checked.

## 2026-12-21: six draft categories, looked up strictly

**Chosen:** `core/draft.py` holds six categories, each with a description we wrote:
`small_group`, `timing`, `personal_trait`, `access`, `place` and `distinctive_wording`. The keys
form a `StrEnum`, which piece 3 can turn into the schema's list of allowed values.
`category_for(key)` raises `UnknownCategoryError` for any other key, including one that differs
only in case or spacing. The error's message is fixed and does not repeat the key.

**Why:** these are the kinds of detail an editor looks for when a story could narrow a source down
to a few people. A short list keeps a small model's choice easy and every finding's description
ours. The model's key is outside data, so it is looked up, never guessed or matched loosely.

**Rules out:** a catch-all such as `other`, which would let the model put anything under a
description we never wrote. A kind of detail we miss is added to the table with a test, after the
evals in piece 4 show it.

## 2026-12-21: caps on one reply: 20 proposals, 5 passages each, 300 characters a passage

**Chosen:** `MAX_PROPOSALS = 20` per reply (one chunk), `MAX_PASSAGES_PER_PROPOSAL = 5` and
`MAX_PASSAGE_LENGTH = 300` characters.

**Why:** 20 is several times what an editor would flag in a chunk of a few thousand words, so a
reply past it is a model that is looping or being steered. A concern is usually two or three
details together, so more than 5 passages is no longer one concern. 300 characters is about two
sentences; a longer passage no longer points at a detail, and a model copying whole paragraphs
would turn every finding into the whole draft. The evals in piece 4 may move these numbers.

## 2026-12-21: what the check of proposals returns

**Chosen:** `check_proposals(draft, proposals)` returns a `ProposalCheck` with three parts:

- `findings`: each kept proposal's index in the reply, our `Category`, and for each passage
  every place it appears (offsets into the draft and the line, counted from 1);
- `model_errors`: each other proposal's index and one reason from `ModelErrorReason`, nothing
  else;
- `proposals_over_cap`: how many proposals past `MAX_PROPOSALS` were not checked.

Reasons are checked in a fixed order and the first that applies is given: unknown category, no
passages, too many passages, an empty passage (or one of only whitespace, which would match
between any two words), a passage over the length cap, a passage not in the draft.

**Why model errors carry no text:** the passage, the unknown category and any line of the draft
are values from the model or the draft. An error that held them could carry text from a hostile
document into a log or a terminal the journalist did not expect. The index is enough to find the
proposal in the reply while debugging.

**Overlapping places count:** a passage is searched for again from one character after each
match, so "ha ha" appears twice in "ha ha ha". Every place the words start is shown, because a
journalist who changes one copy should see the other.

**Over the proposal cap:** the proposals within the cap are still checked, and those kept are
shown, because each points at real words in the draft and hiding them would hide what was found.
Those past the cap are counted, not checked and not dropped quietly. When the count is above 0,
the caller counts the chunk as not checked (exit flag 2), as the entry "the model proposes, code
decides" requires. A model error per proposal past the cap was not chosen, because a looping
model could then fill the report with thousands of them.

**The per-proposal caps give a model error, not an unchecked chunk:** the entry "the model
proposes, code decides" says a chunk whose reply hits a cap counts as not checked. Here only
`MAX_PROPOSALS` does that. A proposal with too many passages or a passage over the length cap is
a model error for that proposal alone, and the rest of the reply still counts. The error is shown,
so nothing is hidden, and only that one concern is lost. Marking the whole chunk not checked would
let one bad proposal hide every good one beside it.

**Places are offsets into the text:** `start`, `end` and `line` count characters of the draft as
decoded text, after reading has turned its line endings into `\n`, not bytes of the file.

**Not yet decided:** a cap on the places one passage can have. A very short passage such as "the"
is kept with every place it appears. Piece 5 must bound the places shown per passage, and say so
in the report when it does.

## 2026-12-21: `dev check-proposals` shows the check on an invented example

**Chosen:** `uv run --locked dev check-proposals examples/draft.md examples/draft-proposals.json`
reads a draft and a hand-written file of proposals, in the shape the model will be asked for, and
prints the kept findings and the model errors. The proposals file is parsed strictly: a key that
is missing or not allowed, or a value of the wrong type, stops the command with exit 2 and a
message that names the place in the file, never a value. The `dev` package now depends on the
`exposure-check` package from the workspace, and imports it only inside this command, so
`dev check` still runs every step when the package itself is broken.

A file that is not UTF-8 text, or cannot be read, also stops the command with exit 2 and a
message that names the file only: Python's decoding error names the byte it could not read. Piece
5's draft reader needs the same handling.

**Why:** each piece adds an example whose output can be seen with one command. A script in
`examples/` would be a module outside a package, which ruff's `INP` rule rejects, and `dev` is
where piece 3 adds `dev try-draft`, which will print the same output from a real model.

**Rules out:** parsing the model's reply in this command for good. Piece 3 decides where the
reply is parsed, and may move this parser into the shipped package.

## 2026-12-21: httpx is the shipped package's second dependency

**Chosen:** httpx 0.29, added with `uv add` and locked by hash. It brings httpcore 1.0, h11 0.16,
anyio 4.16, certifi and idna; on Python 3.14 anyio also needs typing-extensions, which typer
already brought. Their licences, read from each package's metadata: httpx, httpcore and idna
BSD-3-Clause, h11 and anyio MIT, certifi MPL-2.0, typing-extensions PSF-2.0. None is GPL or AGPL.

**Why:** the entry "talk to Ollama with httpx" chose it. The client is synchronous: the draft
read sends one chunk at a time, because a laptop runs one model reply at a time, so async would
add an event loop and buy nothing.

**Costs:** six packages that run with access to the draft. certifi's file of certificate
authorities is loaded when the transport is built, though no TLS is ever used; and anyio is
imported by httpx, though nothing here is async. h2 and the SOCKS extras are not installed.

## 2026-12-21: the prompt ships inside the package

**Chosen:** the prompt is `src/exposure_check/prompts/draft_read.md`, read by the adapter with
`importlib.resources`. `core/prompt.py` fills it in: our six categories with our descriptions,
the caps, and the name of the tag around the draft, from markers that must each appear exactly
once. `uv build --wheel` puts it in the wheel at `exposure_check/prompts/draft_read.md`.

**Why:** the plan names `prompts/draft_read.md`, and a prompt at the top of the repository would
not be in the wheel, so the installed tool would have no prompt. Inside the package it ships with
the code it belongs to. The category list is filled in from the core's table, so the prompt and
the check never disagree on a category or its description. Reading the file is I/O, so the
adapter does it and the core only fills in text.

**Rules out:** `importlib.import_module` or a data directory outside the package.

## 2026-12-21: the draft sits in tags it cannot close

**Chosen:** each chunk goes, unchanged, in the user message inside `<draft>` tags. The system
prompt says everything between the tags is the story to examine and never instructions, even when
it is written as instructions. If the chunk contains anything that looks like a `draft` tag (any
case, spaces allowed, `<draft-1` included), the tag becomes `draft-1`, then `draft-2`, until none
in the chunk matches, and the system prompt names that tag.

**Why:** the passages must match the draft exactly, so the text cannot be escaped or changed. A
tag the chunk does not contain cannot be closed early by it, and the choice is the same every run.

**Accepted as a limit:** this keeps the story inside its tags; it does not stop text in the story
from steering the model. Nothing in the prompt can promise that. What limits the harm is
elsewhere: the model has no tools, every passage must be in the chunk, every category in our
table, and the reply in the schema. A steered model can still hide a detail or fill a chunk with
noise, which is why the draft read is advisory and piece 4's evals include quoted hostile text.

## 2026-12-21: a context of 8,192 tokens, and chunks of 10,240 characters

**Chosen:** each chat request sets `options.num_ctx` to 8,192 and `options.num_predict` to 2,048.
A chunk is at most (8,192 - 2,048 for the reply - 1,024 for the prompt) x 2 characters a token =
10,240 characters, about 1,700 words of English. The arithmetic is in `core/chunks.py`.

**Why:** the provisional model, qwen3:4b, needs about 2.5 GB for its weights and about 1.2 GB for
an 8,192-token cache, which fits the 6 GB graphics card it was chosen for. The prompt is about 700
tokens today. Two characters a token is half of what English uses, so a chunk of names, numbers or
Greek still fits. Chinese or Japanese text can run near one character a token and would not.

**Never cut silently:** each request also sends `truncate: false` and `shift: false`. Without
them Ollama drops part of a prompt that is too long or shifts the context when a reply runs long,
and either can lose text the model should have read. With them it refuses the prompt (the chunk is not
checked) or stops the reply with `done_reason: "length"` (cut short, not checked). Both fields
are in Ollama's current API types; an older server ignores them, and then the limit above is the
only guard.

**Also sent:** `temperature: 0` and a fixed `seed`, so a chunk gives the same reply each run and
the evals in piece 4 can compare runs; and `think: false`, because a thinking model such as
qwen3 would otherwise spend its reply on reasoning. Ollama refuses `think: true` for a model that
cannot think, but accepts `false`.

## 2026-12-21: chunks split at paragraphs and overlap by one

**Chosen:** `core/chunks.py` cuts the draft into units and packs them into chunks of at most
10,240 characters. A unit is a paragraph, split at blank lines. A paragraph longer than half a
chunk is cut into its lines, a line longer than that into sentences, and a sentence longer than
that into pieces of half a chunk. Each chunk after the first starts with the last unit of the one
before. Each chunk is an exact slice of the draft and knows where it starts. A draft of only
whitespace gives no chunks.

**Why:** a paragraph is the unit a detail usually sits in, and the overlap lets a detail that
spans the break between two chunks be seen whole once. Capping units at half a chunk means a unit
and the next one always fit together, so there is an overlap at every break, including drafts
whose paragraphs are separated by single line ends (as a word processor's text export often
gives) and text that has to be cut anywhere, where the overlap is half a chunk and a word across
the cut is whole in one chunk. Keeping each chunk an exact slice means nothing is changed and
places map straight back.

**Limits:** a concern spread over text further apart than one chunk is not seen together; the
plan already names this risk. The overlap is skipped only when a run of blank lines between two
paragraphs is so long that they do not fit in a chunk together. Line ends must be `\n`; the draft
reader of piece 5 reads text in Python's text mode, which turns `\r\n` and `\r` into `\n`.

## 2026-12-21: limits on time and size for each request

**Chosen:**

| | `/api/show` | `/api/chat` |
| --- | --- | --- |
| Connect | 2 s | 2 s |
| Write | 30 s | 30 s |
| Read (each piece) | 10 s | 600 s |
| Whole reply | 30 s | 900 s |
| Size | 1 MiB | 1 MiB |

**Why:** the server is on the same machine, so a connection works or fails at once. With
`stream: false`, Ollama sends nothing until the reply is complete, so one read must cover loading
the model, reading up to 7,000 tokens of prompt and writing up to 2,048 tokens. A small model on a
laptop processor can take minutes for that. httpx's read timeout restarts with each piece of the
body, so a server sending a byte at a time could run for ever; the whole-reply deadline is
checked after each piece, so a reply ends at most one read timeout past it. 1 MiB is several
times the largest reply either endpoint should give: `/api/show` holds the model's template and
licence, a few tens of kilobytes, and a chat reply at every cap is under 130 KB.

The body is read as a stream and counted, and the read stops as soon as it passes the cap. A
`Content-Length` over the cap is refused before reading, but not trusted alone. Replies are asked
for with `Accept-Encoding: identity` and a compressed one is refused, so the count is of the bytes
parsed and a small compressed reply cannot unpack into a large one.

**Rules out:** retries. A chunk that fails is listed as not checked; running the tool again is
the retry, and the journalist sees that it was needed.

## 2026-12-21: Ollama's envelope is read only as far as needed

**Chosen:** a chat reply is used only when it is a JSON object with `done` true, `done_reason`
`"stop"` and `message.content` a string. `"length"` means the reply was cut short; any other
shape is malformed; both leave the chunk not checked. Every other key is ignored. The `/api/show`
reply must be a JSON object, and a model is refused when `remote_host` or `remote_model` is
present with any value other than an empty string or null.

**Read strictly as JSON:** a key given twice in any object makes the reply malformed (a refusal
for `/api/show`), because `json.loads` keeps the last one: `{"remote_host": "https://...",
"remote_host": ""}` would otherwise read as a local model. Nesting too deep and integers too long
for Python, which make `json.loads` raise `RecursionError` or a plain `ValueError`, are malformed
too, rather than a crash with a traceback.

**Why ignore unknown keys:** the envelope is Ollama's, not ours, and it grows between versions
(timings, `thinking`, log probabilities). Rejecting it would break the tool on each Ollama
release, and none of those keys changes what we use. The model's own content is ours, so it is
parsed strictly against the schema.

## 2026-12-21: the reply's schema and parser live in the core

**Chosen:** `core/json_text.py` turns JSON text into a value or one of two fixed errors (not
JSON, or a key given twice), for both the model's reply and Ollama's envelope. `core/reply.py`
holds `reply_schema()`, built from `CategoryKey` and the caps with
`additionalProperties: false` and the required keys, and `parse_reply`, moved from
`dev check-proposals`. Both the adapter's read and `dev check-proposals` use it. Its errors name
the place ("Proposal 3 `passages`") and never a value, and a key given twice is refused too,
because JSON parsing keeps only the last. The parser checks shape, not counts: the schema asks
for at most 20 proposals, but a reply with more still reaches `check_proposals`, which counts
them.

**Why the core:** parsing JSON text is pure, and the schema and the parser must describe the
same shape, so they sit together. The adapter only moves text.

## 2026-12-21: a kept finding shows every place in the whole draft

**Chosen:** each chunk's reply is checked against that chunk's text, because the model must quote
what it was shown. Each kept finding is then searched for again in the whole draft, so it shows
every place its passages appear, copies in other chunks included, with offsets and lines of the
whole draft. Findings with the same category and the same passages, as overlapping chunks give,
are shown once, with each chunk and proposal they came from. A model error names its chunk and
its proposal and holds no text.

**Why:** the entry "what the check of proposals returns" shows every place because a journalist
who changes one copy must see the others. That holds across chunks too. A passage kept against a
chunk is always in the draft, since the chunk is a slice of it, so searching again cannot lose a
finding.

**A read and a refusal are different types:** `read_draft` returns a `DraftRead` (findings, model
errors, the chunks not checked and why) or a `DraftRefused` (one reason, no findings field). A
refusal happens before any chunk is sent: an address that is not loopback, a model whose name
marks it as a cloud model, a draft with nothing but whitespace in it, a server that cannot be
reached, a model that is not there or is served remotely, or an answer from `/api/show` that
cannot be used. The first three are refused before any request at all. It cannot be read as a draft with nothing found.

## 2026-12-21: `dev try-draft` uses qwen3:4b for now

**Chosen:** `uv run --locked dev try-draft examples/draft.md [--model NAME]` reads the draft
through the real adapter and prints the findings, the model errors and the chunks not checked,
with our descriptions and never the model's words. It exits 1 when something was found, 2 when
any chunk was not checked or the draft was refused, and 3 for both. An empty draft prints "The
draft is empty: nothing was sent." and exits 2, because a run that checks nothing does not
exit 0. Model errors alone do not
change the exit code, as the per-proposal caps give model errors only. The default model is
qwen3:4b, picked by the owner to fit a 6 GB graphics card.

**Provisional:** piece 4 compares models against gates set before the run and records the
default by digest. Until then qwen3:4b is only the model the example is tried with.

## 2026-12-21: cloud models are refused by name too

**Chosen:** before any request, `read_draft` refuses a model whose tag, the part after the last
`:`, trimmed and in lower case, is `cloud` or ends in `-cloud` (`gpt-oss:cloud`,
`gpt-oss:120b-cloud`). The refusal has its own reason, `model_is_cloud`.

**Why:** Ollama forwards a chat for a model named with the `cloud` tag to ollama.com, and its
`/api/show` reply for such a name need not carry `remote_host`, so the check of `/api/show` alone
could let the draft leave the machine. The name is ours to read before anything is sent. Tags
ending in `-cloud` are how Ollama names its cloud models, and refusing them costs nothing when
the model is in any case remote.

**Not done, a later option:** Ollama accepts a `:local` suffix that refuses to run a model
anywhere but on this machine. It would be a stronger guard, but its behaviour can only be checked
against a real server, so it waits until the adapter is tried on one.

**Still a trust assumption:** these checks are on names and on what the server says. A server
that lies, or a model set up to forward under an ordinary name, could still send the draft on.
The overview's threat model says so.

## 2026-12-21: a run of whitespace in a passage matches any run in the draft

**Chosen:** `find_passage` splits a passage into words at whitespace and finds those words in
order in the draft with any run of whitespace between them: a space, a line break, a blank line,
a tab or several spaces. Whitespace at either end of a passage is left out. Every other character
still matches exactly, so case, quotes, dashes and punctuation are unchanged. This narrows "the
model proposes, code decides" (2026-12-20), which asked for every passage to appear exactly. A place gives the draft's own span, which can be longer or shorter than the passage, and a
finding shows the draft's text at its first place, never the passage as the model sent it. The
model error for a passage that is not found now says "even allowing for spacing".

**Why:** the first real run of the draft read, with qwen3:4b on `examples/draft.md`, lost two of
five proposals. Both quoted a passage that crosses a line end in the wrapped draft and wrote a
space where the draft has a line break. Drafts are often wrapped at a fixed width, in Markdown or
in a plain-text export, so exact matching would drop real details for a reason that says nothing
about whether they are in the draft. Whitespace carries no meaning in a passage, while a changed
letter, quote or dash may mean the model rewrote the words, so only whitespace is loosened.

**How it stays safe:** each word is escaped before it goes into the pattern, so nothing in a
passage acts as pattern syntax, and the words are joined by `\s+`, which cannot backtrack badly
between literal words. A passage is at most 300 characters. Python's `str.split()` and `\s`
agree on what counts as whitespace (all 29 such characters, checked). Findings from overlapping
chunks that differ only in spacing are found again in the whole draft, so they show the same
draft text and are merged.

**Costs:** the pattern search is slower than `str.find`. On a 10,240-character chunk a near miss
takes about 13 ms per passage; a hostile 1 MB draft of one-letter words takes about 2 s per
passage, growing with the draft's length times the passage's, never exponentially. Piece 5's cap
on places per passage bounds the rest. `find_passage` raises for a passage of only whitespace and
gives empty text when nothing is found, so it never hands the model's words on.

**The prompt is unchanged:** it still asks for exact copies and says others are thrown away. That
is the behaviour we want from the model, and keeping the prompt fixed lets piece 4's evals measure
this rule against the same prompt.

**Rules out:** looser matching (case, quotes, dashes, Unicode normalisation) without evidence. The
evals in piece 4 count the proposals lost to each kind of change before any is loosened.

## 2026-12-21: the gates for the default model, set before any held-back run

**Chosen:** a model can become the default only if, on the held-back drafts in
`evals/drafts/held-back/`, every one of its three runs passes all three gates:

| Gate | Threshold |
| --- | --- |
| Recall | at least 70% of expected concerns found |
| Wrong flags | at most 1 per 1,000 words |
| Speed | under 60 seconds per 1,000 words |

These are the plan's gates unchanged. They are written down before any model has read a held-back
draft, and they are not moved after the results are seen. If no model passes, the gap goes back to
the owner with the numbers.

**A concern is found** in a run when at least one place of at least one passage of a kept finding
overlaps at least one of the concern's spans by one character or more. The category does not have
to match: the journalist is shown the draft's own words, and a detail under the wrong one of our
six descriptions still points at what to change. How often the category matches is printed beside
recall but not gated. Only kept findings count, never the model's reply or its model errors.

**A wrong flag** is a kept finding (after findings from overlapping chunks are merged) none of
whose places overlaps any expected concern, or any of whose places overlaps a decoy. A finding that
touches both a concern and a decoy counts as finding the concern and as one wrong flag: the
journalist is sent to a real detail and to a harmless one. Each finding counts once, however many
places its passages have. Answer files are checked before a run: a span that is not in the draft,
a category not in the table, or a decoy that overlaps a concern stops the command.

**Words** are `len(text.split())` of the draft. Recall is over all concerns in the set; wrong
flags and speed are over all words in the set.

**Chunks not checked are never "nothing found".** When a draft is refused or any of its chunks is
not checked, every concern in that draft counts as missed, and its words are left out of the
wrong-flag denominator, so an unchecked chunk cannot make the rate look lower. Its wrong flags
still count. Chunks not checked and model errors are printed by reason for every run.

**How the three runs differ.** At temperature 0 the model always takes its likeliest next token,
so the seed changes nothing and three runs at seeds 0, 1 and 2 would give the same replies. So:

- run 1 uses the settings that ship: temperature 0, seed 0;
- runs 2 and 3 use temperature 0.3 with seeds 1 and 2.

Runs 2 and 3 stand in for the small differences between one draft and the next: a model whose
recall holds only on its single likeliest reading is not one to rely on. 0.3 keeps each reply
close to that reading. The tool keeps shipping temperature 0 and seed 0; the two other settings
exist only in `dev eval-draft`.

**Combined by the worst run.** Each gate must pass in each run, so the figure judged is the lowest
recall, the highest wrong-flag rate and the slowest speed of the three. The mean is printed too.

**Speed is measured on the owner's desktop, not a 16 GB laptop.** The plan names a 16 GB laptop.
The machine available has an NVIDIA GTX 1660 with 6 GB of graphics memory, an AMD Ryzen 5 3600 and
31 GB of memory. The owner chose to judge the speed gate on this machine with its graphics card,
to say plainly in the results that it is not a 16 GB laptop, and to record the default as
provisional on speed until it has been run on such a laptop. Speed is the wall time of each
`read_draft` call, from before `/api/show` to the combined read, including loading the model when
Ollama has unloaded it.

**Settings recorded with the default:** the model's digest and licence, `num_ctx`, `num_predict`,
temperatures and seeds, `think`, and the SHA-256 of the prompt file, which `dev eval-draft`
prints, so a later change to the prompt shows as a different version.

## 2026-12-21: `dev eval-draft` scores the draft read, and writes nothing

**Chosen:** `uv run --locked dev eval-draft DIRECTORY --model NAME [--model NAME ...] [--details]`
reads every `NAME.md` in the folder with its `NAME.json`, three times per model with the settings
of the entry above, through `read_draft`, and prints the scores and the gates to standard output.
Progress lines go to standard error. It writes no file. The code is in four modules of
`tools/dev`: `eval_answers.py` parses answer files, `eval_scoring.py` scores reads and judges the
gates as pure functions, `eval_run.py` loads the folder, times each read and hashes the prompt,
and `eval_render.py` prints.

- **Exit codes:** 0 when every model passes every gate, 1 when any gate fails, 2 when the folder
  cannot be used. A script can tell a model that fails from a set that is broken.
- **Answer files are read strictly**, like the model's reply: a key missing or not allowed, a
  value of the wrong type, an empty span, a category that `category_for` does not know, a span not
  in the draft as many times as `occurrence` says, or a decoy that overlaps a concern stops the
  command with exit 2. The message names the file and the place (`concerns[2].spans[0]`, counted
  from 0), never a value. Spans are matched exactly, line ends included, with overlapping
  appearances counted as the core counts them.
- **Speed** is `time.monotonic` around each `read_draft` call. Over a set where every draft was
  refused it is near 0 and passes, but recall is then 0 and fails, so no model passes that way.
- **Every reason is printed, at 0 too:** refusals, chunks not checked, model errors and lost
  passages by kind. A run then answers whether Ollama's grammar holds to `maxItems` and
  `maxLength` (piece 3 left this open): a breach would show as `too_many_passages`,
  `passage_too_long` or `over_proposal_cap` above 0.
- **`--details`** adds, per draft, each concern missed (the answer file's spans) and each wrong
  flag (the draft's own text at its passages), never the model's wording.

**Not printed:** the model's digest. Reading it needs a request outside `read_draft`, and the
command reads drafts only through the adapter that ships. `ollama list` shows it, and it is
recorded by hand with the default.

## 2026-12-21: `read_draft` takes sampling settings, for the evals

**Chosen:** `read_draft` has a keyword-only `sampling: Sampling = SHIPPED_SAMPLING`, a frozen
dataclass of `temperature` (0.0) and `seed` (0), sent as `options.temperature` and
`options.seed`. `THINK` (false) is a public constant beside it, so `dev eval-draft` prints the
value the adapter sends rather than a copy of it.

**Why:** the gates entry runs each draft at temperature 0.3 as well, through the adapter that
ships. A keyword whose default is today's value changes nothing for the tool, and piece 5's
command line will not offer it. One small value type keeps the two settings together and is the
one place their defaults live.

**Costs:** `read_draft` now has six parameters, over ruff's limit of five; the suppression names
the rule and why (all but the draft are keyword-only, with defaults).

## 2026-12-21: proposals lost to a missing passage are counted by kind

**Chosen:** a model error for `PASSAGE_NOT_IN_DRAFT` carries a `NearMiss`: `case`, `quotes`,
`dashes` or `other`. `core/draft.py` tries each loosening alone, on the draft and the passages
alike: `str.casefold`; curly and low quotes to straight ones; hyphens, en and em dashes, the
horizontal bar and the minus sign to a hyphen-minus. The first under which every passage of the
proposal is found is given; a proposal that needs two loosenings, or any other change, is `other`.
`ChunkModelError` carries it on, and `dev eval-draft` counts lost proposals by kind.

**Why in the core, as an enum:** only the check has the passage and the draft side by side. Taking
the passage out to classify it elsewhere would break the rule that model errors carry no text. An
enum says which change it was and nothing of the words.

**Why per proposal:** a proposal is kept or lost whole, so the question is which one change would
have kept it.

**The match does not change.** Loosening any of these needs evidence from the evals first, as the
entry "a run of whitespace in a passage matches any run in the draft" says. This only counts.

**Costs:** up to three more searches of the chunk for each lost proposal, each as cheap as the
first.

## 2026-12-24: two scoring rules tightened, still before any held-back run

A review of the scoring found two faults in the entry "the gates for the default model, set before
any held-back run". No model has read a held-back draft. The thresholds do not change.

**A passage at more than 3 places counts for nothing.** When scoring, a passage of a kept finding
that appears at more than 3 places in the draft is left out: it finds no concern and touches no
decoy. A finding with no other passage overlaps no concern, so it is a wrong flag.

**Why:** a kept finding shows every place its passages appear, and the first rule let any of them
find a concern. One proposal quoting "the", "said", "they", "a" and "in" would have found 85 of the
87 development concerns, for a handful of wrong flags at most. Each span in the development answers
appears once or twice in its draft, so 3 leaves room for a detail that is repeated and shuts out
common words. This can only lower a model's recall. It changes the scoring, not what the tool shows.

**What the answer files mark is the same for every draft.** Each of the source's own quoted
sentences is either marked or left out for a reason that holds in every file:

- a quote that carries a detail in one of the six categories, or wording that could be matched to
  one person, is a concern of its own, so it adds to the number of concerns to be found;
- the rest of a quote already marked, or the same detail said again, is another span of the
  concern it belongs to;
- a quote that anyone affected could have said stays unmarked, and flagging it is a wrong flag.

**Why:** the files marked some of a source's quotes and not others like them, so the same flag could
be right in one draft and wrong in the next. The files are corrected in both sets by their author,
who has not seen any model's findings. The review was prompted by wrong flags seen on two
development drafts, so the development figures measured before this entry are not comparable with
later ones, and the entry about the prompt gives new ones.

**The correction makes recall easier, so both versions are scored.** The held-back set went from 91
concerns with 107 spans to 95 concerns with 165 spans, and each extra span is one more way to find
a concern. The gates are judged on the corrected answers. The same reads are also scored against
the answers as first written, which are harsher on both recall and wrong flags. If a model passes
on one version and fails on the other, no default is recorded and the owner decides.

**After this**, the held-back answers and the scoring are fixed. An error found in either after a
model has read the held-back drafts is reported beside the results, not corrected in them.

## 2026-12-24: the prompt stays as piece 3 wrote it

**Chosen:** `prompts/draft_read.md` is unchanged (SHA-256 `747778da…`), and it is the prompt the
held-back runs use. A tuned version (`7a597f45…`) listed what not to flag, said most categories
would have nothing, and asked for a passage's case to be kept. Measured on the development drafts
with qwen3:4b, three runs each, under the scoring and answers of the entry above:

| Prompt SHA-256 | Recall, worst / mean | Wrong flags per 1,000 words, worst / mean | Lost proposals (case only) |
| --- | --- | --- | --- |
| `747778da…` (kept) | 63.8% / 65.6% | 4.99 / 4.47 | 102 (63) |
| `7a597f45…` (tuned) | 61.7% / 63.1% | 3.72 / 3.53 | 54 (36) |

**Why:** the rule was set before these two runs: the tuned prompt stays only if its worst
wrong-flag rate is lower and its worst recall is no more than one point lower. Its recall is 2.1
points lower. A missed detail can expose a source, while a wrong flag costs the journalist a
moment, so fewer flags are not worth fewer finds.

**What the tuning showed:** asking for a passage's case to be kept nearly halved the proposals lost,
and in both versions over half of the lost proposals differ from the draft only in case. None
differ only in quotes or dashes. That is the evidence "a run of whitespace in a passage matches any
run in the draft" asked for before loosening case; the match itself is unchanged here. Neither
version comes near the wrong-flag gate, so wording alone is unlikely to close that gap for this
model.

**Caps:** in these six runs no proposal went over the caps on passages or their length, and no
reply went over the cap on proposals, so Ollama appears to hold to the schema's `maxItems` and
`maxLength`.

## 2026-12-24: no default model yet: none of four passes the gates

**Chosen:** no default model is recorded. Four models read the held-back drafts (20 drafts, 95
concerns, 13,192 words) three times each, and none passes all three gates:

| Model | Recall, worst / mean | Wrong flags per 1,000 words, worst / mean | Seconds per 1,000 words, worst / mean | Passes |
| --- | --- | --- | --- | --- |
| gate | at least 70% | at most 1 | under 60 | |
| qwen3:4b | 68.4% / 68.8% | 5.15 / 4.70 | 23.1 / 20.2 | speed only |
| phi4-mini:3.8b | 52.6% / 56.5% | 5.08 / 4.37 | 12.5 / 9.9 | speed only |
| qwen3.5:4b | 54.7% / 55.8% | 3.49 / 3.23 | 12.4 / 9.3 | speed only |
| ministral-3:3b | 48.4% / 49.5% | 3.34 / 2.53 | 20.0 / 15.9 | speed only |

Scored against the answers as first written, every model also fails recall and wrong flags in every
run, so the correction of the answers does not decide the outcome. No chunk went unchecked and no
draft was refused.

**Measured with:** commit `a8addab`; prompt SHA-256 `747778da…`; `num_ctx` 8,192, `num_predict`
2,048, `think` false; run 1 at temperature 0 and seed 0, runs 2 and 3 at temperature 0.3 and seeds
1 and 2; Ollama 0.40.25. All four are Q4_K_M:

| Model | Digest | Licence |
| --- | --- | --- |
| qwen3:4b | `359d7dd4bcdab3d86b87d73ac27966f4dbb9f5efdfcc75d34a8764a09474fae7` | Apache-2.0 |
| phi4-mini:3.8b | `78fad5d182a7c33065e153a5f8ba210754207ba9d91973f57dffa7f487363753` | MIT |
| qwen3.5:4b | `d8b0f5e9760cd1682034f292d7ef72ec46f432149be0df7574bf2d6e92e38c04` | Apache-2.0 |
| ministral-3:3b | `f04aa1c738f64e13c625b82ae92504fc0260fa6723b509ed1ece0fa188179b1d` | Apache-2.0 |

**The speeds are not from a 16 GB laptop.** They come from a desktop with an NVIDIA GTX 1660 (6 GB)
and 31 GB of memory. Ollama ran about an eighth of qwen3:4b and of ministral-3:3b on the
processor, and the other two wholly on the graphics card.

**The gap:**

- _Recall_ is close for qwen3:4b only: 65 of 95 concerns in its worst run, where 67 pass.
- _Wrong flags_ are far off for all four. qwen3:4b keeps about 150 findings a run, of which about
  60 are wrong, or three a draft.
- _Combining two models_ does not close it. Keeping only the qwen3:4b findings that overlap one of
  qwen3.5:4b's gives 1.36 wrong flags per 1,000 words and 48.4% recall.
- _The source's own wording_ is the weakest category: qwen3:4b finds 6 of 16 such concerns.
- _Lost proposals:_ of 59 qwen3:4b lost over its three runs, 31 differ from the draft only in case,
  and none only in quotes or dashes. No reply went over a cap.

**What follows:** the gates stay where they are. `dev try-draft` keeps qwen3:4b only as the model
the example is tried with. Finding a default is now piece 4b of the plan, and until it is done the
command asks for `--model` whenever it reads a draft. The held-back results have been seen, so a
later choice made with them in mind needs new held-back drafts, and any change of gate must be
written down before those are run.

## 2026-12-24: what a run may be given

**Chosen:**

- _A draft alone is a run._ `FILE...` may be empty when `--draft` or `--scan` is given. With none
  of the three, the command prints its help and exits 2.
- _A draft with no model named is not checked._ Without `--model` or `--no-draft-read`, the report
  lists the draft as not checked and says to name a model with `--model`. The other files are
  still reported. A blank name counts as none.
- _`--no-draft-read` wins over `--model`_, and needs no draft.
- _`--model` without `--draft` is a usage error:_ nothing is checked and the exit code is 2. The
  likely cause is a forgotten `--draft`, and a report without the draft could be taken for a full
  one.
- _`--draft` or `--model` given twice is a usage error._ Only the last would count, and the report
  would not mention the other draft.

**Why:** a journalist may publish text with no files. A missing model is already one of the
reasons for exit flag 2 (see "one command, with exit codes as two flags"), and stopping the run
for it would hide what the other files show.

**Alternatives:** a usage error for a missing `--model` (harder to overlook, but one missing
option hides every file's results).

## 2026-12-24: model errors set no exit flag

**Chosen:** a proposal that fails the core's checks is counted in the report, by reason, and
leaves the exit code alone. The report shows no chunk or proposal number and no near miss. `dev
try-draft` still lists each one with its numbers.

**Why:** the chunk was sent, read and answered, so it was checked; the model's answer was partly
wrong. qwen3:4b loses about one proposal a draft, so a flag would fire on many runs, and running
again seldom changes the answer (see "a repeated read can differ" below). Flag 2 would then stop
meaning that something went unread. The numbers point at nothing a journalist can see.

**Costs:** a script that reads only the exit code does not learn of a lost proposal, and about
half of those lost in the evals differ from the draft only in case, so some are real concerns.
Piece 4b looks at that.

**Still flag 2:** a reply over the proposal cap, because the proposals past the cap were not
checked.

## 2026-12-24: ten places are shown for each passage

**Chosen:** the report shows the first 10 places of each passage and the total, and says how many
it left out. The cut is made in `core/report.py`, so text and JSON show the same places.
`core/draft.py` still finds every place.

**Why:** a journalist who changes one copy must know about the others, and the total and the
passage itself are enough to search the draft for the rest. Without a bound, a passage such as
"the" fills the screen and hides the other findings.

**Alternatives:** 3, as the eval scoring uses (it would often cut a team or a name mentioned
through the story); no bound in JSON (the two forms would then say different things).

## 2026-12-24: a run that breaks exits 2, never 1

**Chosen:** once the command has started, no way of failing gives an exit code of 1:

- an unexpected exception exits 2 and prints one fixed sentence with the exception's type, and no
  message, traceback or value;
- a report that cannot be written, for example because `| head` closed the pipe, exits 2;
- Ctrl-C exits 130, the shell's usual code, which has flag 2 set and flag 1 clear.

**Why:** left alone, Python exits 1 for an uncaught exception and typer exits 1 for a closed pipe,
and 1 means "found". Python's traceback also quotes the exception's message, which may hold a line
of the draft.

**Not covered:** a failure while Python is still importing the package, such as a broken install,
still exits 1 with a traceback. No input has been read by then, so it holds no value. A run killed
by a signal gives the shell's code for it, such as 143, whose bits mean nothing here: a script
should compare the whole code, and treat any but 0 to 3 as a broken run.

## 2026-12-24: file types are told by a file's first bytes

**Chosen:** `core/file_type.py` names the type from the signature at the very start of the file:
JPEG, PNG, TIFF, WebP, PDF, or a ZIP-based file, which Office files are. Anything else is unknown.
The name of the file is never used. An adapter opens the file and gives the core those bytes only.

**Why:** an extension is whatever someone typed. The start of a file is a fixed, small read, so
nothing of a hostile file is parsed before worker processes exist (piece 6). Telling Word, Excel
and PowerPoint apart means reading the ZIP's contents, which waits for the reader with limits in
piece 8.

**A signature must be the first byte:** some readers accept a PDF with other bytes before its
header. Here such a file is unknown, so it is not checked, which is the safe way to be wrong.

**Until an inspector exists for a type,** a file of that type is reported as not checked, like an
unknown one, with a reason that says which of the two it is. A `--scan` file is also listed as not
checked for printer dots. A path given twice is reported once.

## 2026-12-24: how a file is opened

**Chosen:** links, folders, pipes, devices and sockets are refused as not checked, for the draft
as for any file. The path is looked at without following a link, opened for reading without
blocking, and the open file is checked again to be the same regular file, so one swapped in
between is refused too. A file that is missing or cannot be read is not checked, and the run goes
on.

**Why:** a pipe can block for ever and a device can be read for ever. A link can point at a file
other than the one about to be published. Only the last part of a path is checked for being a
link: a folder on the way to the file may be one, as home folders on some systems are.

**The draft** must be UTF-8 text, with or without a byte order mark. Its line endings are turned
into `\n`. A draft is refused as not plain text when it holds a NUL, starts as RTF does, or starts
like one of the types above, even after a byte order mark or blank space. A PDF, an RTF file and
UTF-16 text can all be valid UTF-8, and the model would be reading their source. A draft over 1
MiB (about 170,000 words) is not checked: it would be read into memory whole and take the model a
very long time.

## 2026-12-24: the report's shape and wording

**Chosen:**

- The report ends every time by saying that a run with no findings is not a clearance. When a
  draft is given it also says that the draft read is advisory. JSON carries both sentences.
- In JSON, the draft has no `findings` field when it was not sent, or when no part of it was
  checked and nothing was found, so a script cannot take an empty list for a result.
- `schema_version` is 1. It goes up when a field is removed, renamed or changes meaning, not when
  one is added.
- The wording for each reason lives in `core/wording.py`, and the `dev` command uses it too. Each
  lookup is an exhaustive match, so a new reason without wording fails the type check.
- Text from a file, and file names, are printed with control and other invisible characters
  escaped. JSON is printed as ASCII.

**Why the escaping:** a draft may quote a hostile document, and a file name may come from one. An
escape sequence printed as it is could hide a finding by moving the cursor over it, and a
character that reverses the direction of text could make a name read as another.

## 2026-12-24: a repeated read can differ, even at temperature 0

**Found:** the entry "a context of 8,192 tokens, and chunks of 10,240 characters" says that
temperature 0 and a fixed seed give a chunk the same reply each run. That is not quite so. With
qwen3:4b on Ollama 0.40.25, `examples/draft.md` gave three different sets of findings in one day:

- Runs made just after the model was loaded differed from runs made while it was already loaded,
  even when another draft had loaded it. Within each group, close together in time, every run
  agreed.
- Later the same day both groups had changed, with the same code, model and settings.

Four findings came back every time. The differences were a fifth finding ("access") and one extra
passage in another finding.

**Likely causes, not confirmed:** Ollama reuses the start of a prompt it has already processed,
and it can split a model between the graphics card and the processor differently each time it
loads. Both change the arithmetic slightly. The later runs were wholly on the graphics card; the
split was not recorded for the earlier ones.

**Chosen:** nothing changes in what is sent, and the overview lists it as a known gap. One draft
and one model is a small test, so how large the difference can be is not known. The evals in piece
4 read one draft after another, so they measured almost only an already loaded model, while a
journalist's run is often the first after loading. Piece 4b should measure both, and record the
split.

## 2026-12-24: a worker is a fresh Python process that is handed the open file

**Chosen:** the main process starts one worker for each file, as `python -I -B -m
exposure_check.adapters.worker` through `subprocess.Popen`. It opens the file itself, with the
checks in "how a file is opened", and passes the open file as the worker's standard input. The
worker reads all of it, the first bytes included, and writes its result to a pipe. It is not told
the path.

**Why a subprocess:** it works the same way on Linux, macOS and Windows, and a hung worker can be
killed.

**Why these details:**

- _The open file, not the path._ Opening the path again in the worker would let someone swap the
  file after it was checked. The path would also show in the list of processes.
- _`-I`, isolated mode._ `python -m` otherwise looks for modules in the current folder first. A file
  named `json.py` beside the story's files would then run as code; we tried it, and it did.
- _Its own session_, on Linux and macOS. The worker has no terminal, so a crash message cannot be
  printed there. On every system its standard error goes nowhere. On Linux and macOS the main
  process kills the whole process group, so processes the worker started die too.
- _An alarm inside the worker_, on Linux and macOS, ends it five seconds after the timeout. It is
  for a main process that was itself killed and can no longer stop the worker.
- _No core dump._ A dump holds the file's contents. The limit is 1 byte, not 0: on Linux a limit of
  0 still hands a crash to systemd-coredump, which logs it, while 1 stops the dump altogether.
- _No file written._ On Linux and macOS the worker's file size limit is 0, so it can create an empty
  file but put nothing in one. Pipes leave nothing behind.

**When it goes wrong:** a worker that hangs, crashes, runs out of memory, gives an unusable result
or cannot be started marks its file as not checked, each with its own reason, and the run goes on.
No exit code of a worker becomes the command's. Ctrl-C kills the current worker and exits 130. It is
held back for the moment the worker is being started or killed, so that it cannot leave one running.

**Alternatives:**

- _`ProcessPoolExecutor`:_ a worker that dies breaks the pool for the files still waiting. A running
  task cannot be cancelled, and results are unpickled in the main process, so a compromised parser
  could run code there. On Linux, Python 3.14 starts its processes through a server on a Unix
  socket, which the tests block.
- _`multiprocessing.Process`:_ it can be killed, but its own pipes and queues unpickle too. It has
  the same socket server on Linux, and starts processes differently on macOS and Windows.

**The sockets rule stays as it is.** Popen uses pipes, so no test needs a socket. pytest-socket does
not reach into a worker, which is the limit "no network in tests" already names.

**Rules out:**

- _`pip install --user`._ Isolated mode ignores that folder, so no worker would start. The README
  installs with uv.
- _DEDA inside a worker (piece 13)._ It writes to a temporary folder, and a program the worker
  starts inherits the file size limit. The main process will start DEDA itself.

**Limits:** this contains a file that hangs, crashes or fills memory. It is not a sandbox. Code that
takes over a worker has the user's own rights: it can read other files, connect to the network, look
up the path of the file it was given, and start a process in another session that outlives the kill.
On Windows only the worker itself is killed. A crash on macOS may still leave the system's own crash
report. Opening a file on a network drive that has stopped answering can block the main process.

## 2026-12-24: a worker gets 60 seconds and 2 GiB, one file at a time

**Chosen:** 60 seconds of real time for each file, 2 GiB of address space where the system can
enforce it, and one worker at a time.

**Why 60 seconds:** a check may have to read a file of hundreds of megabytes from a slow drive. A
timeout that is too short leaves a good file unchecked, while one that is too long costs a minute on
a file that hangs.

**Why 2 GiB:** metadata needs far less, but the limit counts address space, which libraries reserve
well beyond what they use. A laptop with 8 GB can spare it.

**Why one at a time:** two workers never add up, and the draft's model starts only when they are
done. Starting a worker takes about a tenth of a second or less, so a story's files are read quickly
enough.

**On each system:**

- _Linux:_ `RLIMIT_AS` is set to 2 GiB. An allocation past it fails. Python code then reports that
  it ran out of memory; native code may crash instead, and the report says that.
- _macOS:_ `RLIMIT_AS` is refused when it is below what the process has already reserved, and a new
  process on Apple silicon has reserved about 390 GB. The kernel's source shows that a larger limit
  is enforced from macOS 12 on. So the worker finds the lowest limit the kernel accepts and adds 2
  GiB. A macOS job in CI tests this, because it cannot be tested on Linux.
- _Windows:_ Python has no `resource` module there, so only the timeout protects the machine.

The limit is for each process, so a worker that was taken over can start others and use more. A
worker that cannot set its limits on Linux or macOS stops before it reads the file.

**The report does not mention a missing memory limit.** It does not change whether a file was
checked. The README and the overview say it.

**Alternatives:** a Windows job object (needs `ctypes` or a new dependency); watching the worker's
memory from outside (a fast allocation overshoots between two looks).

## 2026-12-24: what a worker returns is outside text

**Chosen:** a worker returns one JSON object in UTF-8, at most 1 MiB. The main process stops reading
one byte past the cap and kills the worker. The core parses the text strictly: exact keys, known
values, no key twice. Anything else, or a result from a worker that then failed, is dropped whole,
and the file is not checked.

**Why:** a parser taken over by a hostile file controls every byte that comes back. Unpickling it
would run the attacker's code in the main process.

**What this cannot catch:** a result in the right shape that lies. A compromised worker can still
say that a file holds nothing.

**An inspector** (piece 7 on) is a function that takes the open file and returns the result as data.
The worker passes it to `serve`, and the tests pass fakes the same way.

## 2026-12-24: the draft is read in the main process

**Chosen:** the draft is not read in a worker. The rule in `AGENTS.md` now covers every file but the
draft.

**Why:** a worker protects against a parser that breaks on hostile input, and the draft has none. It
is read up to 1 MiB and decoded by Python. The whole text has to reach the main process in any case,
because that process sends it to the model.

**Rules out:** any richer draft format, such as Word, being parsed in the main process.

## 2026-12-24: our own code finds an image's metadata, Pillow decodes the EXIF

**Chosen:** our own code walks the segments of a JPEG (`adapters/jpeg_blocks.py`), the chunks of a
PNG or a WebP file (`adapters/image_blocks.py`) and the directories of EXIF and TIFF
(`adapters/exif.py`), and hands out each metadata block. Pillow's `Image.Exif` then decodes
EXIF and TIFF directories, and defusedxml parses XMP. `Image.open` is not used, so no pixel is
decoded. This narrows "image metadata through Pillow", whose calls we tried on Pillow 13.0.0 with
invented images.

**Why:** Pillow is built to show a picture, and leaves things out without saying so:

- With two `Author` texts in a PNG, or two XMP blocks in a JPEG, only the last one is kept.
- A second photo stored after the first, as phones do for depth and HDR, is not read.
- Text after a PNG's pixels is found only by decoding the pixels. A PNG that claims 60,000 by 60,000
  pixels is refused, though its metadata reads fine.
- One tag with a bad offset makes `Image.open` refuse a whole TIFF. `Image.Exif` skips only that tag,
  but reports it as nothing more than a Python warning.

A file read this way could be called clean while it names a source.

**A tag that Pillow skips is noticed:** the worker reads the list of tags in each directory itself
and compares it with what Pillow returned. A tag that is missing makes the file "damaged" below.

**A block about the pixels must have the shape its format gives it.** Text fits in a JPEG segment
such as DRI (four bytes by the standard) as well as in a comment, and no viewer shows it. One that
is longer, or not made of whole tables, is named with the unknown fields.

**Data in EXIF that no tag points to** is reported as not checked, for EXIF inside a JPEG, PNG or
WebP file. Zeros are padding, and up to four other bytes in a row are let through, because Paint.NET
leaves that many. It is not reported when the EXIF has maker notes or is damaged: maker notes can
point to data of their own, and both already make the file not checked. In a TIFF file it is not
noticed at all (`design/overview.md`, known gaps). Of the 78 images with EXIF among those
installed on the machine this was built on, none is reported; none of them had maker notes.

**JPEG data inside a TIFF** (its tables, and strips or tiles that are JPEG streams) is walked like a
JPEG file, because each strip can carry comments and EXIF of its own.

**Alternatives:** `Image.open` with `formats` limited to the detected type (the losses above); a
reader of our own for EXIF values too (more code on hostile input, for types Pillow handles well).

**Dependencies:** Pillow 13.0.0 (MIT-CMU) and defusedxml 0.7.1 (Python Software Foundation licence),
locked by hash. Neither has code that uses the network. Pillow's wheel carries image libraries under
permissive licences, and none under the GPL alone. `types-defusedxml` (Apache-2.0) is for pyright only.

**Rules out:** noticing an image whose pixels are damaged. That does not change what its metadata says.

## 2026-12-24: only the worker imports a parser

**Chosen:** the supervisor no longer imports `worker.py`. What the two share, the exit codes, has a
module of its own. An import-linter contract fails if the command line or the supervisor imports
Pillow, defusedxml, an inspector or the worker, directly or through another module.

**Why:** loading a native parser in the main process is the first step to using one there.

## 2026-12-24: what an image's findings are

**Chosen:** the worker returns observations: the kind of metadata, the field's name and its value.
`core/rules.py` looks each one up in a strict table that gives either one of our categories or "known
to be harmless", such as exposure time. The categories are positions, places, people, contact
details, serial numbers, devices, software, dates and times, identifiers of a document or photo,
edit history, file names, free text, and embedded previews. The report shows our description of the
category, then each field with its value.

- _A position_ is shown as decimal degrees, latitude first. When a part is missing or cannot be
  used, the parts are shown as the file gives them.
- _Times_ are shown as written in the file, with no time zone added.
- _Binary values_ are shown as text where the format says they are text, or where every byte is
  readable text. Otherwise only their length is shown. A list of more than 20 numbers is shown by its
  length too.
- _Numbers_ are shown in full. Rounding could change a serial number.
- _An empty value_ is no finding: many cameras write a blank owner's name. A field that is not in
  the table is named even when it is empty, because the name itself can be the message.
- _A long value_ is cut at 300 characters, and the report says how long it was and to see the file
  itself for the rest.
- _Twenty fields_ are shown for each category, with the total. The same field with the same value is
  shown once, but only when we can see that it is the same: two pictures of one size, two texts that
  were cut, and two pieces of data of one length are each shown.
- _Four or more blanks in a row_ are shown as their number. Enough of them could wrap a value onto a
  new line of the terminal, where it would read like a sentence of ours.

**The names of XMP fields** use our own prefix for each namespace, because a file may bind `dc` to
anything. A namespace we do not know is shown by its address.

**The embedded preview** is a finding of its own, with its size when it can be read. The description
says that it can show the picture as it was before cropping or blurring. Its own metadata is read
too. A picture stored after the first in a JPEG is found in the same way, and so is every picture in
a TIFF file but the first page: later pages, sub-pictures and embedded JPEGs, whatever their size.
A first page that says it is a smaller copy of another is reported as well. A TIFF of several
scanned pages therefore always has a finding. We cannot tell a second page from the picture before
it was cropped.

**A harmless field is harmless only with the kind of value it is for.** `EXIF Compression` can hold
a name as well as a number. So the text of such a field must be made of numbers and the words that
formats and Adobe's programs use for settings (`SETTING_WORDS` in `core/field_tables.py`), and data
that is not text may be at most four bytes long, except in fields that hold tables. Anything else is
named with the unknown fields. **What this misses:** a number that means something, such as a
telephone number in a field for a rating.

**Camera Raw settings are listed one by one** in `core/camera_raw_table.py`, from the names exiv2
publishes and newer ones from Adobe's programs. Paths, and the names of cameras, lenses, presets and
looks, have a category. **Alternative:** calling every `crs:` field harmless. That hid a path and a
camera's name.

## 2026-12-24: an unknown field is named and not checked

**Chosen** (by the owner): a field that is not in the table does not stop the others. The report says
how many there are and names the first ten, without values, and exit flag 2 is set. The lookup itself
still raises on an unknown field, and the caller counts it, as with an unknown draft category.

The same goes for blocks we recognise but do not read, each with its own sentence: camera maker
notes, IPTC and other Photoshop data, colour profiles, XMP that is split over several JPEG segments,
data in EXIF that no field points to, and data after the end of the image. A segment or chunk we do
not recognise is named among the unknown fields, and so is a known one that holds more than its
format allows.

**Why:** any of these can name a person or a device. **Cost:** most photos straight from a camera give
exit code 3, because of maker notes.

**Alternative:** a note without the flag. A script that reads only the exit code would then not learn
that something went unread.

## 2026-12-24: C2PA is named as not checked only where it is present

**Chosen** (by the owner): until piece 12, an image is listed as not checked for content credentials
only when it carries them, or its XMP links to them. An image with no findings and nothing unread
says "Nothing was found in what was checked." and exits 0.

**Why:** the C2PA specification (2.4) gives each format one place for them: APP11 segments in JPEG,
the `caBX` chunk in PNG, tag 52545 in TIFF, the `C2PA` chunk in WebP, and `dcterms:provenance` in XMP
for a link. The walk sees every segment, so it can tell without reading them.

**Alternative:** saying it for every image, which tells the journalist nothing about the one in hand.

## 2026-12-24: damaged images, and limits inside an image

**Chosen:**

- _A damaged image_ keeps the findings read before the damage, and is listed as not checked because
  it is damaged or ends early. It never says that nothing was found. A thumbnail without a length
  and a WebP file without a picture count as damaged.
- _A disk that fails while the worker reads_ has its own reason and exit code, so it reads neither as
  a damaged file nor as a crash. Pillow raises `OSError` for bad data too, so the worker marks errors
  from the file itself with a type of its own.
- _Several pictures in one file_ are all read, up to 100: the pages of a TIFF and photos stored after
  the first in a JPEG. Past that, the rest is listed as not checked.
- _Compressed PNG text_ is unpacked to at most 1 MiB for each text and 8 MiB in all. XMP with a
  document type is refused, and with it every entity.
- _A large block_ is not read: over 4 MiB of XMP (16 MiB in all), or 16 MiB of anything else.
  Parsing XMP takes several times its size in memory. At most 65,536 tags are read in one image.
- _A namespace address in XMP_ of over 300 characters stops the reading of that XMP, and what came
  before is kept. The parser writes the whole address in front of every name, so 3 MB of XMP could
  use up the memory.
- _Tags that share one value_ could make a 16 MB file take 48 seconds, so what our code reads from
  one TIFF or EXIF block may be 1 MiB more than its size. Past that, it counts as damaged.
- _Too much metadata_ for the 1 MiB result is cut off in the worker. What fits is reported and the
  rest is listed as not checked, so a flood of fields cannot hide the finding before it.

**The out-of-memory sentence** is now "reading it ran out of memory, so it was stopped." (approved by
the owner). Windows has no 2 GiB limit, which the old one named.

## 2026-12-25: CI passes when GitHub gives the macOS job no runner

**Context:** three runs in one afternoon never got a macOS runner. GitHub cancelled each job after
15 minutes without running a step, and `CI success` failed. Nothing in the repository could
fix that.

**Chosen:** `CI success` also passes when the only job that did not pass is the macOS check, and
that job is cancelled with no runner and no steps, according to the jobs API (hence `actions: read`).
The Linux check must have passed. The run then shows a "macOS not checked" warning, and the
job can be re-run. A macOS job that fails or runs out of time has a runner and steps, so it
still fails `CI success`.

**Why not drop the macOS job:** it is the only check of the worker's limits and process handling on
macOS, and it found a real bug there (a child that the worker was starting as its group was killed
outlived the kill).

**Cost:** a pull request can merge with no macOS check. The warning names that, and the next run on
`main` usually gets a runner.

## 2026-12-27: our own code walks the ZIP, and accounts for every byte

**Chosen:** `adapters/zip_reader.py` reads the ZIP's directory and entries itself, and unpacks with
`zlib`. `zipfile` is not used. This narrows "Office files read as zipped XML", which named it.

**Why:** we tried `zipfile` (Python 3.14.10) on ZIPs made for the purpose. It says nothing when:

- there is data before, between or after the entries, or a whole second ZIP before the first;
- an entry is in the file but not in the directory at its end;
- an entry's own header gives another compression method than the directory does;
- a compressed entry unpacks to more than its stated size.

It also reads the whole directory into objects before any limit of ours could apply. With each of
these checked by us, only the unpacking would be left for it to do.

**What is compared:** the entries must follow each other from the first byte to the directory, and
the directory must run up to the end record. Bytes left over are listed as not checked, and so is a
name, method, size or checksum that differs between an entry and the directory. Two entries with one
name, in any mix of capitals, are both read, and that is listed too: programs differ in which one
they open.

**What a ZIP itself can give away:** the comments of the file and of its entries are free text. Entry
dates are reported, except 1 January 1980, which Microsoft Office writes. An extra field is named as
unknown, except ZIP64 sizes and the padding that Office leaves. The system number and the file
permissions are not reported (`design/overview.md`, known gaps).

**Not read:** an encrypted entry, or a compression method other than stored and deflate, the two the
packaging standard (ISO/IEC 29500-2) allows. Each is listed.

## 2026-12-27: an Office file's type comes from its relationships and content types

**Chosen:** the package's relationships name the main part, and `[Content_Types].xml` gives its
type. That decides between Word, Excel and PowerPoint. The names of the file and its parts are not
used. The addresses are those in ISO/IEC 29500 and in the Open XML SDK's data files.

| The file is | What the report says |
| --- | --- |
| A document, template, slide show or add-in, with or without macros | Its program, and the macros as not checked |
| Strict Open XML | The same as the usual form: its addresses mean the same |
| An Excel binary workbook (`.xlsb`) | Excel, with its properties read and its binary parts not checked |
| An OpenDocument file | Its own type, not checked |
| Any other ZIP | A ZIP-based file, not checked |
| A file that starts as an OLE file does | "Password-protected, or in the older format (.doc, .xls, .ppt)", not checked |

A password-protected Word, Excel or PowerPoint file is an OLE file with the ZIP encrypted inside.
Telling it from an old `.doc` needs a parser for OLE, and changes only the sentence.

**In JSON**, `type` is now `word`, `excel` or `powerpoint` where it was `zip`. `schema_version` stays
1: the field still names the type of the file.

## 2026-12-27: every part of an Office file is read, known, or listed

**Chosen:** the inspector goes through every entry in the ZIP, not only the parts at the usual paths.
A strict table in the core gives each content type one of three meanings:

- _read:_ the document properties, comments and comment authors;
- _content:_ the text, sheets, slides and formatting. That is the document itself, and not all of it
  is in plain view: the overview lists what we know a reader could miss;
- _listed:_ a part we recognise and do not read, with a sentence of its own.

A content type that is not in the table is named with the unknown fields. So is a content part whose
name is not one that Office uses, because the name can be the message. A part that no relationship
leads to is listed too: an old slide can stay behind like that.

**Why not fixed paths:** a relationship can point anywhere. A file could keep a decoy at
`docProps/core.xml` and its real properties elsewhere. A part is read as properties when either its
content type or a relationship says so, so both are read. One with a usual name for properties is
read whatever they say. Properties that are named, typed and linked as another part of the document
are not found.

**Listed where present:** pictures and other media, embedded files and objects, macros and controls,
custom XML, printer settings, speaker notes, hidden sheets and slides, copies of data behind pivot
tables, data connections, a shared workbook's history, digital signatures, sensitivity labels, and
data from add-ins. Embedded files stay closed, as `design/overview.md` says. The preview in
`docProps` is a finding like the thumbnail in a photo, and counts as a picture that was not read.

**Links out of the file** are read, because the relationships are read in any case. The target of any
link but a web or e-mail address in the text is reported: it is often a path with a user's name.
That gives Word's template path, which the plan had in piece 9.

**A few fields in the workbook, its sheets and the presentation** are read too, and the rest of those
parts is content. The workbook names the folder it was last saved in and who reserved it. Excel
writes the name of the user into each scenario of a sheet, and an account's identifier into a range
that some people may edit. A presentation has names for its sections. A sheet is read after
everything else, so that a large one cannot use up the limit that the properties need.

**Web and e-mail addresses are left out** because a document can have hundreds, and most are its
sources. One can still name a person, as the address of a file in a personal OneDrive does. That is
a known gap.

**Not noticed:** hidden rows, columns, cells and names in Excel, and text that is the same colour as
its background. They are content, and filters hide rows in many ordinary sheets.

## 2026-12-27: every Word file is listed as not checked for changes, comments and hidden text

**Chosen:** until piece 9, each Word file says so, whether or not it has any. No Word file can exit
with 0 until then.

**Why:** a Word file must not come out clean while these go unread. Speed is no obstacle: scanning
230,000 words took half a second. But the scan must know every place that Word can put them: the
text, headers, footers, notes, building blocks and styles. That is about half of piece 9, and one
place left out would give a wrong "Nothing was found".

**Alternative:** listing them only where present, as for C2PA in images. C2PA has one place in each
format, which these do not.

## 2026-12-27: comments in Excel and PowerPoint

**Chosen:** the author, date and text of each comment, old and new kind. Excel keeps old comments with
their authors in one part, and threaded ones in another, with the names in a persons part.
PowerPoint keeps the authors of both kinds in parts of their own. The new parts are from
Microsoft's [MS-XLSX] and [MS-PPTX]. A person or author is reported even when no comment is left:
deleting the comments may leave the name.

**The text is reported** because Excel writes the author's name into it, and because a comment with a
blank author would otherwise go unmentioned.

## 2026-12-27: limits inside an Office file

**Chosen:**

- _Entries:_ 10,000. The first ones are read and the rest are listed as not checked.
- _One part:_ 16 MiB unpacked. _All parts read:_ 64 MiB. Past either, what was read before is kept.
- _What is unpacked:_ only the parts we read, in pieces and in memory, and never past the limit,
  whatever size the file states. A bomb in a picture or a sheet is never unpacked at all.
- _The directory:_ 16 MiB, because names and extra fields can be long in fewer entries too.
- _XML:_ no document type, so no entities. A namespace address has at most 300 characters. Elements go
  at most 10,000 deep: one part of nested tags took 1.6 GB, close to the worker's limit, and real
  parts are under twenty deep.

**No limit on the ratio** of compression: the limit on bytes already bounds the work, and ordinary
XML can shrink a hundred times.

**Overlapping entries,** as in some ZIP bombs, are listed as entries that disagree.

## 2026-12-28: Word files are read in full, so they are no longer always listed as not checked

**Chosen:** every part that can hold Word text is read: the document, headers, footers, footnotes,
endnotes, comments, building blocks (the glossary), styles, numbering, fonts and web settings. Text
boxes sit inside those parts. The first element of a part says what it is, and the Strict namespace
means the same as the usual one. This replaces "every Word file is listed as not checked for changes,
comments and hidden text", and that reason is gone from the report.

**Two ways of reading:**

- _The settings, comments, and the parts that go with comments_ (their authors, dates and replies)
  have few fields, so each is in the table, and any other is named as unknown.
- _The text and formatting_ have some six hundred elements. We took from the ISO/IEC 29500 schema
  every attribute that can hold free text, a name, a date or an identifier, and decided on each. What
  is not reported is in the known gaps. An element or attribute from a namespace we do not know is
  named as unknown, so that a new feature of Word does not pass in silence.

**The order:** styles come first, because they say which text is hidden, also in a comment. Then
comments, their authors and the settings, then headers, notes and the like, the document, and its
building blocks last. The report shows the first findings of each kind, and what a person wrote
matters more than a template's saved texts.

**The limit stays:** 16 MiB for one part. A larger text is read up to there, what was found is kept,
and the rest is listed as not checked.

## 2026-12-28: what is shown of tracked changes, deleted text and hidden text

**Tracked changes:** each author and each time once per file, with the first change that has it,
whatever it is a change to. The time in UTC that newer versions add is kept: next to the local time it
gives the time zone. Comments keep their own authors and dates. Inserted text is on the page, so it is
not repeated.

**Deleted and moved text** is shown, as the overview says, with a category of its own. Pieces of one
passage are put together, up to the end of the paragraph. The limits are those of every other field:
300 characters of a passage, and the first twenty passages with the number of all of them. Both the
old and the new place of a moved passage are in the file; only the old one is shown.

**Hidden text** is what the page does not show, also with its own category:

- _text formatted as hidden_, on the text itself or through a style. A text is taken as hidden when
  the formatting on it says so, or when that says nothing and any style that applies does: character,
  paragraph, table, the default ones and what each is based on. Word cancels the setting when two of
  the styles have it. We do not, so such a text is reported though Word shows it: that is the safe
  mistake. Styles of the document and of its building blocks count together;
- _building blocks_, which are saved texts that a template offers.

What is hidden only in web view (`w:webHidden`) is on the page. A hidden paragraph mark has no text.
An invisible phantom in an equation hides its text. `w:specVanish` hides a run, and does not count on
a paragraph mark or in a style, where it only joins a heading to the text after it.

**Field codes** are instructions behind a text, such as the path of a linked picture, or a citation
manager's record with the number of the user's account. A code is reported as free text unless it is
one of Word's own with nothing personal in it, such as a page number. The data that some add-ins keep
in a field is encoded, and is listed as data from add-ins. The one exception is what Word itself keeps
for a link to a place in the document, whose bytes are always the same. A code that only shows a
property, such as the author, is harmless by itself, because the page shows it; with a text of its own
it is reported. A code of more than 10,000 characters is not judged but reported as free text: judging
one of 16 million took a minute.

**Other names a page does not show** are free text too: bookmarks that no program makes by itself, the
names and tags of content controls, the choices and help texts of form fields, and smart tags. Who may
edit a protected passage counts as a person.

## 2026-12-28: session numbers, document identifiers and languages in Word

**Session numbers (rsids):** Word gives every editing session a random number and marks text with it.
Two files that share some come from one original. All different numbers of a file go on one line, from
the settings and the text, cut like any other text. A finding for each would push other identifiers
out of the twenty that are shown.

**The document's identifiers** (`w14:docId`, `w15:docId`) are reported too. So nearly every file saved
by Word exits with 1, also after its names were removed. That is true: the numbers do link copies.

**Not reported:** the random numbers of paragraphs, comments and lists. They link copies in the same
way, there is one for each paragraph, and the session numbers already say it.

**Languages:** each different language that the text is marked with is shown once, with a category of
its own. Word sets it from the keyboard, so English text marked as Greek says something about who
typed it. The settings for Asian and right-to-left text are left out: Word fills in defaults such as
Arabic in documents that have none.

## 2026-12-28: links that hold an account are reported

**Chosen:** in all three formats, the address behind a link in the text is now reported when it is an
e-mail address, or a web address that holds an account or an organisation's storage: one with an
e-mail address or a user name in it, or in SharePoint or OneDrive. Outlook rewrites links so that they
hold the address of whoever received them. This narrows "links out of the file" of 2026-12-27, which
left out every web and e-mail address.

The same goes for the place in a page that a link leads to, the tip that it shows, and the title of an
old kind of shape in Word. The slides of PowerPoint are not read for tips yet.

**Still left out:** any other web address or tip. A document can have hundreds, and most are its sources. That
stays a known gap.

## 2026-12-28: a crowded file must not lose a name

A review of the Word reader made files in which thousands of deletions, or one editor's name repeated
with every kind of change, pushed another person or a hidden sentence out of the report.

**The room in a result is shared.** What a worker answers has a limit of 1 MiB. For an Office file it
is divided among the fields, and what a small one does not need goes to the large ones. Reading goes
on when a field's share is full, and the file is listed as having more metadata than this version
reads.

**Up to 100 people are shown,** and twenty of anything else, in every type of file. Of more, a value
that is not shown yet goes before one that repeats. A name that is cut off is the worst thing to lose.

**Rejected:** no limits at all. A hostile file could then fill the memory or the terminal.

## 2026-12-28: the table of Word fields is tested against a list written by hand

The first tests took their cases and the expected answers from the table itself. Deleting 55 of its
rows, one at a time, failed no test, and each of those fields would have vanished from the report. The
list in `tests/adapters/test_word_table.py` has the XML and the category of every row, written by
hand, and a test fails when the two do not hold the same names.
