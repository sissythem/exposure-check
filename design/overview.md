# exposure-check overview

What exposure-check is, why it exists, how its parts fit, and where it stands. Read this before
any other doc. Decisions and their reasons are in `design/decisions.md`; the first build is
planned in `plans/2026-12-20-first-slice.md`.

## What it is

exposure-check is a command-line tool a journalist runs before publishing. It reads the files
that will go out with a story (photos, scans, PDFs, Word, Excel and PowerPoint files) and the
draft of the story itself, and lists every detail it finds that could help someone identify a
source. Everything runs on the journalist's machine: exposure-check itself connects to nothing
except a model server on the same machine.

```sh
exposure-check photo.jpg memo.pdf --scan leaked-page.png --draft story.md
```

It has two kinds of check:

- **File checks** are plain code. They report metadata that names a person, a device or a
  place: camera serial numbers and GPS positions in photos, author names in Word's tracked
  changes and comments, the author and producer of a PDF, C2PA content credentials, and printer
  tracking dots in a scanned printout.
- **The draft read** uses a language model running locally to find details in the text that
  narrow a source down to a few people, such as "the only woman on the finance team" or "who
  joined in March". Rules cannot see this kind of detail; a model can suggest it, and code
  checks what the model says.

exposure-check reports; it does not change any file. The journalist decides what to remove, and
the tool's job is to make sure they know what is there.

## Why

Tools that protect journalists mostly face inwards. Dangerzone turns documents a source sends in
into safe PDFs. mat2 and ExifTool strip metadata from a file when someone thinks to run them, and
mat2's own documentation says it does not deal with a file's content or with watermarks. DEDA,
from TU Dresden, reads and removes printer tracking dots from scans. x-ray, from Free Law Project,
finds redactions that only draw a box over text in a PDF.

Nothing we found checks the files and the text that are about to be published together, and
reports what in them could expose a source. The risks are real:

- A colour laser printer's tracking dots were visible in a published scan of a leaked NSA report
  in 2017, and were widely reported as one of the ways its source was traced.
- A Word file keeps the name of everyone who tracked a change or left a comment, and the deleted
  text itself, until the changes are accepted or rejected and the comments removed.
- C2PA content credentials attach signed provenance to photos and video. A Witness study, cited
  in Princeton's Center for Information Technology Policy report on newsroom authentication tools
  (Nieman Lab, July 2026), warns that they can identify the journalists and sources behind them.
- Detectors of personal data look for names, numbers and addresses. An article names people on
  purpose, and the detail that gives a source away is usually not personal data on its own: a
  team, a date and a gender together can point at one person.

What is new here is the combination: one check over everything that will be published, a report
rather than silent cleaning, and a local model reading the draft for details that narrow down a
source, with code deciding what to believe.

## Threat model

**Whom it protects:** confidential sources, and the journalist who must keep their identity.

**From whom:** anyone who reads the published story and its files and wants to find the source,
such as the source's employer, a state agency or a party to a lawsuit. They can download every
published file, read all of its metadata with ExifTool, examine a scan for printer dots, and
match details in the text against the few people who could have known them.

**What it checks** (the coverage table in the README, once built, lists every field):

- Metadata in published images (EXIF, GPS, XMP, PNG text chunks and embedded thumbnails), PDFs
  (document information, XMP, annotation authors, whether files are embedded, and whether the
  file was saved more than once) and Office files (document properties and comment authors in
  all three formats; tracked changes, deleted text, hidden text and the template path in Word).
- C2PA manifests, including identity assertions, actions and ingredients.
- Printer tracking dots in the images the journalist marks as scans (`--scan`), through DEDA.
- Details in the draft that narrow down who the source could be.

**What it cannot catch:**

- **The content of a document.** If a leaked memo was sent to five people in five slightly
  different versions (a canary trap), publishing its wording identifies the copy. No metadata
  check sees that.
- **Evidence outside the files.** The source's employer may know who opened, printed or
  forwarded the document. Nothing in a published file shows that, and nothing here can help.
- **Pixel-level forensics**, such as matching a photo to the sensor that took it, and text inside
  an image, such as a user name visible in a screenshot. The draft read sees text only.
- **Everything the model misses.** The draft read is advisory. A small local model will miss
  some details and flag others wrongly, and text quoted from a hostile document could try to
  steer it. A run with no findings is not a clearance; the report says so every time.
- **Clues spread across files**, such as a photo's date and a detail in the draft that only
  together point at one person. Each file and the draft are checked on their own.
- **Files inside files.** An embedded file in a PDF or an object in an Office file is listed as
  not checked, not opened.
- **What happens after the check.** A content management system may re-encode, resize or add its
  own metadata. The check covers the files the journalist gives it.

**The tool's own risks.** It reads the most sensitive material a newsroom has, so it must not
become a leak or a way in:

- **The model server is trusted, not proven.** exposure-check connects only to a literal
  loopback address, ignores proxy settings from the environment, follows no redirects, refuses a
  model whose name marks it as a cloud model (`:cloud`, or a tag ending in `-cloud`), and sends
  no draft until the server says the model is local (no `remote_host` or `remote_model` in
  `/api/show`). That
  proves where the draft goes first, not what the server does next: a misconfigured or
  compromised Ollama could still forward it. The README says so and shows how to turn Ollama's
  cloud features off.
- **No output files.** The exposure-check process never opens a file for writing and never
  changes an input. Findings go to standard output only. DEDA, which runs as its own program,
  works in a temporary folder that is removed afterwards. Ollama keeps its own logs, outside our
  control.
- **The report is itself sensitive.** It shows the values it found (names, positions, deleted
  text) because the journalist needs them to decide. It stays in terminal scrollback, and in any
  file the journalist redirects it to.
- **Hostile files.** Someone who expects a journalist to check a file could craft it to attack a
  parser (Pillow, qpdf, the C2PA library). Links, pipes and other non-regular files are refused.
  Each file but the draft, which is plain text, is read in its own worker process, which is stopped
  after 60 seconds. On Linux and macOS the worker also leaves no core dump of its own, is killed
  together with the processes it started, and may use 2 GiB of memory at most. That limit is for
  each process, so a worker that starts others can use more in all. On macOS it comes on top of
  what a new process reserves, and holds from macOS 12 on. Windows has none of these three: only
  the timeout protects the computer there. All this limits the damage from a file that hangs,
  crashes or exhausts memory. It is not a sandbox against an exploit in native code: code that
  takes over a worker can do whatever the user can. Running the tool inside a disposable container
  is the stronger option, and a later step.
- **No values in logs or errors.** Logs and errors name the file and the check, never the value
  or a library's message, which may quote file content.
- **Few dependencies, locked by hash**, because each one runs with access to these files. Model
  weights count as dependencies too: the chosen default is recorded by digest, with its licence.

## How the parts fit

```mermaid
flowchart LR
  CLI[Command line] --> W[Worker process per file]
  W --> D[Detect file type by content]
  D --> I1[Image inspector: our own walk, Pillow, defusedxml]
  D --> I2[Office inspector: our own walk, zlib, defusedxml]
  D --> I3[PDF inspector: pikepdf]
  D --> I4[C2PA inspector: c2pa-python, offline]
  CLI --> I5[Printer dots: DEDA, its own program]
  CLI --> DR[Draft reader]
  DR --> M[Local model server: Ollama on loopback]
  I1 & I2 & I3 & I4 & I5 --> O[Observations]
  DR --> P[Proposals from the model]
  O --> C[Core rules]
  P --> C
  C --> R[Report and exit code]
```

- **The worker process** gets an open file: the main process opens it and does not tell the worker
  its path. The worker returns its result as JSON, which the core parses strictly, because a
  hostile file may have taken the worker over. A worker that hangs, crashes, runs out of memory or
  gives an unusable result leaves its file not checked, with the reason, and the next file is read.
- **Inspectors** read one kind of file and return observations: plain facts such as "XMP field
  `dc:creator` is set" with its value and where it was found. They decide nothing. They also say what
  they saw and did not read. The image inspector finds every block of metadata itself, because an
  image library leaves out what it does not need to show the picture. The Office inspector walks the
  ZIP itself for the same reason. It goes through every part and asks a table in the core whether the
  part is read, is content of the document, or is listed as not checked.
- **The draft reader** splits the draft at paragraphs into chunks that fit the model's context,
  each overlapping the one before by a paragraph (or a line, or a sentence, where paragraphs are
  long). It sends each one wrapped in `<draft>` tags with
  a short prompt, and asks for output that matches a JSON schema: for each concern, one or more
  exact passages from the draft (a team, a date and a gender may sit in three sentences) and a
  category. The number and length of proposals are capped. The model has no tools, so injected
  text cannot act; it can still hide a detail or spoil a chunk, which is why a failed chunk counts
  as not checked. A draft that could not be sent at all (an empty draft, no server, a missing,
  cloud or remote model) is reported as not checked, never as a draft with nothing found.
- **The core** is plain Python over data, with no I/O. Its rules turn observations into findings
  with a strict table: each field has one of our categories or is known to be harmless, and any
  other is reported as unknown and not checked. The core also checks each model proposal before
  showing it. What code can check, it decides: every passage must appear in the draft exactly,
  except that any run of whitespace matches any other (code finds where, and shows the draft's own
  text), and the category must be in a fixed table. What code cannot check is whether the passage
  really narrows down a source; that stays the model's suggestion, so every draft finding has the
  same advisory level and is shown with the category's own description, written by us, not the
  model's wording. Proposals that fail a check are counted in the report by reason, never dropped
  quietly. Nothing the tool prints calls a file or draft safe.
- **The report** lists findings by file, then anything that could not be checked and why. The exit
  code adds up: 1 when something was found, 2 when anything could not be checked, so 3 means both
  and 0 means nothing was found and no part we noticed was left unchecked. A run that breaks exits
  2, never 1. A file the tool cannot read is never reported as clean.

## The local model

The draft read talks to [Ollama](https://ollama.com) over its HTTP API on a loopback address,
using its structured outputs: the request's `format` field carries the JSON schema. Ollama is the
easiest local runtime for a journalist to install on macOS, Windows or Linux, and it runs the
open-weight models we want to compare. The reasons, and the alternatives, are in
`design/decisions.md`.

Ollama can also run cloud models, which send the prompt to ollama.com. exposure-check guards
against that in code: it refuses a server address that is not loopback and a model whose name
marks it as a cloud model, and asks the server about the model (`/api/show`) and refuses one that
reports a remote host. These checks read names and what the server says, so the server remains a
trust assumption. The README also tells users how to turn Ollama's cloud features off.

Which model is the default is decided by measurement, not taste: the first slice builds a small
set of invented drafts with the details a careful editor would flag, keeps part of it back from
prompt writing, and compares candidate models on the held-back part against thresholds set
before the run.

## Known gaps

- **The draft read is a second pair of eyes, not a guarantee.** It will miss things, and the
  report says a clean run is not a clearance. No model has yet passed the gates set for a default:
  on invented drafts the best missed about a third of the concerns, and two in five of its flags
  were wrong (`design/decisions.md`, "no default model yet").
- **Two runs on the same draft may differ,** even at temperature 0. With qwen3:4b, a finding or a
  passage came and went between runs, partly depending on whether Ollama had just loaded the model
  (`design/decisions.md`, "a repeated read can differ, even at temperature 0").
- **Some metadata in images is named, not read:** camera maker notes, IPTC and other Photoshop data,
  colour profiles, XMP that is split, has a document type or is too large, and fields that are not
  in our table. The report lists each as not checked.
- **Some data in images is not noticed,** and an image with it can still exit with code 0:
  - in a TIFF file, data that nothing in the file points to, and metadata inside picture data that
    is compressed in another way than JPEG, such as WebP or JPEG 2000;
  - in EXIF, up to four stray bytes in a row, and the unused bytes of a tag with a short value. If
    the EXIF also has maker notes or is damaged, other data that no field points to is not named,
    though the file is then listed as not checked anyway;
  - a number that means something in a field for a setting, such as a telephone number as a rating;
  - text written into a table about the pixels that still has a size or shape the format allows, such
    as a palette or a histogram;
  - an address in XMP that is declared and then not used;
  - anything hidden in the pixels or in their compressed data.
- **Some parts of Office files are named, not read:** the parts that the README lists. The report
  lists each as not checked. Of the workbook, its sheets and the presentation only a few fields are
  read. Any other part we call content is not unpacked, so its text, its checksum and anything after
  its compressed data go unread.
- **Some text in Word files is reported though the page shows it.** Word cancels the setting for
  hidden text when two of the styles that apply have it, and we do not
  (`design/decisions.md`, 2026-12-28).
- **Some data in Office files is not noticed,** and a file with it can still exit with code 0:
  - hidden rows, columns, cells and names in Excel, slides or sheets that a relationship leads to and
    that the presentation or workbook does not list, and text in the colour of its background;
  - shapes that are hidden in the Selection Pane, in all three formats;
  - headers and footers, the prompts of data validation, what a filter was set to, and the names that
    macros use for the workbook and its sheets, in Excel;
  - the address behind a web link, the place in the page it leads to, and the tip it shows, unless it
    has an e-mail address or a user name in it or is in SharePoint or OneDrive. The reader sees only
    the text of the link. The title of an old kind of shape in Word is such a tip;
  - in PowerPoint, the tips of the links on slides, also with an e-mail address in them: of a slide
    only its first element is read;
  - the names of themes and layouts, which can name an organisation;
  - text in content where no program would put it, such as an attribute of a sheet that Excel ignores;
  - the name of a picture, shape, chart or control, and the alternative text of a picture, shape or
    chart, which can hold the path of the picture's file. A file with a picture is listed as not
    checked, but the report does not name this;
  - in Word, text that is on the page but hard to see: in the colour of its background, very small,
    behind a picture, or under a heading that is folded in;
  - in Word, a header, footer or note that no page uses, such as the header for a first page that has
    none, and a text box that differs between the copy for new programs and the one for old ones. The
    changes, deleted text and hidden text in them are reported, and the rest of their text is not;
  - in Word, the names of styles, lists and fonts, the text that a list puts in front of its items,
    the full date behind a date control, the name of the gallery a control offers, and a font's name
    for a symbol. In deleted or hidden text a symbol is shown as a blank;
  - in Word, the random numbers of paragraphs, comments, lists, controls and building blocks, the
    languages set for Asian and right-to-left text, and the languages of text in drawings;
  - in Word, text that a paragraph's style hides when the file gives the style after the text, where no
    program puts it;
  - in Word, an element or attribute that is new in a namespace we know. One in the settings, or in
    the lists that go with comments, is named;
  - in Word, a bookmark that a person gave a name just like those that programs give, such as `_Ref85`
    or an underscore and six consonants;
  - in Word, a few letters among the signs that may not start a line: the small ones of Japanese,
    which Word lists there itself;
  - in Word, a part whose type and relationship say it is one kind of text and whose content is
    another. It is read as what its first element says, and the difference is not reported;
  - the ZIP's own numbers: the system it was made on, file permissions, versions, and the flags that
    say how it was compressed;
  - a number that means something in a field for a count, and in XML the prefixes and an address that
    is declared and then not used.
- **No image or audio understanding.** Faces, reflections, landmarks, screen contents and voices
  are not checked.
- **Printer dots need a good scan, DEDA, and the journalist to say which images are scans.**
  DEDA's authors ask for lossless scans at 300 dots per inch; a compressed, resized image may hide
  dots that are still there. Without DEDA installed, files passed with `--scan` are not checked
  for dots. Scanned pages inside a PDF are not checked in the first slice.
- **C2PA identity is read, not verified.** With remote fetching and certificate status checks
  off, a signer or identity assertion is reported as what the file claims. A manifest that is
  only referenced remotely is not fetched, so the file counts as not checked.
- **The model server is a trust assumption** (see the threat model).
- **Bad redactions in PDFs** (a black box drawn over text that is still there) are not checked in
  the first slice. x-ray does this, but it depends on PyMuPDF, which is licensed under the AGPL;
  it could run as a separate process later.
- **Formats.** The first slice covers JPEG, PNG, TIFF, WebP, PDF and the Office Open XML formats.
  HEIC photos, video, audio, OpenDocument files, and Office files with a password or in the older
  format are reported as not checked.
- **No cleaning.** The tool reports; mat2 or the authoring software removes.

## Where it goes next

1. The first slice: the file checks above, the draft read, and the report
   (`plans/2026-12-20-first-slice.md`).
2. Bad redactions in PDFs, with x-ray in a separate process.
3. HEIC, video and OpenDocument formats.
4. A local vision model to describe what an image shows that could place it (a street sign, a
   badge, a screen).
5. A newsroom mode: a check run by the publishing system before a story goes live.

## Where we are

The first slice is being built. The command reads the metadata of JPEG, PNG, TIFF and WebP images
(piece 7): `adapters/images.py` and the modules it uses find and decode it, and `core/rules.py` says
what each field gives away. The command also reads a draft with the model named by `--model` and
prints the report as text or JSON (piece 5, `core/report.py` and `render.py`). Behind it, the Ollama
adapter (piece 3, `adapters/ollama.py`) splits the draft into chunks and sends each to the model,
and the core checks what the model proposes against the draft (piece 2, `core/draft.py`).

The command opens each file safely (`adapters/files.py`) and hands it to a worker process with limits
(piece 6, `adapters/supervisor.py` and `adapters/worker.py`). The worker tells the file's type from
its first bytes, or from what is in the ZIP, and runs the inspector for that type. Images and Office
files have one so far: the report lists any other file as not checked. The other inspectors come in
later pieces.

The Office inspector (piece 8, `adapters/office.py`) reads document properties, comments, links out
of the file, and a few fields of the workbook, its sheets and the presentation.
`zip_reader.py` accounts for every byte of the ZIP, `office_package.py` follows the relationships
between its parts, `core/office_parts.py` says what each part is, `core/office_names.py` which names
programs give to parts, and `core/office_fields.py` what each field gives away.

The parts of a Word file (piece 9) are read together, by `adapters/word_parts.py`: the styles first,
as they say which text is hidden, then comments, their authors and the settings, then headers, notes
and the like, the document, and the building blocks last. `word_text.py` reads the text,
`word_style_reader.py` the styles, `word_layout.py` puts together what was deleted or hidden, and
`word_codes.py` the codes behind fields.

What a worker answers has a limit of 1 MiB. For an Office file, `core/shares.py` divides it among the
fields, so that thousands of deletions cannot push out one name or one hidden sentence. The report
then says that there is more than this version reads. In the core, `word_fields.py` and
`word_settings.py` say what each field gives away, `field_codes.py` and `links.py` judge codes and
addresses, and `word_names.py` knows the names that programs give by themselves.

`dev eval-draft` (piece 4) scores the draft read on the invented drafts in `evals/` against gates
set before any held-back run. None of the four small models tried passes: the best finds 68% of the
concerns and gives about five wrong flags per 1,000 words, so there is no default model yet. The
plan's Current state table shows each piece.
