# exposure-check

**Check what your files and your draft give away about a source, before you publish.**

Status: early build. The command lists what the metadata of JPEG, PNG, TIFF and WebP images gives
away, and what the properties and comments of Word, Excel and PowerPoint files do. In Word it also
lists tracked changes, deleted text, hidden text and settings. It also reads a draft with a local
model you name, and reports details that could narrow down a source. No model has passed our tests
for a default yet: the best one missed about a third of the details. PDFs are listed as not checked,
and so is a search for printer dots. Do not rely on it.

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
uv run --locked exposure-check examples/photo.jpg --draft examples/draft.md --no-draft-read
```

This needs no model. It shows what an invented photo gives away, and lists the draft as not
checked. To have the draft read, start [Ollama](https://ollama.com), pull a model and name it. This
one is only an example. What it finds is no guarantee, and two runs on the same draft may differ
slightly:

```sh
ollama pull qwen3:4b
uv run --locked exposure-check --draft examples/draft.md --model qwen3:4b
```

Name the files going out with the story too, such as `photo.jpg memo.pdf`, and give a scan of a
printed page as `--scan FILE`. `--json` prints the same report as JSON. The report goes to standard
output only. It holds passages of your draft and values from your files, such as names and
positions, so take care where you redirect it.

### What is read in an image

EXIF with GPS, XMP, PNG texts, JPEG comments, and thumbnails and other pictures inside the file,
with their own metadata. The pixels are not looked at. These parts are recognised but not read, and
are listed as not checked where an image has them:

- camera maker notes, colour profiles, and IPTC and other Photoshop data;
- C2PA content credentials;
- XMP that is split over several parts of a JPEG, or has a document type;
- a part that is too large, and pictures and fields past the limits;
- data in EXIF that no field points to, and data after the end of the image.

A field this version does not know, or whose value it did not expect, is named and listed as not
checked too. So most photos straight from a camera give exit code 3.

Some hidden data is not noticed at all, such as data in a TIFF file that nothing in the file points
to. An image with it can still give exit code 0. The [overview](design/overview.md#known-gaps) lists
what we know of.

### What is read in an Office file

In Word, Excel and PowerPoint files, with or without macros:

- the document properties, with those a user added;
- the authors, dates and text of comments;
- the target of each link out of the file, such as a template's path. Of the web addresses that the
  text links to, only those with an e-mail address or a user name in them, or in SharePoint or
  OneDrive. The same goes for the place in a page that a link leads to and for the tip it shows, in
  Word and Excel;
- the dates and comments of the parts inside the file, and the names of those parts that no program
  gives by itself. A part that is listed as not checked is not named as well, unless its name is
  written in an odd way.

In Word, also:

- who made tracked changes and when, each name and time once, and the text that was deleted or moved
  and is still there;
- text that the page does not show: hidden by its own formatting or by a style, in an invisible part
  of an equation, or saved as a building block;
- the codes behind fields, unless they are Word's own with nothing personal in them, such as a page
  number or the name of the author, which the page shows;
- names and texts that the page does not show, such as bookmarks, content controls, and the choices
  of a form;
- settings, such as the source of a mail merge and document variables;
- the numbers Word gives to a document and to each time it was edited, on one line, and each language
  the text is marked with. So nearly every file saved by Word gives an exit code of 1 or 3.

In Excel, also the folder the workbook was last saved in, who reserved it, who made a scenario, which
accounts may edit a range, and notes on a defined name. In PowerPoint, also the names of sections and
custom shows. The rest of the text, sheets and slides is content, and is not reported. These parts
are listed as not checked where a file has them:

- pictures and other media, embedded files, macros, custom XML, printer settings, speaker notes, and
  data from add-ins;
- hidden sheets and slides, copies of the data behind pivot tables, data connections, and the
  history of a shared file;
- digital signatures and sensitivity labels;
- parts that are damaged, encrypted, too large, repeated, or that nothing in the document leads to,
  and any data that belongs to no part.

A name or a value this version does not expect is listed as not checked too. A file with a password,
or in the older format (`.doc`, `.xls`, `.ppt`), is not read at all, and neither is an OpenDocument
file. The [overview](design/overview.md#known-gaps) lists what is not noticed, such as hidden rows.

| Exit code | Meaning                                                                             |
| --------- | ----------------------------------------------------------------------------------- |
| 0         | Nothing was found, and no part we noticed was left unchecked; this is no clearance  |
| 1         | Something was found                                                                 |
| 2         | Something was not checked, the options were wrong or the run failed                 |
| 3         | Something was found and something was not checked                                   |

Ctrl-C and other signals that stop the run give codes above 3; Ctrl-C gives 130. A script should
compare the whole code, and treat any code other than 0 to 3 as a run that broke.

### Files made to cause harm

A file can be built to attack the program that reads it. exposure-check reads each file, except the
draft, in a separate process:

- It is stopped after 60 seconds.
- On Linux, and on macOS from version 12, it may use 2 GiB of memory at most. On Windows and older
  macOS there is no memory limit, so a hostile file could fill the computer's memory until the 60
  seconds are over.

A file that was stopped is listed as not checked, with the reason, and the next one is read. This
does not contain a file that takes over the process: such a file could do anything you can do on
your computer.

### Keep the draft on your machine

exposure-check sends the draft only to Ollama on 127.0.0.1, and refuses a model that Ollama says
runs elsewhere. It cannot see what Ollama does next. Before you use it on a real draft, turn off
Ollama's cloud features: put this in `~/.ollama/server.json` and restart Ollama.

```json
{
  "disable_ollama_cloud": true
}
```

[`examples/`](examples/README.md) has a command for each part as it is built.

## Layout

| Path                           | What is there                                                |
| ------------------------------ | ------------------------------------------------------------ |
| `src/exposure_check/cli.py`    | The `exposure-check` command                                 |
| `src/exposure_check/render.py` | The report as text and as JSON                               |
| `src/exposure_check/core/`     | Decisions over plain data, with no I/O                       |
| `src/exposure_check/adapters/` | Opens files, reads each in its own process, talks to Ollama  |
| `src/exposure_check/prompts/`  | The prompt for the draft read, shipped with the package      |
| `tests/`                       | pytest tests, with the dev command's tests in `tests/dev/`   |
| `tools/dev/`                   | The `dev` command for working on the project; not shipped    |
| `examples/`                    | A command per part that shows its output                     |

## Checking a change

```sh
uv run --locked dev check
```

This runs, in order:

- ruff's formatter and linter;
- pyright in strict mode, over every Python file in the repository;
- a check that every `pyright: ignore` and `noqa` names its rule and gives a reason, and that no
  comment turns a check off in any other way;
- import-linter: the command line and the module that starts the worker processes may not import
  Pillow, defusedxml or the code that reads files with them. The core may not import the adapters,
  the command line, typer, click, the file and network libraries, or the standard library's `socket`,
  `ssl`, `http`, `urllib` and `subprocess`. `open()` and `__import__` need no import, so review
  holds those. The shipped package may not import the `dev` command;
- pytest, with sockets turned off.

Every step runs even if an earlier one fails. Then the failed steps are listed and the command
exits with code 1. `--locked` makes uv stop first if `uv.lock` does not match `pyproject.toml`,
rather than quietly updating it. After pulling, run `uv sync --locked`: `uv run` adds missing
packages but leaves ones the lockfile dropped, so the local environment can drift from CI's.

```sh
uv run --locked dev lint-workflows
```

This lints `.github/` with actionlint and zizmor. It needs Docker, for actionlint.

CI runs both commands on every pull request and on `main`, and `dev check` on both Linux and macOS.
The `CI success` job fails unless all of them pass. The one exception is a macOS job that GitHub
cancelled before it got a runner: it passes with a warning, and can be re-run. Dependabot proposes updates to the Python
dependencies and the pinned actions weekly.

## Licence

Licensed under the Apache License 2.0.
