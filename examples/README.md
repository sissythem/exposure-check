# Examples

Each part of exposure-check adds an invented example here, with the one command that shows its
output. Every person, place and device in these files is made up.

## The metadata of an image

```sh
uv run --locked exposure-check examples/photo.jpg
```

`photo.jpg` is a drawing with the metadata a camera would write, all of it invented. This needs no
model. It exits with code 1, because something was found and nothing was listed as not
checked:

```text
examples/photo.jpg (JPEG image)
  Found: Gives a position on the map.
    GPS position: 56.25, 3.5
  Found: Names or describes a person or an organisation.
    EXIF CameraOwnerName: "Zebedee Quorn"
  Found: Gives a serial number, which is the same in every photo from that camera or lens.
    EXIF BodySerialNumber: "INV-0001"
  Found: Names a device, such as a camera, a lens, a phone or a computer.
    EXIF Make: "Inventar"
    EXIF Model: "Quornflex 3"
  Found: Names the software that made or changed the file.
    EXIF Software: "Inventoshop 4.1"
  Found: Gives a date, a time or a time zone.
    EXIF DateTime: "2026:12:24 10:15:00"
    EXIF DateTimeOriginal: "2026:12:24 09:41:07"
  Found: Holds another picture, which can show the image or page as it was before it was cropped, blurred or edited.
    Thumbnail in EXIF: 40 by 30 pixels

A run with no findings is not a clearance: these files and this text may still expose a source.
```

A photo straight from a camera usually exits with code 3. It also has parts this version cannot
read, such as the camera maker's own notes, and the report lists each of them as not checked.

`uv run --locked python tests/adapters/image_files.py examples/photo.jpg` makes the picture again.

## The properties and comments of an Excel file

```sh
uv run --locked exposure-check examples/memo.xlsx
```

`memo.xlsx` is a small workbook of invented costs, with what Excel leaves in one. It has one comment
of the old kind and one threaded comment, and a hidden sheet. It exits with code 3, because something
was found and the hidden sheet was not checked:

```text
examples/memo.xlsx (Excel file)
  Found: Names or describes a person or an organisation.
    Workbook x:fileSharing@userName: "Zebedee Quorn"
    Comment x:author: "Zebedee Quorn"
    Comment tc:person@displayName: "Zebedee Quorn"
    Property dc:creator: "Zebedee Quorn"
    Property cp:lastModifiedBy: "Mabel Tansy"
    Property ep:Company: "Quornshire Bridges Office"
  Found: Gives a way to reach someone, such as an address, a telephone number or a website.
    Comment tc:person@userId: "zebedee@quornshire.example"
  Found: Names the software that made or changed the file.
    Property ep:Application: "Microsoft Excel"
    Property ep:AppVersion: "16.0300"
  Found: Gives a date, a time or a time zone.
    Comment tc:threadedComment@dT: "2026-12-24T09:41:07.12"
    Property dcterms:created: "2026-12-21T16:05:00Z"
  Found: Gives an identifier that can link this file to a person, to other copies of it or to the file it was made from.
    Comment tc:threadedComment@personId: "{0A0A0A0A-1B1B-4C4C-8D8D-0123456789AB}"
    Comment tc:person@id: "{0A0A0A0A-1B1B-4C4C-8D8D-0123456789AB}"
  Found: Gives the name or folder of a file, which can hold a person's or a project's name.
    Workbook x15ac:absPath@url: "C:\\Users\\zquorn\\Bridge inquiry\\"
  Found: Holds text that a person or a program added.
    Comment x:rFont@val: "Tahoma"
    Comment x:text: "Zebedee Quorn:\nAsk Mabel in Quornshire."
    Comment tc:text: "Leave this row out."
    Property dc:title: "Bridge costs"
    Custom property "Case number": "QB-0001"
  Not checked: it has hidden sheets or slides. Unhide them to see what they show.

A run with no findings is not a clearance: these files and this text may still expose a source.
```

`uv run --locked python tests/adapters/office_files.py examples/memo.xlsx` makes the workbook again.

## The tracked changes and hidden text of a Word file

```sh
uv run --locked exposure-check examples/minutes.docx
```

`minutes.docx` is the invented minutes of a meeting, with what Word leaves in such a file. It has a
tracked insertion, a deletion and a moved passage, a comment, and text that is hidden by itself and by
a style. It also has the source of a mail merge, a document variable, Greek text, a link into
SharePoint, and the numbers Word gives to each time a file was edited, on the line `w:rsid`. It exits
with code 3, because something was found and the workbook inside it was not opened:

```text
examples/minutes.docx (Word file)
  Found: Names or describes a person or an organisation.
    Property dc:creator: "Zebedee Quorn"
    Comment w:comment@author: "Mabel Tansy"
    Comment w:comment@initials: "MT"
    Comment w15:person@author: "Mabel Tansy"
    Document w:ins@author: "Zebedee Quorn"
    Document w:moveFromRangeStart@author: "Mabel Tansy"
  Found: Gives a way to reach someone, such as an address, a telephone number or a website.
    Comment w15:presenceInfo@userId: "S::mabel@quornshire.example::85"
  Found: Names the software that made or changed the file.
    Property ep:Application: "Microsoft Office Word"
  Found: Gives a date, a time or a time zone.
    Comment w:comment@date: "2026-12-22T09:12:00Z"
    Document w:ins@date: "2026-12-21T16:05:00Z"
    Document w:moveFromRangeStart@date: "2026-12-22T09:12:00Z"
    Document w16du:dateUtc: "2026-12-22T07:12:00Z"
  Found: Gives the language that text is marked with, which usually follows the keyboard it was typed on.
    Document w:lang@val: "en-GB"
    Document w:lang@val: "el-GR"
  Found: Gives an identifier that can link this file to a person, to other copies of it or to the file it was made from.
    Setting w14:docId@val: "1B6E2F30"
    Document w:rsid: "005A2E91, 00B41C07"
  Found: Holds text that was deleted or moved in a tracked change and is still in the file.
    Document w:delText: "cancelled after Ida Fennel asked about the bolts"
    Document w:moveFrom: "The report is due in January."
  Found: Holds text that the page does not show.
    Document w:vanish: "Call Ida at home."
    Document w:vanish: "Source: the night shift."
  Found: Gives the name or folder of a file, which can hold a person's or a project's name.
    Link hyperlink: "https://quornshire-my.sharepoint.com/personal/zquorn/minutes.docx"
    Setting w:connectString@val: "Data Source=C:\\Users\\zquorn\\Bridge inquiry\\contacts.xlsx"
    Setting w:query@val: "SELECT * FROM `Engineers$`"
  Found: Holds text that a person or a program added.
    Comment w:comment: "Do not name the engineer who told us."
    Setting w:docVar@name: "CaseNumber"
    Setting w:docVar@val: "QB-0001"
    Document w:instrText: "DOCVARIABLE CaseNumber"
  Not checked: it holds other files, such as documents or fonts, which were not opened.

A run with no findings is not a clearance: these files and this text may still expose a source.
```

A name such as `w:ins@author` is that of the field in the file: here the author of an insertion. Each
author and each time of the tracked changes is shown once, with the first change that has it: Zebedee
Quorn also made the deletion. Inserted text is not repeated, because the page shows it.

`uv run --locked python tests/adapters/word_files.py examples/minutes.docx` makes the document again.

## The report

```sh
uv run --locked exposure-check examples/draft-proposals.json --draft examples/draft.md --no-draft-read
```

This needs no model server. It prints the report and exits with code 2, because nothing was checked:

```text
examples/draft-proposals.json
  Not checked: the start of the file does not match any type this tool knows.

Draft: examples/draft.md
  Not checked: the draft read was turned off with --no-draft-read.

The draft read is advisory: the model misses some details and flags others wrongly.
A run with no findings is not a clearance: these files and this text may still expose a source.
```

With [Ollama](https://ollama.com) running and a model pulled, this reads the invented draft:

```sh
uv run --locked exposure-check --draft examples/draft.md --model qwen3:4b
```

Each `Found:` line is our description of a kind of detail, with the draft's own words and the lines
they are on. Suggestions that failed our checks are counted by reason. What is found depends on the
model.

### The report as JSON

Add `--json` to any of these commands. The fields are:

- `schema_version`: 1. It goes up when a field is removed, renamed or changes meaning.
- `files`: for each file its `path`, its `type` (or null when it is not known), its `findings` and
  `not_checked`, a list of `reason` and `message`. The reason `unknown_fields` is also given for a
  known field whose value was not what it is for. It has `total_fields` and the first ten `fields`,
  each with its `kind` and its name as `field`.
- `findings` of a file: left out when nothing was found and the file was not inspected or is
  damaged. An empty list means that nothing was found in what was checked. Each finding has a
  `category`, its `description`, `total_fields` and up to twenty `fields`, or up to 100 that name or
  describe a person or an organisation. Where there are more, a value that is not shown yet goes
  before one that repeats, and the order is that of the file. A field has its `kind`
  (such as `exif`), its name as `field`, its `value`, the `form` of the value and its `full_length`:
  - `text`: up to 300 characters, and `full_length` counts all of them;
  - `numbers`: numbers separated by commas, such as a position;
  - `pixels`: a width and a height, such as `40x30`;
  - `bytes`: data that is not text. `value` is null and `full_length` counts the bytes, or
    is 0 for a picture whose size is not known.
- `draft`: null when no draft was given. Otherwise its `path`, whether it was `sent` to the
  model, and `not_checked`. Only a draft that was sent has the other fields: `part_count`,
  `findings` and `suggestions_not_kept`. In `not_checked`, each item then names its `part`,
  counted from 1.
- `findings` of the draft: left out when nothing was found and no part was checked in full. An
  empty list means that nothing was found in what was checked. Each finding has a `category`, its
  `description` and its `passages`. A passage has its `text`, the `line` of each of its first ten
  `places`, and `total_places`.
- `notes`: the sentences that end the text report.

## The check of the model's proposals about a draft

```sh
uv run --locked dev check-proposals examples/draft.md examples/draft-proposals.json
```

`draft.md` is an invented news story. `draft-proposals.json` is what a model might propose about
it: each proposal names one of our categories and quotes one or more passages from the draft.
The command keeps a proposal only if its category is in our table and every passage appears in
the draft exactly (a run of whitespace may match any other), and shows each kept one with our
description of its category and every place its passages appear. Here proposals 0 to 3 are kept, and "board meeting" is found in two places.
Proposal 4 quotes words that are not in the draft, proposal 5 names a category we do not have,
and proposal 6 uses a curly quote where the draft has a straight one, so all three are model
errors. Errors show the proposal's number and the reason, never its text.

No model is involved: the proposals file is written by hand, in the shape a model is asked for.
`dev` is the tool for working on the project and is not shipped.

## The draft read by a local model

```sh
uv run --locked dev try-draft examples/draft.md
```

This sends the same invented draft to a model in Ollama on this machine, through the adapter the
tool will use, and prints what the model proposed that survived the checks: each kept finding
with our description of its category and every place its passages appear, the proposals that were
not kept and why, and any chunk that could not be checked and why. It never prints the model's
own wording and never calls the draft safe. It exits 1 when something was found, 2 when anything
was not checked, and 3 for both.

It needs [Ollama](https://ollama.com) running on 127.0.0.1:11434 with the model pulled
(`ollama pull qwen3:4b`). qwen3:4b is only the model this example is tried with: no model has passed
the gates for a default yet (`design/decisions.md`). `--model NAME` tries another. What it finds
depends on the model, so no output is shown here. `draft.md` is wrapped at a fixed width,
and a model tends to quote a passage that crosses a line end with a space where the draft has a
line break. Such a passage still matches, and the finding shows the draft's own text.

Without a server it prints only that the draft was not checked, because the model server could not
be reached, and exits 2.
