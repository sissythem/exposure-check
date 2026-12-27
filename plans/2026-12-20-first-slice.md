# Plan: the first slice of exposure-check

## Problem

A journalist about to publish has no single check of what the story's files and text give away
about a source. `design/overview.md` describes the tool; nothing is built yet.

## Goals

- `exposure-check FILE... [--scan FILE]... --draft FILE` lists, per file, metadata that names a
  person, a device or a place, and details in the draft that could narrow down a source.
- Images (JPEG, PNG, TIFF, WebP), PDFs, Office Open XML files, C2PA manifests, printer dots.
- Exit flags 1 (found) and 2 (not checked); text or JSON on standard output; no files written.
- One check command, CI, strict types and behaviour tests from the first commit.

## Not doing

Cleaning files, bad redactions, files inside files, HEIC, video, audio, OpenDocument, image
understanding, a source description, publishing to PyPI.

## What exists today

`LICENSE`, `.gitignore`, a README stub, and the design in `design/`.

## Decisions taken

All in `design/decisions.md`. The ones that shape the pieces: Ollama over loopback as a trust
assumption, the model proposes and code decides, a worker process per file, exit codes as two
flags, `--scan` for printer dots.

## Pieces

Each piece is one pull request that leaves `main` working and adds an invented example to
`examples/`, so its output can be seen with one command.

1. **Tooling.** `pyproject.toml` (uv, `uv_build`, `src/exposure_check/`), ruff with a named rule
   set, pyright strict, pytest with `--disable-socket`, import-linter's `core` contract, and a
   dev-only typer command whose `dev check` runs them all. CI runs `dev check`, and actionlint and
   zizmor through `dev lint-workflows`, behind a `CI success` gate, with actions pinned by SHA;
   Dependabot for uv and Actions. A typer command that prints its help.
   **Done when:** `dev check` passes locally and in CI on one test of the help text.

2. **Draft proposals in the core (riskiest part, so early).** `core/draft.py`: the category table
   with our descriptions, the proposal type (category and passages), caps, and
   `check_proposals(draft, proposals)`, which keeps proposals whose passages all appear exactly
   and returns the rest as model errors.
   **Done when:** table tests cover invented passages, unknown categories, a passage that
   appears twice, and caps exceeded.

3. **Ollama adapter.** `adapters/ollama.py`: literal loopback only, `trust_env=False`, no
   redirects, size and time limits, `/api/show` before any draft is sent, chunks with
   `num_ctx` set, the schema in `format`. The prompt in `prompts/draft_read.md`, draft in
   `<draft>` tags. A failed chunk is reported as not checked.
   **Done when:** `httpx.MockTransport` tests cover a non-loopback host, a remote model, a
   redirect, a malformed and an oversized reply; `dev try-draft` prints findings for
   `examples/draft.md` from a real local model.

3b. **Passages match across line breaks.** The first real run lost two of five proposals
    because the model quoted a passage that crosses a line end in a wrapped draft with a space
    where the draft has a line break. In `core/draft.py`, a passage matches where each run of
    whitespace in it meets a run of whitespace in the draft; case, quotes, punctuation and every
    other character still match exactly. Places give the draft's own span, whose length may
    differ from the passage's, and a finding shows the draft's text, never the model's. A new
    entry in `design/decisions.md` narrows the 2026-12-21 rule on exact matching. Built before
    piece 4, so the evals measure the rule that ships.
    **Done when:** table tests cover a passage across a line end, across a blank line, with a tab
    or with spaces doubled, with spaces at either end, and a curly quote that is still refused;
    and `dev try-draft examples/draft.md` keeps the two proposals the first run lost.

4. **Draft evals and the default model.** About 40 invented drafts in `evals/drafts/`, split
   into a development set and a held-back set. They include composite clues across sentences,
   clues across chunk boundaries, decoys (public figures, details shared by many) and quoted
   hostile instructions. `dev eval-draft` runs each held-back case three times per model.
   **Done when:** two or more models are compared and one is recorded in `design/decisions.md`
   by digest, licence and settings, having met gates set before the run: at least 70% of flagged
   concerns found, at most one wrong flag per 1,000 words, under a minute per 1,000 words on a
   16 GB laptop. If none passes, stop and bring the gap back.
   **Outcome:** none of four models passed on the held-back drafts, so no default is recorded; see
   "no default model yet" in `design/decisions.md`. Choosing one moved to piece 4b.

4b. **The default model.** Close the gap piece 4 measured, mostly in wrong flags: for example
    ignoring case when matching passages, a different way of asking, or other models. Tune on the
    development drafts only, and write new held-back drafts, because the results on the first ones
    have been seen. Other pieces do not wait for it.
    **Done when:** one model passes every gate on the new held-back drafts and is recorded in
    `design/decisions.md` by digest, licence and settings, and is the command's default.

5. **Report and command line.** `core/report.py` (findings and not-checked items by file, exit
   flags), file type detection by content, non-regular files refused, text and JSON renderers,
   `--draft`, `--model`, `--no-draft-read`, `--json`. Until piece 4b records a default, a
   draft given without `--model` is reported as not checked.
   **Done when:** `CliRunner` tests show exit 2 for an unknown file and a missing model, 1 for a
   finding, 3 for both, and no file created in the working directory.

6. **Worker processes.** Each file read in its own process with a timeout and a memory limit.
   **Done when:** tests with a fake inspector that hangs, crashes or allocates too much each
   give "not checked" and the run carries on.

7. **Images.** `adapters/images.py` (EXIF, GPS, embedded thumbnail, XMP, PNG text) and
   `core/rules.py`, mapping observations to findings through a strict table.
   **Done when:** invented images show GPS, serial numbers, owner names, software and a
   thumbnail found, and an image with none reports nothing.

8. **Office properties.** The shared zip and XML reader with entry and size limits; document
   properties for all three formats; comment authors in Excel and PowerPoint.
   **Done when:** invented files show each field, and a zip bomb and an XML entity attack are
   not checked.

9. **Word revisions.** Tracked changes with authors, deleted text, comments, `people.xml`, hidden
   text; from the document settings, the sources of a mail merge, document variables and the
   numbers of editing sessions (rsids); embedded objects listed as not checked. The template path
   came with piece 8.
   **Done when:** an invented `.docx` shows each item.

10. **PDF metadata.** Document information, XMP with its edit history, annotation authors,
    embedded files listed as not checked.
    **Done when:** tests show each item, and the file's bytes are unchanged after a run.

11. **PDF saved more than once.** Count end-of-file markers in the raw bytes.
    **Done when:** files saved once and twice with pikepdf and with one other tool are told
    apart. If they cannot be, drop the check and record why.

12. **C2PA.** `adapters/c2pa.py` with fetching off; signer, identity assertions, actions,
    ingredients, location, reported as claims; a remote-only manifest gives not checked.
    **Done when:** tests on the C2PA project's sample files show a manifest found and one absent,
    and assert the settings.

13. **Printer dots (one session at most).** `adapters/deda.py` runs `deda_parse_print` on
    `--scan` files in a temporary folder with a timeout.
    **Done when:** a fake `deda_parse_print` shows both outcomes, and a manual run on a scan made
    for the purpose is in the pull request. If DEDA does not run on current Python, ship the
    "not checked" path and say so in the README.

## Edge cases and risks

- A detail split across two chunks may be missed; chunks overlap by a paragraph.
- Quoted hostile text can hide a detail or spoil a chunk; it cannot act, and a spoiled chunk is
  not checked.
- Passages are matched exactly apart from whitespace (piece 3b), so a model that changes a
  letter, quote or dash loses the proposal; the evals count how often.
- Library error messages may quote file content, so errors name the file and the check only.

## How we know it works

`uv run --locked dev check` in CI, the evals in piece 4, and the command run on `examples/`.

## Current state

| Piece                         | State     | PR  |
| ----------------------------- | --------- | --- |
| 1. Tooling                    | done      | #2  |
| 2. Draft proposals in core    | done      | #3  |
| 3. Ollama adapter             | done      | #4  |
| 3b. Whitespace in passages    | done      | #5  |
| 4. Draft evals                | done      | #6  |
| 4b. The default model         | planned   |     |
| 5. Report and command line    | done      | #8  |
| 6. Worker processes           | done      | #9  |
| 7. Images                     | done      | #10 |
| 8. Office properties          | in review | #13 |
| 9. Word revisions             | planned   |     |
| 10. PDF metadata              | planned   |     |
| 11. PDF saved more than once  | planned   |     |
| 12. C2PA                      | planned   |     |
| 13. Printer dots              | planned   |     |
