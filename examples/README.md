# Examples

Each part of exposure-check adds an invented example here, with the one command that shows its
output. Every person, place and device in these files is made up.

## The command's help

```sh
uv run --locked exposure-check --help
```

This is all the command does so far. Run without arguments, it prints the same help and exits
with code 2, because nothing was checked.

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
