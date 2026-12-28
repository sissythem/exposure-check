"""The names, codes and settings that a Word file holds behind its text."""

import base64

import pytest
from inspecting import found, gaps, is_clean, unknown
from office_files import OWNER, word
from word_files import deleted, field_code, paragraph, run, text_box, with_part

from exposure_check.core.field_table import FieldTable
from exposure_check.core.file_read import MetadataKind, ReadGap
from exposure_check.core.word_fields import TEXT_FIELDS, WORD_COMMENT_FIELDS
from exposure_check.core.word_settings import SETTING_FIELDS

# The namespaces whose attributes Word writes with a prefix.
_QUALIFIED = ("w:", "w14:", "w15:", "w16:", "w16cex:", "w16cid:", "m:", "o:signatureline")


def _element(field: str, value: str) -> str:
    """An element with this attribute, inside the one that gives it its meaning."""
    path, _, attribute = field.partition("@")
    around, _, element = path.rpartition("/")
    prefix = f"{element.partition(':')[0]}:" if element.startswith(_QUALIFIED) else ""
    written = f'<{element} {prefix}{attribute}="{value}"/>'
    return f"<{around}>{written}</{around}>" if around else written


def _reported(table: FieldTable) -> list[str]:
    return [field for field, category in table.items() if "@" in field and category is not None]


_WITH_THEIR_OWN_TEST = {"w:lang@val", "w:hyperlink@tooltip"}


@pytest.mark.parametrize("field", sorted({*_reported(TEXT_FIELDS)} - _WITH_THEIR_OWN_TEST))
def test_every_field_of_the_text_is_found_where_it_stands(field: str) -> None:
    raw = word(_element(field, OWNER)).build()

    assert found(raw) == {TEXT_FIELDS[field]: [(field, OWNER)]}
    assert unknown(raw) == []


@pytest.mark.parametrize("field", _reported(SETTING_FIELDS))
def test_every_setting_that_gives_something_away_is_found(field: str) -> None:
    raw = with_part(word(), "w:settings", _element(field, OWNER)).build()

    assert found(raw) == {SETTING_FIELDS[field]: [(field, OWNER)]}
    assert unknown(raw) == []


@pytest.mark.parametrize("field", sorted({*WORD_COMMENT_FIELDS} - {*TEXT_FIELDS}))
def test_every_field_of_the_lists_with_comments_is_found_or_must_be_a_setting(field: str) -> None:
    category = WORD_COMMENT_FIELDS[field]
    is_attribute = "@" in field
    content = _element(field, OWNER) if is_attribute else f"<{field}>{OWNER}</{field}>"
    raw = with_part(word(), "w15:people", content).build()

    if category is None:
        assert unknown(raw) == [(MetadataKind.COMMENT, field)]
    else:
        assert found(raw) == {category: [(field, OWNER)]}


@pytest.mark.parametrize(
    "field", [field for field, category in SETTING_FIELDS.items() if category is None]
)
def test_a_harmless_setting_with_a_name_in_it_is_named(field: str) -> None:
    content = _element(field, OWNER) if "@" in field else f"<{field}>{OWNER}</{field}>"
    if field == "r:id":
        content = f'<w:attachedTemplate r:id="{OWNER}"/>'

    raw = with_part(word(), "w:settings", content).build()

    assert (MetadataKind.SETTING, field) in unknown(raw)


def test_a_setting_that_we_do_not_know_is_named() -> None:
    content = '<w:newInWord w:who="Ida"/><n:other xmlns:n="urn:quorn"/>'

    raw = with_part(word(), "w:settings", content).build()

    assert unknown(raw) == [
        (MetadataKind.SETTING, "w:newInWord@who"),
        (MetadataKind.SETTING, "w:newInWord"),
        (MetadataKind.SETTING, "{urn:quorn}other"),
    ]


# --- Codes behind the text ---


def _codes(content: str) -> list[tuple[str, str]]:
    return found(word(content).build()).get("free_text", [])


@pytest.mark.parametrize(
    ("content", "expected"),
    [
        (paragraph(field_code(" USER", "NAME ")), [("w:instrText", "USERNAME")]),
        (paragraph(field_code(" PA", "GE ", result=run("1"))), []),
        # A code that goes on in the next paragraph.
        (
            paragraph(
                '<w:r><w:fldChar w:fldCharType="begin"/><w:instrText>TOC </w:instrText></w:r>'
            )
            + paragraph(
                '<w:r><w:instrText>Ida</w:instrText><w:fldChar w:fldCharType="end"/></w:r>'
            ),
            [("w:instrText", "TOC Ida")],
        ),
        # A field inside the code of another, whose result is not on the page.
        (
            paragraph(field_code(' IF "1" "', field_code(" PAGE ", result=run("Ida")), '" ')),
            [("w:instrText", 'IF "1" "Ida"')],
        ),
        (paragraph('<w:fldSimple w:instr=" AUTHOR "/>'), [("w:fldSimple@instr", "AUTHOR")]),
        (paragraph('<w:fldSimple w:instr=" NUMPAGES "/>'), []),
        # Marks that do not match.
        (
            paragraph("<w:r><w:instrText>USERNAME</w:instrText></w:r>"),
            [("w:instrText", "USERNAME")],
        ),
        (
            paragraph(
                '<w:r><w:fldChar w:fldCharType="begin"/><w:instrText>Ida</w:instrText></w:r>'
            ),
            [("w:instrText", "Ida")],
        ),
    ],
)
def test_the_code_of_a_field_is_put_together_and_judged(
    content: str, expected: list[tuple[str, str]]
) -> None:
    assert _codes(content) == expected


def test_a_code_that_was_deleted_is_shown_as_such() -> None:
    begin, end = (f'<w:r><w:fldChar w:fldCharType="{kind}"/></w:r>' for kind in ("begin", "end"))
    code = "<w:r><w:delInstrText> USERNAME </w:delInstrText></w:r>"

    raw = word(paragraph(f'<w:del w:id="1">{begin}{code}{end}</w:del>')).build()

    assert found(raw) == {"free_text": [("w:delInstrText", "USERNAME")]}


def test_a_field_ends_with_the_text_box_it_is_in() -> None:
    begin = '<w:r><w:fldChar w:fldCharType="begin"/><w:instrText> PAGE </w:instrText></w:r>'

    raw = word(paragraph(text_box(paragraph(begin)), run("Z"))).build()

    assert is_clean(raw)


def test_a_text_box_in_the_middle_of_a_code_does_not_split_it() -> None:
    code = "<w:r><w:instrText>{}</w:instrText></w:r>"
    begin, end = (f'<w:r><w:fldChar w:fldCharType="{kind}"/></w:r>' for kind in ("begin", "end"))
    box = text_box(paragraph(run("Z")))

    raw = word(paragraph(begin, code.format(" PA"), box, code.format("GE "), end)).build()

    assert is_clean(raw)


def _link_data(bookmark: str) -> str:
    """What Word keeps with a cross-reference that is a link."""
    name = f"{bookmark}\0"
    head = bytes.fromhex("08d0c9ea79f9bace118c8200aa004ba90b0200000008000000")
    return base64.b64encode(
        head + len(name).to_bytes(4, "little") + name.encode("utf-16-le")
    ).decode()


@pytest.mark.parametrize(
    ("data", "is_gap"),
    [
        ("QW4gYWNjb3VudA==", True),
        ("  ", False),
        (_link_data("_Toc216812345"), False),
        (_link_data("AskIda"), True),
        (_link_data("_Toc1") + "QUJD", True),
        ("!" + _link_data("_Toc1"), True),
        (
            base64.b64encode(
                b"Ask Mabel, or Ida at home...." + "_Toc1\0".encode("utf-16-le")
            ).decode(),
            True,
        ),
        ("Καλημέρα", True),
    ],
)
def test_data_in_a_field_is_a_gap_unless_word_keeps_it_for_a_link(data: str, is_gap: bool) -> None:
    mark = f'<w:fldChar w:fldCharType="begin"><w:fldData>{data}</w:fldData></w:fldChar>'

    found_gaps = gaps(word(paragraph(f"<w:r>{mark}</w:r>")).build())

    assert found_gaps == ({ReadGap.ADD_IN_DATA} if is_gap else set())


# --- Names ---


@pytest.mark.parametrize(
    "content",
    [
        '<w:bookmarkStart w:id="0" w:name="_Toc216812345"/>',
        '<w:hyperlink w:anchor="_Ref216812345"/>',
        # A place in a web page, whose address is judged by itself.
        '<w:hyperlink r:id="rId1" w:anchor="Costs"/>',
        '<w:hyperlink w:tooltip="The report"/>',
        '<w:ffData><w:name w:val="Text1"/></w:ffData>',
        '<v:shape href="https://quornshire.example/"/>',
        # The name of a style, a font and a symbol are in the known gaps.
        '<w:style w:styleId="Ida"><w:name w:val="Ida"/></w:style>',
    ],
)
def test_a_name_that_a_program_gives_is_no_finding(content: str) -> None:
    assert is_clean(word(content).build())


def test_a_tip_and_a_shape_that_hold_an_account_are_found() -> None:
    raw = word(
        '<w:hyperlink w:tooltip="mailto:ida@quornshire.example"/>'
        '<v:shape href="mailto:ida@quornshire.example"/>'
    ).build()

    assert found(raw) == {
        "free_text": [
            ("w:hyperlink@tooltip", "mailto:ida@quornshire.example"),
            ("v:shape@href", "mailto:ida@quornshire.example"),
        ]
    }


# --- Comments ---


def test_a_comment_is_one_text_without_what_is_deleted_or_hidden() -> None:
    comment = '<w:comment w:id="0" w:author="{}" w:initials="{}">{}</w:comment>'
    first = paragraph(run("Ask "), run("Ida"), deleted("Mabel", "")) + paragraph(
        run("Soon"),
        run("not here", "<w:vanish/>"),
        properties='<w:tabs><w:tab w:val="left" w:pos="720"/></w:tabs>',
    )
    content = comment.format(OWNER, "ZQ", first) + comment.format(OWNER, "ZQ", paragraph(run("Z")))

    raw = with_part(word(), "w:comments", content).build()

    assert found(raw) == {
        "person": [("w:comment@author", OWNER), ("w:comment@initials", "ZQ")],
        "deleted_text": [("w:delText", "Mabel")],
        "hidden_text": [("w:vanish", "not here")],
        "free_text": [("w:comment", "Ask Ida\nSoon"), ("w:comment", "Z")],
    }


def test_the_lists_with_comments_give_accounts_times_and_reactions() -> None:
    package = word()
    with_part(
        package,
        "w15:people",
        f'<w15:person w15:author="{OWNER}"><w15:presenceInfo w15:providerId="AD"'
        ' w15:userId="S::zebedee@quornshire.example::85"/></w15:person>',
    )
    with_part(
        package,
        "w15:commentsEx",
        '<w15:commentEx w15:paraId="1F2E3D4C" w15:paraIdParent="1F2E3D4D" w15:done="1"/>',
    )
    with_part(
        package,
        "w16cid:commentsIds",
        '<w16cid:commentId w16cid:paraId="1F2E3D4C" w16cid:durableId="2A3B4C5D"/>',
    )
    with_part(
        package,
        "w16cex:commentsExtensible",
        '<w16cex:commentExtensible w16cex:durableId="2A3B4C5D"'
        ' w16cex:dateUtc="2026-12-21T14:05:00Z"><w16cex:extLst>'
        '<w16:ext w16:uri="{CE6994B0-6A32-4C9F-8C6B-6E91EDA988CE}"><cr:reactions>'
        '<cr:reaction reactionType="1"><cr:reactionInfo dateUtc="2026-12-21T14:06:00Z">'
        '<cr:user userId="S::ida@quornshire.example::86" userProvider="AD" userName="Ida Fennel"/>'
        "</cr:reactionInfo></cr:reaction></cr:reactions></w16:ext></w16cex:extLst>"
        "</w16cex:commentExtensible>",
    )

    assert found(package.build()) == {
        "person": [("w15:person@author", OWNER), ("cr:user@userName", "Ida Fennel")],
        "contact": [
            ("w15:presenceInfo@userId", "S::zebedee@quornshire.example::85"),
            ("cr:user@userId", "S::ida@quornshire.example::86"),
        ],
        "time": [
            ("w16cex:commentExtensible@dateUtc", "2026-12-21T14:05:00Z"),
            ("cr:reactionInfo@dateUtc", "2026-12-21T14:06:00Z"),
        ],
    }
    assert unknown(package.build()) == []
