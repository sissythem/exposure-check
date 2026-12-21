"""Split a draft into chunks that fit the model's context.

Each chunk is an exact slice of the draft, `draft[start:end]`, so a place in a
chunk is a place in the draft at `start` plus its offset, and no character is
changed: passages must match the draft exactly.

The draft is split at blank-line paragraph breaks. Each chunk after the first
starts with the last paragraph of the one before it, so a detail that spans a
break between chunks is still seen whole once. A paragraph longer than a chunk
is cut at line ends, then sentence ends, and only then at the size limit.
"""

import re
from dataclasses import dataclass
from typing import Final

# The context we ask the model server for, in tokens (`options.num_ctx`).
# A 4-billion-parameter model at 8,192 tokens needs about 1.2 GB for its
# cache on top of 2.5 GB of weights, which fits a 6 GB graphics card.
NUM_CTX: Final = 8192
# The most tokens the reply may take (`options.num_predict`). A full reply at
# every cap would be longer, but 20 proposals of a sentence or two each fit
# easily. A reply that reaches this limit is cut short and its chunk counts
# as not checked.
REPLY_TOKENS: Final = 2048
# The prompt around the draft: instructions, the six categories and the tags.
# About 700 tokens today (2,700 characters); 1,024 leaves room to grow.
PROMPT_TOKENS: Final = 1024
# English runs at about 4 characters a token, but names, numbers and other
# languages run lower. 2 keeps a chunk inside its budget for nearly any text
# in a Latin, Greek or Cyrillic script. Chinese or Japanese can run near 1,
# and would overflow it; the model server then refuses the chunk (we send
# `truncate: false`), so it counts as not checked rather than being cut.
CHARS_PER_TOKEN: Final = 2
# (8,192 - 2,048 - 1,024) tokens x 2 = 10,240 characters, about 1,700 words of
# English.
MAX_CHUNK_CHARS: Final = (NUM_CTX - REPLY_TOKENS - PROMPT_TOKENS) * CHARS_PER_TOKEN

# A blank line: a line end, then one or more lines of only spaces or tabs.
_PARAGRAPH_BREAK: Final = re.compile(r"\n(?:[ \t]*\n)+")
_SENTENCE_END: Final = re.compile(r"[.!?][\"')\]]*\s")


@dataclass(frozen=True, slots=True)
class Chunk:
    """One chunk: `text` is `draft[start:start + len(text)]`."""

    index: int
    start: int
    text: str


def split_draft(draft: str, max_chars: int = MAX_CHUNK_CHARS) -> tuple[Chunk, ...]:
    """The draft as chunks of at most `max_chars` characters, overlapping by one paragraph.

    A draft of only whitespace gives no chunks: there is nothing to read.
    """
    if max_chars < 1:
        msg = "A chunk must hold at least one character."
        raise ValueError(msg)
    units = [
        piece for paragraph in _paragraphs(draft) for piece in _pieces(draft, paragraph, max_chars)
    ]
    spans = _pack(units, max_chars)
    return tuple(
        Chunk(index=index, start=start, text=draft[start:end])
        for index, (start, end) in enumerate(spans)
    )


type _Span = tuple[int, int]


def _paragraphs(draft: str) -> list[_Span]:
    """Each paragraph's span, without the blank lines around it."""
    spans: list[_Span] = []
    start = 0
    for brk in _PARAGRAPH_BREAK.finditer(draft):
        spans.append((start, brk.start()))
        start = brk.end()
    spans.append((start, len(draft)))
    return [(s, e) for s, e in spans if draft[s:e].strip()]


def _pieces(draft: str, paragraph: _Span, max_chars: int) -> list[_Span]:
    """A paragraph cut into spans of at most `max_chars`, at the best place found."""
    start, end = paragraph
    pieces: list[_Span] = []
    while end - start > max_chars:
        cut = _cut(draft, start, start + max_chars)
        pieces.append((start, cut))
        start = cut
    pieces.append((start, end))
    return pieces


def _cut(draft: str, start: int, limit: int) -> int:
    """Where to end a piece that starts at `start` and may not pass `limit`."""
    line_end = draft.rfind("\n", start, limit)
    if line_end > start:
        return line_end + 1
    sentence_ends = [m.end() for m in _SENTENCE_END.finditer(draft, start, limit)]
    if sentence_ends and sentence_ends[-1] > start:
        return sentence_ends[-1]
    return limit


def _pack(units: list[_Span], max_chars: int) -> list[_Span]:
    """Join units into chunks, each starting with the last unit of the one before.

    The overlap is left out when that unit and the next one together would not
    fit, since a chunk of the overlap alone would only repeat it.
    """
    chunks: list[_Span] = []
    first = 0
    while first < len(units):
        last = first
        while last + 1 < len(units) and units[last + 1][1] - units[first][0] <= max_chars:
            last += 1
        chunks.append((units[first][0], units[last][1]))
        if last + 1 == len(units):
            break
        overlap_fits = last > first and units[last + 1][1] - units[last][0] <= max_chars
        first = last if overlap_fits else last + 1
    return chunks
