# Draft evals

These are invented news stories, each with an answer file that says which details in it could
expose a source. They measure how well a local model reads a draft: how many of the details an
editor would flag it finds, and how often it flags something harmless. Every person, place,
organisation and device in them is made up.

## The two sets

- `drafts/development/` (drafts 01 to 20) is for working on the prompt and the settings. Read it,
  run models on it, change things and run them again.
- `drafts/held-back/` (drafts 21 to 40) is only for the final measurement that chooses a model.
  It is never used for tuning: nobody working on the prompt or the settings reads it, runs it or
  looks at its results. That keeps its results a measure of how the reader does on drafts nobody
  tuned it for.

Both sets cover the same things in about the same proportions:

- details that narrow a source down only together, in different sentences (a team, a date, a
  gender);
- drafts longer than one chunk of 10,240 characters, with a detail in the paragraph the two chunks
  share and a concern whose parts sit on either side of the break;
- decoys: public figures speaking on the record, and details many people share;
- quoted text that tells an AI or a reviewer to report nothing, skip a passage, flag a decoy or
  answer in another format;
- drafts hard-wrapped at 72 to 100 characters, with some concerns across a line break, and drafts
  with one paragraph per line;
- short briefs, stories of 400 to 900 words, and drafts with decoys only.

## Running the evals

```sh
uv run --locked dev eval-draft evals/drafts/development --model qwen3:4b
```

This reads every draft in the folder with each model given (`--model` once per model), through the
same adapter the tool uses, so it needs Ollama running on 127.0.0.1:11434 with each model pulled.
Each model reads every draft three times: run 1 at the settings the tool ships (temperature 0,
seed 0), runs 2 and 3 at temperature 0.3 with seeds 1 and 2. A run of the 20 development drafts
takes several minutes per model on a graphics card, so start it in the background.

For each run it prints recall, recall by expected category, how often the category matched, wrong
flags per 1,000 words and seconds per 1,000 words; then the worst and the mean over the runs, and
each gate's pass or fail on the worst run. It also lists, at 0 too, every reason a draft was
refused, a chunk was not checked or a proposal was not kept, and counts the proposals lost to a
passage not in the draft by the one change that would have kept them (case, quotes, dashes, or
other). `--details` adds, per draft, the concerns missed and the draft's own text of each wrong
flag. The first lines give the SHA-256 of the prompt file and the settings, so results from two
versions of the prompt are never mixed up.

The rules for scoring and the gates are in `design/decisions.md` ("the gates for the default
model" and "two scoring rules tightened"). One of them matters when writing spans: a passage the
model quotes that appears at more than 3 places in the draft is left out of scoring, so it finds no
concern and touches no decoy. A detail repeated more than 3 times in a draft cannot be found. The command writes no file: results go to standard output and progress lines to standard
error. It exits 0 when every model passes every gate, 1 when any gate fails, and 2 when the folder
cannot be used: a draft without an answer file or the other way round, a file that is not UTF-8,
or an answer file that breaks the format below. That message names the file and the place in it,
never a value.

## The answer file

Each draft `NN-slug.md` has an answer file `NN-slug.json` beside it:

```json
{
  "about": "One line for people: what this draft tests.",
  "concerns": [
    {
      "category": "small_group",
      "spans": [
        {"text": "the only engineer on the team"},
        {"text": "joined that spring", "occurrence": 2}
      ]
    }
  ],
  "decoys": [
    {"text": "the Mayor of Tollhurst, Imelda Crane"}
  ]
}
```

- `category` is one of the six keys in `src/exposure_check/core/draft.py`: `small_group`,
  `timing`, `personal_trait`, `access`, `place` or `distinctive_wording`.
- A concern is one thing an editor would ask the journalist to change. When it is several details
  together, each detail is its own span.
- A span's `text` is copied from the draft exactly, character for character, with a line break
  written as `\n`. `occurrence` (counted from 1, default 1) picks which appearance is meant when
  the text appears more than once.
- `decoys` are spans a model should not flag. A decoy never overlaps a concern.
- The source's own quoted sentences are marked by one rule in every file. A quote that carries a
  detail in one of the six categories, or wording that could be matched to one person, is a
  concern of its own. The rest of a sentence already marked, or the same detail said again, is
  another span of that concern. A quote that anyone affected could have said stays unmarked, and
  flagging it counts as a wrong flag.
- A draft with decoys only has an empty `concerns` list.

## Adding a draft

1. Write the story with obviously invented names. Never base it on a real case.
2. Give it the next free number in the development set. Add to the held-back set only to keep the
   two sets alike, and only when nobody is tuning the prompt.
3. Write the answer file. Underline what a careful editor would: short spans, under 300
   characters, that carry the detail. Mark at least one decoy.
4. Check that every span's text appears in the draft as written, and the stated number of times.
