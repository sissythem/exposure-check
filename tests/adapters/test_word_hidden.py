"""Text in a Word file that the page does not show, by its own formatting or by a style."""

import pytest
from inspecting import found, gaps, is_clean
from office_files import word, xml
from word_files import paragraph, run, table, text_box, with_part

from exposure_check.adapters import word_text
from exposure_check.core.file_read import ReadGap

VANISH = "<w:rPr><w:vanish/></w:rPr>"
NOT_HIDDEN = '<w:rPr><w:vanish w:val="0"/></w:rPr>'


def _style(name: str, content: str = "", *, kind: str = "paragraph", more: str = "") -> str:
    return f'<w:style w:type="{kind}" w:styleId="{name}"{more}>{content}</w:style>'


def _based_on(name: str) -> str:
    return f'<w:basedOn w:val="{name}"/>'


def _hidden(body: str, styles: str = "") -> list[str]:
    fields = found(with_part(word(body), "w:styles", styles).build()).get("hidden_text", [])
    return [text for _, text in fields]


@pytest.mark.parametrize(
    ("value", "is_hidden"),
    [
        ("", True),
        (' w:val="1"', True),
        (' w:val="true"', True),
        (' w:val="on"', True),
        (' w:val="0"', False),
        (' w:val="false"', False),
        (' w:val="off"', False),
    ],
)
def test_the_formatting_on_a_text_says_whether_it_is_hidden(value: str, is_hidden: bool) -> None:
    body = paragraph(run("Ask Ida", f"<w:vanish{value}/>"))

    assert _hidden(body) == (["Ask Ida"] if is_hidden else [])


def test_formatting_on_a_text_counts_before_every_style() -> None:
    body = paragraph(
        run("Ask Ida", '<w:rStyle w:val="A"/><w:vanish w:val="0"/>'),
        properties='<w:pStyle w:val="A"/>',
    )

    assert _hidden(body, _style("A", VANISH)) == []


_IN_STYLE = {
    "a character style": paragraph(run("Ask Ida", '<w:rStyle w:val="A"/>')),
    "a paragraph style": paragraph(run("Ask Ida"), properties='<w:pStyle w:val="A"/>'),
    "a table style": table(paragraph(run("Ask Ida")), properties='<w:tblStyle w:val="A"/>'),
    "a table around a table": table(
        table(paragraph(run("Ask Ida")), properties='<w:tblStyle w:val="Other"/>'),
        properties='<w:tblStyle w:val="A"/>',
    ),
}


@pytest.mark.parametrize("body", _IN_STYLE.values(), ids=_IN_STYLE)
@pytest.mark.parametrize(
    ("styles", "is_hidden"),
    [
        (_style("A", VANISH), True),
        # What a style is based on, wherever it is defined.
        (_style("B", VANISH) + _style("A", _based_on("B")), True),
        (_style("A", _based_on("B")) + _style("B", _based_on("C")) + _style("C", VANISH), True),
        (_style("B", VANISH) + _style("A", _based_on("B") + NOT_HIDDEN), False),
        # Damage: a circle, and a style that is missing.
        (_style("A", _based_on("B")) + _style("B", _based_on("A")), False),
        (_style("A", _based_on("B")) + _style("B", _based_on("A") + VANISH), True),
        (
            _style("A", _based_on("B")) + _style("B", _based_on("A")) + _style("B", VANISH),
            True,
        ),
        (_style("A", _based_on("Missing")), False),
        ("", False),
        # Two styles with one name.
        (_style("A", VANISH) + _style("A"), True),
        (_style("A") + _style("A", VANISH), True),
        # Formatting of the past, and what does not hide text on the page.
        (_style("A", f"<w:rPr><w:rPrChange>{VANISH}</w:rPrChange></w:rPr>"), False),
        (_style("A", "<w:rPr><w:webHidden/><w:specVanish/></w:rPr>"), False),
    ],
)
def test_a_style_hides_the_text_it_applies_to(body: str, styles: str, is_hidden: bool) -> None:
    assert _hidden(body, styles) == (["Ask Ida"] if is_hidden else [])


def test_a_style_for_a_part_of_a_table_hides_text_too() -> None:
    part = f'<w:tblStylePr w:type="firstRow">{VANISH}</w:tblStylePr>'

    assert _hidden(_IN_STYLE["a table style"], _style("A", part, kind="table")) == ["Ask Ida"]


@pytest.mark.parametrize("kind", ["character", "paragraph", "table"])
def test_the_default_style_counts_where_a_text_names_none(kind: str) -> None:
    styles = _style("Usual", VANISH, kind=kind, more=' w:default="1"') + _style("B", kind=kind)
    name = {"character": "w:rStyle", "paragraph": "w:pStyle", "table": "w:tblStyle"}[kind]
    element = f'<{name} w:val="{{}}"/>'

    def text(style: str) -> str:
        words = run("Ask Ida", element.format(style) if kind == "character" else "")
        inside = paragraph(words, properties=element.format(style) if kind == "paragraph" else "")
        return table(inside, properties=element.format(style) if kind == "table" else "")

    assert _hidden(text("").replace(element.format(""), ""), styles) == ["Ask Ida"]
    assert _hidden(text("Missing"), styles) == ["Ask Ida"]
    assert _hidden(text("B"), styles) == []


def test_the_formatting_of_the_whole_document_can_hide_text() -> None:
    defaults = f"<w:docDefaults><w:rPrDefault>{VANISH}</w:rPrDefault></w:docDefaults>"

    assert _hidden(paragraph(run("Ask Ida")), defaults) == ["Ask Ida"]


@pytest.mark.parametrize(
    "body",
    [
        paragraph(run("Z"), properties=VANISH),
        paragraph(run("Z", "<w:webHidden/>")),
        paragraph(run("Z", "<w:specVanish/>")),
        paragraph(run("Z", f"<w:rPrChange>{VANISH}</w:rPrChange>")),
        paragraph(run("Z", '<w:rPrChange><w:rPr><w:rStyle w:val="A"/></w:rPr></w:rPrChange>')),
        paragraph(
            run("Z"),
            properties='<w:pPrChange><w:pPr><w:pStyle w:val="A"/></w:pPr></w:pPrChange>',
        ),
        table(
            paragraph(run("Z")),
            properties='<w:tblPrChange><w:tblPr><w:tblStyle w:val="A"/></w:tblPr></w:tblPrChange>',
        ),
        paragraph(run("  ", "<w:vanish/>")),
    ],
)
def test_text_that_the_page_shows_is_no_finding(body: str) -> None:
    assert is_clean(with_part(word(body), "w:styles", _style("A", VANISH)).build())


def test_a_text_box_in_a_hidden_text_is_hidden() -> None:
    inside = paragraph(run("Ask Ida"))

    assert _hidden(paragraph(text_box(inside, "<w:vanish/>"))) == ["Ask Ida"]
    assert _hidden(paragraph(text_box(inside), run("Mabel", "<w:vanish/>"))) == ["Mabel"]


def test_a_text_box_does_not_end_the_paragraph_it_is_in() -> None:
    body = paragraph(
        run("Ask ", "<w:vanish/>"),
        text_box(paragraph(run("Z"))),
        run("Ida", "<w:vanish/>"),
        properties='<w:pStyle w:val="B"/>',
    )

    assert _hidden(body) == ["Ask Ida"]


def test_formatting_that_stands_after_the_text_counts() -> None:
    assert _hidden("<w:p><w:r><w:t>Ask Ida</w:t><w:rPr><w:vanish/></w:rPr></w:r></w:p>") == [
        "Ask Ida"
    ]


def test_the_styles_are_read_before_the_text_wherever_they_are_in_the_file() -> None:
    package = with_part(word(_IN_STYLE["a paragraph style"]), "w:styles", _style("A", VANISH))
    package.parts = dict(reversed(package.parts.items()))

    assert found(package.build())["hidden_text"] == [("w:vanish", "Ask Ida")]


def test_a_building_block_is_hidden_unless_it_is_an_example_of_word() -> None:
    block = "<w:docParts><w:docPart><w:docPartBody>{}</w:docPartBody></w:docPart></w:docParts>"
    texts = ("Ask Ida", "Click or tap here to enter text.", "Signed, Mabel")
    content = block.format("".join(paragraph(run(text)) for text in texts))

    raw = with_part(word(), "w:glossaryDocument", content).build()

    assert found(raw) == {"hidden_text": [("w:docPart", "Ask Ida"), ("w:docPart", "Signed, Mabel")]}


def test_a_text_that_nests_too_deep_is_listed_and_what_came_before_is_kept(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setattr(word_text, "MAX_DEPTH", 12)
    nested = paragraph(run("Z"))
    for _ in range(5):
        nested = table(nested)

    raw = word(paragraph(run("Ask Ida", "<w:vanish/>")) + nested).build()

    assert found(raw) == {"hidden_text": [("w:vanish", "Ask Ida")]}
    assert gaps(raw) == {ReadGap.TOO_LARGE_PART}


def test_the_marks_of_a_damaged_text_do_not_stop_the_reading() -> None:
    package = word()
    package.parts["word/document.xml"] = xml(
        "<w:document><w:tcPr><w:cellDel/></w:tcPr><w:trPr><w:del/></w:trPr><w:tr/><w:tc/>"
        '<w:rPr><w:vanish/><w:rStyle/></w:rPr><w:tblPr><w:tblStyle w:val="A"/></w:tblPr>'
        "<w:t>Z</w:t><w:delText>Ask <w:t>Mabel</w:t> Ida</w:delText><w:basedOn/>"
        '<w:fldChar w:fldCharType="end"/><w:fldChar w:fldCharType="separate"/><w:fldChar/>'
        "</w:document>"
    )

    assert found(package.build()) == {"deleted_text": [("w:delText", "Ask"), ("w:delText", "Ida")]}
