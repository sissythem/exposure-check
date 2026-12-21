import itertools

import pytest

from exposure_check.core.chunks import MAX_CHUNK_CHARS, Chunk, split_draft


def _paragraph(word: str, length: int) -> str:
    """A paragraph of `length` characters, made of `word` repeated."""
    return (f"{word} " * length)[: length - 1] + "."


def test_a_draft_that_fits_is_one_chunk_holding_all_of_it() -> None:
    draft = "First paragraph.\n\nSecond paragraph."

    assert split_draft(draft) == (Chunk(index=0, start=0, text=draft),)


@pytest.mark.parametrize("draft", ["", "   ", "\n\n \n\t\n"])
def test_an_empty_draft_gives_no_chunks(draft: str) -> None:
    assert split_draft(draft) == ()


def test_each_chunk_is_the_slice_of_the_draft_at_its_start() -> None:
    draft = "\n\n".join(_paragraph(word, 40) for word in ["ant", "bee", "cat", "dog", "eel"])

    chunks = split_draft(draft, max_chars=100)

    assert len(chunks) > 1
    assert all(draft[c.start : c.start + len(c.text)] == c.text for c in chunks)
    assert all(len(c.text) <= 100 for c in chunks)
    assert [c.index for c in chunks] == list(range(len(chunks)))


def test_each_chunk_after_the_first_starts_with_the_last_paragraph_of_the_one_before() -> None:
    paragraphs = [_paragraph(word, 40) for word in ["ant", "bee", "cat", "dog", "eel"]]
    draft = "\n\n".join(paragraphs)

    chunks = split_draft(draft, max_chars=100)

    assert [c.text.split("\n\n") for c in chunks] == [
        paragraphs[0:2],
        paragraphs[1:3],
        paragraphs[2:4],
        paragraphs[3:5],
    ]


def test_every_paragraph_is_in_some_chunk() -> None:
    paragraphs = [_paragraph(word, n) for word, n in [("ant", 30), ("bee", 90), ("cat", 20)]]
    draft = "\n\n \n".join(paragraphs)

    chunks = split_draft(draft, max_chars=100)

    assert all(any(p in c.text for c in chunks) for p in paragraphs)


def test_a_paragraph_longer_than_a_chunk_is_cut_at_line_ends_first() -> None:
    lines = [_paragraph("line", 30) for _ in range(5)]
    draft = "\n".join(lines)

    chunks = split_draft(draft, max_chars=70)

    assert all(len(c.text) <= 70 for c in chunks)
    assert "".join(c.text for c in _without_overlap(chunks, draft)) == draft
    assert all(c.text.endswith(("\n", ".")) for c in chunks)


def test_a_paragraph_with_no_line_ends_is_cut_at_sentence_ends() -> None:
    draft = " ".join(["The team met on the third floor."] * 6)

    chunks = split_draft(draft, max_chars=80)

    assert all(len(c.text) <= 80 for c in chunks)
    assert all(c.text.endswith((". ", ".")) for c in chunks)
    assert "".join(c.text for c in _without_overlap(chunks, draft)) == draft


def test_text_with_no_breaks_at_all_is_cut_with_an_overlap_at_each_cut() -> None:
    # A word across any cut is whole in one chunk, because each chunk after
    # the first starts with the last half of the one before.
    draft = "x" * 250

    chunks = split_draft(draft, max_chars=100)

    assert [(c.start, len(c.text)) for c in chunks] == [(0, 100), (50, 100), (100, 100), (150, 100)]


def test_lines_without_blank_lines_between_them_overlap_by_a_line() -> None:
    # How a word processor's text export often looks: one line a paragraph.
    lines = [_paragraph(word, 40) + "\n" for word in ["ant", "bee", "cat", "dog", "eel", "fox"]]
    draft = "".join(lines)

    chunks = split_draft(draft, max_chars=100)

    assert len(chunks) > 1
    assert all(len(c.text) <= 100 for c in chunks)
    for before, after in itertools.pairwise(chunks):
        last_line = before.text.splitlines(keepends=True)[-1]
        assert after.text.startswith(last_line)


def test_the_default_chunk_size_comes_from_the_context_budget() -> None:
    draft = "\n\n".join(_paragraph("word", 900) for _ in range(30))

    chunks = split_draft(draft)

    assert len(chunks) > 1
    assert all(len(c.text) <= MAX_CHUNK_CHARS for c in chunks)


def _without_overlap(chunks: tuple[Chunk, ...], draft: str) -> list[Chunk]:
    """The chunks trimmed so that none repeats text from the one before."""
    trimmed: list[Chunk] = []
    covered = 0
    for chunk in chunks:
        skip = max(0, covered - chunk.start)
        trimmed.append(Chunk(chunk.index, chunk.start + skip, chunk.text[skip:]))
        covered = chunk.start + len(chunk.text)
    assert covered == len(draft)
    return trimmed
