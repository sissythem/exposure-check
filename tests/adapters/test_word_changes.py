"""Tracked changes and deleted text in Word files: who, when, and what is still there."""

import pytest
from inspecting import found, is_clean, unknown
from office_files import OWNER, Package, word
from word_files import (
    CHANGE,
    WHEN,
    deleted,
    in_strict_form,
    paragraph,
    run,
    table,
    text_box,
    with_part,
)

_BLOCK = "<w:docParts><w:docPart><w:docPartBody>{}</w:docPartBody></w:docPart></w:docParts>"
# Each place in a file where a text can be, by what the reader calls it.
PLACES = {
    "main text": "{}",
    "header": ("w:hdr", "{}"),
    "footer": ("w:ftr", "{}"),
    "footnote": ("w:footnotes", '<w:footnote w:id="1">{}</w:footnote>'),
    "endnote": ("w:endnotes", '<w:endnote w:id="1">{}</w:endnote>'),
    "comment": ("w:comments", '<w:comment w:id="1">{}</w:comment>'),
    "building block": ("w:glossaryDocument", _BLOCK),
    "text box": paragraph(text_box("{}")),
    "nested table": table(table("{}")),
    "content control": "<w:sdt><w:sdtPr/><w:sdtContent>{}</w:sdtContent></w:sdt>",
}


def _at(place: str, content: str) -> Package:
    where = PLACES[place]
    if isinstance(where, str):
        return word(where.replace("{}", content))
    root, around = where
    return with_part(word(), root, around.replace("{}", content))


@pytest.mark.parametrize("is_strict", [False, True])
@pytest.mark.parametrize("place", PLACES)
def test_every_text_shows_who_changed_it_what_was_deleted_and_what_is_hidden(
    place: str, is_strict: bool
) -> None:
    package = _at(place, paragraph(deleted("Ask Ida"), run("Call Mabel", "<w:vanish/>")))

    raw = (in_strict_form(package) if is_strict else package).build()

    assert found(raw) == {
        "person": [("w:del@author", OWNER)],
        "time": [("w:del@date", WHEN)],
        "deleted_text": [("w:delText", "Ask Ida")],
        "hidden_text": [("w:vanish", "Call Mabel")],
    }
    assert unknown(raw) == []


_BY = f'w:id="1" w:author="{OWNER}"'


@pytest.mark.parametrize(
    ("content", "field"),
    [
        (paragraph(f"<w:ins {_BY}>{run('Z')}</w:ins>"), "w:ins@author"),
        (paragraph(properties=f"<w:rPr><w:del {_BY}/></w:rPr>"), "w:del@author"),
        (paragraph(properties=f"<w:pPrChange {_BY}/>"), "w:pPrChange@author"),
        (paragraph(run("Z", f"<w:rPrChange {_BY}/>")), "w:rPrChange@author"),
        (f"<w:sectPr><w:sectPrChange {_BY}/></w:sectPr>", "w:sectPrChange@author"),
        (f"<w:tbl><w:tblPr><w:tblPrChange {_BY}/></w:tblPr></w:tbl>", "w:tblPrChange@author"),
        (f"<w:tr><w:trPr><w:ins {_BY}/></w:trPr></w:tr>", "w:ins@author"),
        (f"<w:tc><w:tcPr><w:cellMerge {_BY}/></w:tcPr></w:tc>", "w:cellMerge@author"),
        (paragraph(f"<w:moveToRangeStart {_BY}/>"), "w:moveToRangeStart@author"),
        (f"<w:customXmlDelRangeStart {_BY}/>", "w:customXmlDelRangeStart@author"),
        (f"<m:oMath><m:r><m:ctrlPr><w:ins {_BY}/></m:ctrlPr></m:r></m:oMath>", "w:ins@author"),
        (f"<w14:conflictIns {_BY}/>", "w14:conflictIns@author"),
        # An element that is not in our table still shows its author.
        (f"<w:newInWord {_BY}/>", "w:author"),
        (f"<w15:newInWord {_BY}/>", "w:author"),
    ],
)
def test_the_author_of_a_change_is_shown_whatever_was_changed(content: str, field: str) -> None:
    assert found(word(content).build()) == {"person": [(field, OWNER)]}


def test_an_example_of_word_that_somebody_deleted_is_deleted_text() -> None:
    raw = word(paragraph(deleted("Choose an item.", ""))).build()

    assert found(raw) == {"deleted_text": [("w:delText", "Choose an item.")]}


@pytest.mark.parametrize(
    ("element", "between"),
    [("w:tab", "\t"), ("w:ptab", "\t"), ("w:br", "\n"), ("w:cr", "\n"), ("w:noBreakHyphen", "-")],
)
def test_what_stands_between_two_deleted_words_is_kept(element: str, between: str) -> None:
    words = f"<w:delText>Ask</w:delText><{element}/><w:delText>Ida</w:delText>"

    raw = word(paragraph(f"<w:del><w:r>{words}</w:r></w:del>")).build()

    assert found(raw) == {"deleted_text": [("w:delText", f"Ask{between}Ida")]}


def test_a_table_in_a_deleted_row_is_deleted() -> None:
    row = "<w:tbl><w:tr><w:trPr><w:del/></w:trPr><w:tc>{}</w:tc></w:tr></w:tbl>"

    raw = word(row.format(table(paragraph(run("Ask Ida"))))).build()

    assert found(raw) == {"deleted_text": [("w:delText", "Ask Ida")]}


def test_text_that_a_conflict_between_two_authors_deleted_is_deleted() -> None:
    raw = word(paragraph(f"<w14:conflictDel>{run('Ask Ida')}</w14:conflictDel>")).build()

    assert found(raw) == {"deleted_text": [("w:delText", "Ask Ida")]}


def test_each_author_and_time_is_shown_once_with_the_first_change_that_has_it() -> None:
    later = CHANGE.replace("2026-12-21", "2026-12-22")
    body = paragraph(f"<w:ins {CHANGE}>{run('Z')}</w:ins>", f"<w:del {later}/>")
    comment = f"<w:comment {CHANGE}>{paragraph(f'<w:ins {CHANGE}/>')}</w:comment>"

    raw = with_part(word(body), "w:comments", comment).build()

    assert found(raw) == {
        "person": [("w:comment@author", OWNER), ("w:ins@author", OWNER)],
        "time": [
            ("w:comment@date", WHEN),
            ("w:ins@date", WHEN),
            ("w:del@date", WHEN.replace("2026-12-21", "2026-12-22")),
        ],
    }


def test_the_time_in_utc_is_shown_beside_the_local_one() -> None:
    change = f'{CHANGE} w16du:dateUtc="2026-12-21T14:05:00Z"'

    raw = word(paragraph(f"<w:ins {change}>{run('Z')}</w:ins>")).build()

    assert found(raw)["time"] == [("w:ins@date", WHEN), ("w16du:dateUtc", "2026-12-21T14:05:00Z")]
    # The same time twice says that the time zone is that of UTC.
    same = f'<w:ins {CHANGE} w16du:dateUtc="{WHEN}"/>'
    assert found(word(paragraph(same)).build())["time"][1] == ("w16du:dateUtc", WHEN)


def _removed(content: str) -> list[tuple[str, str]]:
    return found(word(content).build()).get("deleted_text", [])


def _in_deletion(*runs: str) -> str:
    return f'<w:del w:id="1">{"".join(runs)}</w:del>'


_DEL = '<w:delText xml:space="preserve">{}</w:delText>'


@pytest.mark.parametrize(
    ("content", "expected"),
    [
        # The passages of a paragraph.
        (paragraph(deleted("Ask "), deleted("Ida")), ["Ask Ida"]),
        (paragraph(deleted("Ask"), run("Z"), deleted("Ida")), ["Ask", "Ida"]),
        (paragraph(deleted("Ask")) + paragraph(deleted("Ida")), ["Ask", "Ida"]),
        (paragraph(deleted("Ask"), "<w:r/><w:bookmarkEnd/>", deleted("Ida")), ["AskIda"]),
        (paragraph(deleted("  "), run("Z"), deleted("\u00a0")), []),
        # What stands between two words.
        (
            paragraph(_in_deletion(f"<w:r>{_DEL.format('Ask')}<w:tab/>{_DEL.format('Ida')}</w:r>")),
            ["Ask\tIda"],
        ),
        (
            paragraph(
                _in_deletion(
                    f'<w:r>{_DEL.format("Ask")}<w:sym w:font="Wingdings" w:char="F04A"/>'
                    f"{_DEL.format('Ida')}<w:br/>{_DEL.format('now')}</w:r>"
                )
            ),
            ["Ask Ida\nnow"],
        ),
        # Text that Word does not write in this way, and mathematics, which has only this one.
        (paragraph(_in_deletion(run("Ida"))), ["Ida"]),
        (paragraph(_in_deletion("<m:oMath><m:r><m:t>85</m:t></m:r></m:oMath>")), ["85"]),
        (paragraph(f"<w:r>{_DEL.format('Ida')}</w:r>"), ["Ida"]),
        # A row and a cell that were deleted.
        (
            f"<w:tbl><w:tr><w:trPr>{_in_deletion()}</w:trPr><w:tc>{paragraph(run('Ida'))}"
            f"</w:tc></w:tr><w:tr><w:tc>{paragraph(run('Z'))}</w:tc></w:tr></w:tbl>",
            ["Ida"],
        ),
        (
            f"<w:tbl><w:tr><w:tc><w:tcPr><w:tcPrChange><w:tcPr><w:cellDel/></w:tcPr></w:tcPrChange>"
            f"</w:tcPr>{paragraph(run('Z'))}</w:tc></w:tr></w:tbl>",
            [],
        ),
        (
            f"<w:tbl><w:tr><w:tc><w:tcPr><w:cellDel/></w:tcPr>{paragraph(run('Ida'))}</w:tc>"
            f"<w:tc>{paragraph(run('Z'))}</w:tc></w:tr></w:tbl>",
            ["Ida"],
        ),
    ],
)
def test_deleted_text_is_put_together_into_passages(content: str, expected: list[str]) -> None:
    assert _removed(content) == [("w:delText", text) for text in expected]


def test_a_moved_passage_is_shown_at_its_old_place_only() -> None:
    raw = word(
        paragraph(f'<w:moveFrom w:id="1">{run("Ask Ida")}</w:moveFrom>')
        + paragraph(f'<w:moveTo w:id="2">{run("Ask Ida")}</w:moveTo>')
    ).build()

    assert found(raw) == {"deleted_text": [("w:moveFrom", "Ask Ida")]}


def test_text_that_is_deleted_and_hidden_is_deleted() -> None:
    content = _in_deletion(run("Ask Ida", "<w:vanish/>"))

    assert found(word(paragraph(content)).build()) == {"deleted_text": [("w:delText", "Ask Ida")]}


def test_inserted_text_is_on_the_page_and_not_repeated() -> None:
    raw = word(paragraph(f'<w:ins w:id="1">{run("Ask Ida")}</w:ins>')).build()

    assert is_clean(raw)


@pytest.mark.parametrize("end", [b"</w:delText>", b"</w:r>", b"</w:del>", b"</w:p>"])
def test_what_an_unfinished_text_held_is_kept(end: bytes) -> None:
    package = word(paragraph(run("Z"), f"<w:r>{paragraph(deleted('Ask Ida'))}</w:r>"))
    package.parts["word/document.xml"] = package.parts["word/document.xml"].rpartition(end)[0]
    if end == b"</w:delText>":
        # The parser holds back a text until it has seen what follows.
        package.parts["word/document.xml"] += b"<"

    assert found(package.build())["deleted_text"] == [("w:delText", "Ask Ida")]
