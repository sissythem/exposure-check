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
the draft exactly, and shows each kept one with our description of its category and every place
its passages appear. Here proposals 0 to 3 are kept, and "board meeting" is found in two places.
Proposal 4 quotes words that are not in the draft, proposal 5 names a category we do not have,
and proposal 6 uses a curly quote where the draft has a straight one, so all three are model
errors. Errors show the proposal's number and the reason, never its text.

No model is involved yet: the proposals file is written by hand. `dev` is the tool for working
on the project and is not shipped.
