"""Whole Word files: which part is read how, in which order, and what is said once for a file."""

import pytest
from inspecting import found, gaps, is_clean, unknown
from office_files import DOCUMENT, OPEN_XML, OWNER, VND, Package, with_core, word, xml
from word_files import (
    CHANGE,
    deleted,
    example_document,
    in_strict_form,
    paragraph,
    run,
    with_part,
    word_365,
)

from exposure_check.adapters import collector, word_findings
from exposure_check.core.file_read import MetadataKind, ReadGap

# What nearly every file saved by Word has, also when nobody's name is in it.
ORDINARY = {
    "language": [("w:lang@val", "en-GB")],
    "identifier": [
        ("w14:docId@val", "5C2D6A10"),
        ("w15:docId@val", "{7D0E4B52-3C1F-4E88-9A66-0B1C2D3E4F50}"),
        ("w:rsid", "00A77B3E, 00116D3C"),
    ],
}


@pytest.mark.parametrize("is_strict", [False, True])
def test_an_ordinary_file_of_word_has_only_its_language_and_its_identifiers(
    is_strict: bool,
) -> None:
    package = in_strict_form(word_365()) if is_strict else word_365()

    raw = package.build()

    assert found(raw) == ORDINARY
    assert unknown(raw) == []
    assert gaps(raw) == set()


def test_an_ordinary_file_shows_what_somebody_left_in_it() -> None:
    package = word_365()
    package.parts[DOCUMENT] = package.parts[DOCUMENT].replace(
        b"<w:sectPr ", f"{paragraph(deleted('Ask Ida'))}<w:sectPr ".encode()
    )

    fields = found(package.build())

    assert fields["person"] == [("w:del@author", OWNER)]
    assert fields["deleted_text"] == [("w:delText", "Ask Ida")]


def test_the_example_has_only_the_one_gap_that_its_readme_names() -> None:
    assert gaps(example_document()) == {ReadGap.EMBEDDED_FILES}
    assert unknown(example_document()) == []


# --- What is said once for a file ---


def _with_sessions(settings: str, attributes: str = "") -> bytes:
    return with_part(word(f"<w:p {attributes}/>"), "w:settings", settings).build()


def test_session_numbers_are_one_line_with_the_first_session_in_front() -> None:
    raw = _with_sessions(
        '<w:rsids><w:rsid w:val="00000002"/><w:rsidRoot w:val="00000001"/>'
        '<w:rsid w:val="0000000a"/></w:rsids>',
        'w:rsidR="00000002" w:rsidP="00000003" w:rsidRDefault="00000000" w:rsidDel="0000000A"',
    )

    assert found(raw) == {"identifier": [("w:rsid", "00000001, 00000002, 0000000A, 00000003")]}


def test_a_session_number_that_is_a_word_is_shown_by_itself() -> None:
    raw = _with_sessions('<w:rsid w:val="Ask Ida"/>', 'w:rsidR="00000001"')

    assert found(raw) == {"identifier": [("w:rsid", "Ask Ida"), ("w:rsid", "00000001")]}


def test_more_session_numbers_than_we_hold_are_a_gap(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(word_findings, "MAX_SESSION_NUMBERS", 1)

    raw = _with_sessions('<w:rsid w:val="00000001"/><w:rsid w:val="00000002"/>')

    assert found(raw) == {"identifier": [("w:rsid", "00000001")]}
    assert gaps(raw) == {ReadGap.TOO_MUCH_METADATA}


def test_each_language_is_shown_once_and_the_ones_that_word_fills_in_are_not() -> None:
    language = '<w:lang w:val="{}" w:eastAsia="ja-JP" w:bidi="ar-SA"/>'
    package = word(
        paragraph(*(run("Z", language.format(name)) for name in ("el-GR", "en-GB", "x-none")))
    )
    with_part(package, "w:settings", '<w:themeFontLang w:val="en-GB" w:bidi="ar-SA"/>')
    with_part(package, "w:ftr", paragraph(run("Z", language.format("el-GR"))))

    fields = found(package.build())

    assert fields == {"language": [("w:lang@val", "en-GB"), ("w:lang@val", "el-GR")]}


# --- Which part is which ---


def test_the_first_element_of_a_part_says_how_it_is_read() -> None:
    comments = f'<w:comments><w:comment w:id="0" w:author="{OWNER}"/></w:comments>'
    package = word().add(
        "word/header1.xml",
        xml(comments),
        f"{VND}wordprocessingml.header+xml",
        by=f"{OPEN_XML}header",
        source=DOCUMENT,
    )

    assert found(package.build()) == {"person": [("w:comment@author", OWNER)]}


@pytest.mark.parametrize("root", ["w:other", "a", "x:comments", "ct:Types"])
def test_a_part_that_starts_with_no_element_of_word_is_named(root: str) -> None:
    package = word().add(
        "word/header1.xml",
        xml(f"<{root}/>") if ":" not in root or root[0] != "c" else CONTENT_TYPES,
        f"{VND}wordprocessingml.header+xml",
        by=f"{OPEN_XML}header",
        source=DOCUMENT,
    )

    assert unknown(package.build()) == [(MetadataKind.PACKAGE, root)]


CONTENT_TYPES = b'<Types xmlns="http://schemas.openxmlformats.org/package/2006/content-types"/>'


@pytest.mark.parametrize("by_type", [True, False])
def test_a_part_is_read_when_only_its_type_or_what_leads_to_it_says_what_it_is(
    by_type: bool,
) -> None:
    package = word().add(
        "word/header1.xml",
        xml(f"<w:hdr>{paragraph(deleted('Ask Ida'))}</w:hdr>"),
        f"{VND}wordprocessingml.header+xml" if by_type else "application/xml",
        by=f"{OPEN_XML}{'theme' if by_type else 'header'}",
        source=DOCUMENT,
    )

    assert found(package.build())["deleted_text"] == [("w:delText", "Ask Ida")]


def test_an_element_and_an_attribute_that_we_do_not_know_are_named_once() -> None:
    new = '<n:new xmlns:n="urn:quorn"/><w:p xmlns:n="urn:quorn" n:who="Ida"/><plain/>'

    raw = word(new * 2).build()

    assert unknown(raw) == [
        (MetadataKind.DOCUMENT, "{urn:quorn}new"),
        (MetadataKind.DOCUMENT, "{urn:quorn}who"),
        (MetadataKind.DOCUMENT, "plain"),
    ]


def test_text_in_an_element_that_should_have_none_is_named() -> None:
    raw = word("<w:p>\n  Ask Ida\n</w:p>\n").build()

    assert unknown(raw) == [(MetadataKind.DOCUMENT, "w:p/text")]


@pytest.mark.parametrize("root", ["w:hdr", "w:settings", "w15:people", "w:styles"])
def test_comments_and_instructions_in_the_xml_are_free_text(root: str) -> None:
    raw = with_part(word(), root, "<!-- Ask Ida --><?ask Mabel?>").build()

    assert found(raw) == {
        "free_text": [("xml-comment", "Ask Ida"), ("xml-instruction", "ask Mabel")]
    }


# --- Limits ---


def test_names_are_kept_when_the_text_uses_up_the_limit(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(collector, "_MAX_OBSERVED_BYTES", 1000)
    package = word("".join(paragraph(deleted(f"Passage {number}")) for number in range(20)))
    with_core(package, f"<dc:creator>{OWNER}</dc:creator>")
    with_part(package, "w:comments", '<w:comment w:id="0" w:author="Ida Fennel"/>')
    package.parts = dict(sorted(package.parts.items(), key=lambda part: part[0] != DOCUMENT))

    raw = package.build()

    assert found(raw)["person"][:2] == [("dc:creator", OWNER), ("w:comment@author", "Ida Fennel")]
    assert gaps(raw) == {ReadGap.TOO_MUCH_METADATA}


def test_a_part_with_a_document_type_is_a_gap_and_the_others_are_read() -> None:
    package: Package = with_part(word(paragraph(f"<w:ins {CHANGE}/>")), "w:hdr", "")
    package.parts["word/header1.xml"] = b"<!DOCTYPE a><a/>"

    assert gaps(package.build()) == {ReadGap.REFUSED_XML}
    assert found(package.build())["person"] == [("w:ins@author", OWNER)]


def test_a_document_with_plain_text_is_clean() -> None:
    assert is_clean(word(paragraph(run("The bridge is old."))).build())
