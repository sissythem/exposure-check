"""Split a draft into chunks that fit the model's context.

Each chunk is an exact slice of the draft, `draft[start:end]`, so a place in a
chunk is a place in the draft at `start` plus its offset, and no character is
changed: passages must match the draft exactly.

The draft is cut into units: paragraphs, at blank lines. A paragraph longer
than half a chunk is cut into lines, a line longer than that into sentences,
and a sentence longer than that into pieces of half a chunk. Units are packed
into chunks, and each chunk after the first starts with the last unit of the
one before. Because no unit is longer than half a chunk, a unit and the next
one always fit together, so there is an overlap at every break: a paragraph,
a line, a sentence, or half a chunk where text had to be cut anywhere. A
detail or a word that spans a break is seen whole in one chunk.

Line ends must already be `\n`, as Python's text reading gives them: a `\r`
would hide paragraph and line breaks.
"""

import itertools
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
# About 850 tokens today with qwen3:4b (3,500 characters); 1,024 leaves room.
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
    """The draft as chunks of at most `max_chars` characters, each overlapping the one before.

    A draft of only whitespace gives no chunks: there is nothing to read.
    """
    if max_chars < 1:
        msg = "A chunk must hold at least one character."
        raise ValueError(msg)
    unit_limit = max(1, max_chars // 2)
    units = [
        unit for paragraph in _paragraphs(draft) for unit in _units(draft, paragraph, unit_limit)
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


def _units(draft: str, span: _Span, limit: int) -> list[_Span]:
    """`span` cut into units of at most `limit`: at line ends, then sentence ends, then anywhere."""
    start, end = span
    if end - start <= limit:
        return [span]
    cuts = _line_ends(draft, start, end) or _sentence_ends(draft, start, end)
    if not cuts:
        return [(at, min(at + limit, end)) for at in range(start, end, limit)]
    bounds = [start, *cuts, end]
    return [unit for piece in itertools.pairwise(bounds) for unit in _units(draft, piece, limit)]


def _line_ends(draft: str, start: int, end: int) -> list[int]:
    """Positions just after each line end inside the span, so each line keeps its `\n`."""
    return [i + 1 for i in range(start, end - 1) if draft[i] == "\n"]


def _sentence_ends(draft: str, start: int, end: int) -> list[int]:
    """Positions just after each sentence end and its space inside the span."""
    return [m.end() for m in _SENTENCE_END.finditer(draft, start, end) if m.end() < end]


def _pack(units: list[_Span], max_chars: int) -> list[_Span]:
    """Join units into chunks, each starting with the last unit of the one before.

    The overlap is left out only when that unit and the next one together would
    not fit, which happens only across a run of blank lines, since a chunk of
    the overlap alone would only repeat it.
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
