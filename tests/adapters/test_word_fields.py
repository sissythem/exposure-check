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


@pytest.mark.parametrize("field", _reported(SETTING_FIELDS))
def test_every_setting_that_gives_something_away_is_found(field: str) -> None:
    raw = with_part(word(), "w:settings", _element(field, OWNER)).build()

    assert found(raw) == {SETTING_FIELDS[field]: [(field, OWNER)]}
    assert unknown(raw) == []


@pytest.mark.parametrize("field", sorted({*WORD_COMMENT_FIELDS} - {*TEXT_FIELDS}))
def test_every_field_of_the_lists_with_comments_is_found_or_must_be_a_setting(field: str) -> None:
    category = WORD_COMMENT_FIELDS[field]
    is_attribute = "@" in field
    content = _element(field, "Ida") if is_attribute else f"<{field}>Ida</{field}>"
    raw = with_part(word(), "w15:people", content).build()

    if category is None:
        assert unknown(raw) == [(MetadataKind.COMMENT, field)]
    else:
        assert found(raw) == {category: [(field, "Ida")]}


@pytest.mark.parametrize(
    "field", [field for field, category in SETTING_FIELDS.items() if category is None]
)
def test_a_harmless_setting_with_a_name_in_it_is_named(field: str) -> None:
    content = _element(field, "Ida") if "@" in field else f"<{field}>Ida</{field}>"
    if field == "r:id":
        content = '<w:attachedTemplate r:id="Ida"/>'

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
        (paragraph(field_code(" MERGEF", "IELD Ida ")), [("w:instrText", "MERGEFIELD Ida")]),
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
        (paragraph('<w:fldSimple w:instr=" AUTHOR Ida "/>'), [("w:fldSimple@instr", "AUTHOR Ida")]),
        (paragraph('<w:fldSimple w:instr=" NUMPAGES "/>'), []),
        # Marks that do not match.
        (
            paragraph("<w:r><w:instrText>USERNAME Ida</w:instrText></w:r>"),
            [("w:instrText", "USERNAME Ida")],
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
    code = "<w:r><w:delInstrText> USERNAME Ida </w:delInstrText></w:r>"

    raw = word(paragraph(f'<w:del w:id="1">{begin}{code}{end}</w:del>')).build()

    assert found(raw) == {"free_text": [("w:delInstrText", "USERNAME Ida")]}


def test_a_field_ends_with_the_text_box_it_is_in() -> None:
    begin = '<w:r><w:fldChar w:fldCharType="begin"/><w:instrText> PAGE </w:instrText></w:r>'

    raw = word(paragraph(text_box(paragraph(begin)), run("Z"))).build()

    assert is_clean(raw)


def test_a_field_that_does_not_end_gives_its_code_all_the_same() -> None:
    begin = '<w:r><w:fldChar w:fldCharType="begin"/><w:instrText>{}</w:instrText></w:r>'
    separate = '<w:r><w:fldChar w:fldCharType="separate"/></w:r>'
    ida, page = begin.format("USERNAME Ida"), begin.format(" PAGE ")

    # At the end of a text box, and with another field after it.
    assert _codes(paragraph(text_box(paragraph(ida)))) == [("w:instrText", "USERNAME Ida")]
    assert _codes(paragraph(ida, separate, page)) == [("w:instrText", "USERNAME Ida")]


@pytest.mark.parametrize(
    ("root", "note"),
    [
        ("w:footnotes", "w:footnote"),
        ("w:endnotes", "w:endnote"),
        ("w:glossaryDocument", "w:docPart"),
    ],
)
def test_a_field_does_not_go_on_from_one_note_into_the_next(root: str, note: str) -> None:
    begin = '<w:r><w:fldChar w:fldCharType="begin"/><w:instrText> PAGE </w:instrText></w:r>'

    notes = "".join(f"<{note}>{paragraph(each)}</{note}>" for each in (begin, run("Ida")))

    assert "free_text" not in found(with_part(word(), root, notes).build())


def test_a_comment_in_a_file_that_ends_early_is_kept() -> None:
    package = with_part(word(), "w:comments", f"<w:comment>{paragraph(run('Ask Ida'))}</w:comment>")
    whole = package.parts["word/comments.xml"]
    package.parts["word/comments.xml"] = whole.partition(b"</w:comment>")[0]

    assert found(package.build()) == {"free_text": [("w:comment", "Ask Ida")]}


def test_a_text_beside_the_comments_is_kept_too() -> None:
    raw = with_part(word(), "w:comments", paragraph(run("Ask Ida"))).build()

    assert found(raw) == {"free_text": [("w:comment", "Ask Ida")]}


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
        '<wp:docPr id="1"><a:hlinkClick r:id="rId1" tooltip="The report"/></wp:docPr>',
        '<v:shape href="https://quornshire.example/" title="The report" o:gfxdata=""/>',
        '<w:dateFormat w:val="dddd, d MMMM yyyy"/>',
        '<w:object><w:objectLink w:fieldCodes="\\f 0"/></w:object>',
        # Drawings and objects that hold a setting as their text.
        "<o:OLEObject><o:LinkType>Picture</o:LinkType><o:LockedField>false</o:LockedField>"
        "<o:FieldCodes>\\f 0 \\* MERGEFORMAT</o:FieldCodes></o:OLEObject>",
        "<wp:positionH><wp:posOffset>-85</wp:posOffset></wp:positionH>"
        "<wp:positionV><wp:align>top</wp:align></wp:positionV>"
        "<wp14:sizeRelH><wp14:pctWidth>0</wp14:pctWidth></wp14:sizeRelH>",
        '<w:ffData><w:name w:val="Text1"/></w:ffData>',
        '<v:shape href="https://quornshire.example/"/>',
        # The name of a style, a font and a symbol are in the known gaps.
        '<w:style w:styleId="Ida"><w:name w:val="Ida"/></w:style>',
    ],
)
def test_a_name_that_a_program_gives_is_no_finding(content: str) -> None:
    assert is_clean(word(content).build())


def test_a_place_in_a_web_page_is_found_when_it_holds_an_account() -> None:
    place = "inbox/ida@quornshire.example"
    code = f' HYPERLINK "https://quornshire.example/" \\l "{place}" '

    raw = word(f'<w:hyperlink r:id="rId1" w:anchor="{place}"/>' + paragraph(field_code(code)))

    assert found(raw.build()) == {
        "free_text": [("w:hyperlink@anchor", place), ("w:instrText", code.strip())]
    }


def test_the_code_of_a_linked_object_is_judged_like_any_other() -> None:
    raw = word("<o:OLEObject><o:FieldCodes>Ida \\a</o:FieldCodes></o:OLEObject>").build()

    assert found(raw) == {"free_text": [("o:FieldCodes", "Ida \\a")]}


def test_a_zip_inside_a_shape_is_an_embedded_file() -> None:
    assert gaps(word('<v:shape o:gfxdata="UEsDBBQABgAIAAAA"/>').build()) == {ReadGap.EMBEDDED_FILES}


@pytest.mark.parametrize(
    "name",
    [
        *("o:LinkType", "o:LockedField", "wp:posOffset", "wp:align", "wp14:pctWidth"),
        *("o:OLEObject", "v:shape", "m:r", "mc:Fallback", "wps:wsp", "w10:wrap"),
    ],
)
def test_a_text_in_a_drawing_where_no_program_puts_one_is_named(name: str) -> None:
    raw = word(f"<{name}>Ida</{name}>").build()

    assert unknown(raw) == [(MetadataKind.DOCUMENT, f"{name}/text")]


@pytest.mark.parametrize(
    "content",
    [
        '<w:documentProtection w:cryptProvider="Microsoft Enhanced Ida Fennel Provider"/>',
        '<w:footnotePr><w:numFmt w:val="decimalIdaFennel"/></w:footnotePr>',
        '<w:themeFontLang w:eastAsia="ida-Fenn-el"/>',
        '<w:noLineBreaksBefore w:val="ゼベディー"/>',
    ],
)
def test_a_setting_does_not_take_a_word_that_only_looks_like_one_of_its_own(content: str) -> None:
    assert len(unknown(with_part(word(), "w:settings", content).build())) == 1


@pytest.mark.parametrize(
    "content",
    [
        '<w:documentProtection w:cryptProvider="Microsoft Enhanced RSA and AES Cryptographic'
        ' Provider (Prototype)"/>',
        '<w:footnotePr><w:numFmt w:val="chicago"/></w:footnotePr>',
        '<w:themeFontLang w:eastAsia="zh-Hans-CN" w:bidi="ar-SA"/>',
        '<w:noLineBreaksBefore w:lang="ja-JP" w:val="!%),.:;?]}、。っゃゅょァィゥー々ｧｨｰﾞﾟ"/>',
    ],
)
def test_a_setting_that_word_writes_is_no_finding(content: str) -> None:
    assert is_clean(with_part(word(), "w:settings", content).build())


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
