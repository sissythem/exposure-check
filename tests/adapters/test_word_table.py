"""Every field of the text of a Word file that gives something away, with the XML that holds it.

Each row is written by hand and not taken from the table in the core: a field
that disappears from there must fail a test.
"""

from typing import Final

import pytest
from inspecting import found, unknown
from office_files import word

from exposure_check.core.field_table import words
from exposure_check.core.word_fields import TEXT_FIELDS

NAME: Final = "Ida Fennel"
TIME: Final = "2026-12-21T16:05:00Z"
MAIL: Final = "mailto:ida@quornshire.example"
SHARED: Final = "https://quorn-my.sharepoint.com/personal/ida"

# Everything that Word puts an author and a date on.
_CHANGES: Final = sorted(
    words("""
    w:ins w:del w:moveFrom w:moveTo w:moveFromRangeStart w:moveToRangeStart
    w:rPrChange w:pPrChange w:sectPrChange w:numberingChange
    w:tblPrChange w:tblPrExChange w:tblGridChange w:trPrChange w:tcPrChange
    w:cellIns w:cellDel w:cellMerge
    w:customXmlInsRangeStart w:customXmlDelRangeStart
    w:customXmlMoveFromRangeStart w:customXmlMoveToRangeStart
    w14:conflictIns w14:conflictDel
    w14:customXmlConflictInsRangeStart w14:customXmlConflictDelRangeStart
    w:comment
    """)
)

# The XML with `{}` for the value, the category and the field.
_WITH_A_NAME: Final = [
    ('<w:comment w:initials="{}"/>', "person", "w:comment@initials"),
    ('<w:permStart w:id="1" w:ed="{}"/>', "person", "w:permStart@ed"),
    ('<o:signatureline o:suggestedsigner="{}"/>', "person", "o:signatureline@suggestedsigner"),
    ('<o:signatureline o:suggestedsigner2="{}"/>', "person", "o:signatureline@suggestedsigner2"),
    # On an element that is not a change in our table.
    ('<w:newInWord w:author="{}"/>', "person", "w:author"),
    ('<w:newInWord w:initials="{}"/>', "person", "w:initials"),
    (
        '<o:signatureline o:suggestedsigneremail="{}"/>',
        "contact",
        "o:signatureline@suggestedsigneremail",
    ),
    # Text.
    ("<w:p><w:del><w:r><w:delText>{}</w:delText></w:r></w:del></w:p>", "deleted_text", "w:delText"),
    ("<w:p><w:moveFrom><w:r><w:t>{}</w:t></w:r></w:moveFrom></w:p>", "deleted_text", "w:moveFrom"),
    (
        "<w:p><w:r><w:rPr><w:vanish/></w:rPr><w:t>{}</w:t></w:r></w:p>",
        "hidden_text",
        "w:vanish",
    ),
    ("<w:p><w:r><w:instrText>{}</w:instrText></w:r></w:p>", "free_text", "w:instrText"),
    ("<w:p><w:r><w:delInstrText>{}</w:delInstrText></w:r></w:p>", "free_text", "w:delInstrText"),
    ('<w:fldSimple w:instr="{}"/>', "free_text", "w:fldSimple@instr"),
    ('<w:numberingChange w:original="{}"/>', "free_text", "w:numberingChange@original"),
    ("<!--{}-->", "free_text", "xml-comment"),
    # Names of places, and links.
    ('<w:bookmarkStart w:id="0" w:name="{}"/>', "free_text", "w:bookmarkStart@name"),
    ('<w:moveFromRangeStart w:name="{}"/>', "free_text", "w:moveFromRangeStart@name"),
    ('<w:moveToRangeStart w:name="{}"/>', "free_text", "w:moveToRangeStart@name"),
    ('<w:hyperlink w:anchor="{}"/>', "free_text", "w:hyperlink@anchor"),
    ('<w:hyperlink r:id="rId1" w:docLocation="{}"/>', "free_text", "w:hyperlink@docLocation"),
    ('<w:hyperlink r:id="rId1" w:tgtFrame="{}"/>', "free_text", "w:hyperlink@tgtFrame"),
    # Content controls.
    ('<w:sdtPr><w:alias w:val="{}"/></w:sdtPr>', "free_text", "w:alias@val"),
    ('<w:sdtPr><w:tag w:val="{}"/></w:sdtPr>', "free_text", "w:tag@val"),
    ('<w:listItem w:displayText="{}"/>', "free_text", "w:listItem@displayText"),
    ('<w:listItem w:value="{}"/>', "free_text", "w:listItem@value"),
    ('<w:comboBox w:lastValue="{}"/>', "free_text", "w:comboBox@lastValue"),
    ('<w:dropDownList w:lastValue="{}"/>', "free_text", "w:dropDownList@lastValue"),
    ('<w:placeholder><w:docPart w:val="{}"/></w:placeholder>', "free_text", "w:docPart@val"),
    ('<w:docPartCategory w:val="{}"/>', "free_text", "w:docPartCategory@val"),
    ('<w15:sectionTitle w:val="{}"/>', "free_text", "w15:sectionTitle@val"),
    ('<w:date><w:dateFormat w:val="{}"/></w:date>', "free_text", "w:dateFormat@val"),
    (
        '<w:dataBinding w:prefixMappings="{}"/>',
        "free_text",
        "w:dataBinding@prefixMappings",
    ),
    ('<w:dataBinding w:xpath="{}"/>', "free_text", "w:dataBinding@xpath"),
    # Word gives this newer element the attributes of the old one.
    ('<w15:dataBinding w:prefixMappings="{}"/>', "free_text", "w15:dataBinding@prefixMappings"),
    ('<w15:dataBinding w:xpath="{}"/>', "free_text", "w15:dataBinding@xpath"),
    # Form fields.
    ('<w:ffData><w:name w:val="{}"/></w:ffData>', "free_text", "w:ffData/w:name@val"),
    ('<w:ffData><w:helpText w:val="{}"/></w:ffData>', "free_text", "w:helpText@val"),
    ('<w:ffData><w:statusText w:val="{}"/></w:ffData>', "free_text", "w:statusText@val"),
    ('<w:ffData><w:entryMacro w:val="{}"/></w:ffData>', "free_text", "w:entryMacro@val"),
    ('<w:ffData><w:exitMacro w:val="{}"/></w:ffData>', "free_text", "w:exitMacro@val"),
    (
        '<w:textInput><w:default w:val="{}"/></w:textInput>',
        "free_text",
        "w:textInput/w:default@val",
    ),
    ('<w:textInput><w:format w:val="{}"/></w:textInput>', "free_text", "w:textInput/w:format@val"),
    ('<w:ddList><w:listEntry w:val="{}"/></w:ddList>', "free_text", "w:listEntry@val"),
    # Smart tags and custom XML.
    ('<w:smartTagPr><w:attr w:name="{}"/></w:smartTagPr>', "free_text", "w:attr@name"),
    ('<w:smartTagPr><w:attr w:uri="{}"/></w:smartTagPr>', "free_text", "w:attr@uri"),
    ('<w:smartTagPr><w:attr w:val="{}"/></w:smartTagPr>', "free_text", "w:attr@val"),
    ('<w:smartTag w:element="{}"/>', "free_text", "w:smartTag@element"),
    ('<w:smartTag w:uri="{}"/>', "free_text", "w:smartTag@uri"),
    ('<w:customXml w:element="{}"/>', "free_text", "w:customXml@element"),
    ('<w:customXml w:uri="{}"/>', "free_text", "w:customXml@uri"),
    (
        '<w:customXmlPr><w:placeholder w:val="{}"/></w:customXmlPr>',
        "free_text",
        "w:customXmlPr/w:placeholder@val",
    ),
    # Building blocks.
    ('<w:docPartPr><w:name w:val="{}"/></w:docPartPr>', "free_text", "w:docPartPr/w:name@val"),
    (
        '<w:docPartPr><w:description w:val="{}"/></w:docPartPr>',
        "free_text",
        "w:docPartPr/w:description@val",
    ),
    ('<w:category><w:name w:val="{}"/></w:category>', "free_text", "w:category/w:name@val"),
    # Frames, tables, videos, objects and lines for a signature.
    ('<w:frame><w:name w:val="{}"/></w:frame>', "free_text", "w:frame/w:name@val"),
    ('<w:frame><w:title w:val="{}"/></w:frame>', "free_text", "w:frame/w:title@val"),
    ('<w:frameset><w:title w:val="{}"/></w:frameset>', "free_text", "w:frameset/w:title@val"),
    ('<w:tblPr><w:tblCaption w:val="{}"/></w:tblPr>', "free_text", "w:tblCaption@val"),
    ('<w:tblPr><w:tblDescription w:val="{}"/></w:tblPr>', "free_text", "w:tblDescription@val"),
    ('<wp15:webVideoPr embeddedHtml="{}"/>', "free_text", "wp15:webVideoPr@embeddedHtml"),
    ('<w:objectLink w:fieldCodes="{}"/>', "free_text", "w:objectLink@fieldCodes"),
    ('<w:objectEmbed w:fieldCodes="{}"/>', "free_text", "w:objectEmbed@fieldCodes"),
    ("<o:FieldCodes>{}</o:FieldCodes>", "free_text", "o:FieldCodes"),
    (
        '<o:signatureline o:signinginstructions="{}"/>',
        "free_text",
        "o:signatureline@signinginstructions",
    ),
]
# Reported only when an account is in it.
_WITH_AN_ACCOUNT: Final = [
    ('<w:hyperlink r:id="rId1" w:tooltip="{}"/>', "w:hyperlink@tooltip"),
    ('<a:hlinkClick r:id="rId1" tooltip="{}"/>', "a:hlinkClick@tooltip"),
    ('<a:hlinkHover r:id="rId1" tooltip="{}"/>', "a:hlinkHover@tooltip"),
    ('<a:hlinkMouseOver r:id="rId1" tooltip="{}"/>', "a:hlinkMouseOver@tooltip"),
    ('<v:arc href="{}"/>', "v:arc@href"),
    ('<v:arc title="{}"/>', "v:arc@title"),
    ('<v:curve href="{}"/>', "v:curve@href"),
    ('<v:curve title="{}"/>', "v:curve@title"),
    ('<v:group href="{}"/>', "v:group@href"),
    ('<v:group title="{}"/>', "v:group@title"),
    ('<v:image href="{}"/>', "v:image@href"),
    ('<v:image title="{}"/>', "v:image@title"),
    ('<v:line href="{}"/>', "v:line@href"),
    ('<v:line title="{}"/>', "v:line@title"),
    ('<v:oval href="{}"/>', "v:oval@href"),
    ('<v:oval title="{}"/>', "v:oval@title"),
    ('<v:polyline href="{}"/>', "v:polyline@href"),
    ('<v:polyline title="{}"/>', "v:polyline@title"),
    ('<v:rect href="{}"/>', "v:rect@href"),
    ('<v:rect title="{}"/>', "v:rect@title"),
    ('<v:roundrect href="{}"/>', "v:roundrect@href"),
    ('<v:roundrect title="{}"/>', "v:roundrect@title"),
    ('<v:shape href="{}"/>', "v:shape@href"),
    ('<v:shape title="{}"/>', "v:shape@title"),
]
# Each has a test of its own below, or in another file.
_ELSEWHERE: Final = {
    *("w:date", "w16du:dateUtc", "w:lang@val", "w:rsid", "w:docPart", "w:comment"),
    "xml-instruction",
}


def test_the_rows_here_and_the_table_have_the_same_fields() -> None:
    rows = [field for _, _, field in _WITH_A_NAME] + [field for _, field in _WITH_AN_ACCOUNT]
    changes = [f"{element}@{name}" for element in _CHANGES for name in ("author", "date")]

    assert sorted([*rows, *changes, *_ELSEWHERE]) == sorted(TEXT_FIELDS)


@pytest.mark.parametrize(("content", "category", "field"), _WITH_A_NAME)
def test_a_field_with_a_name_in_it_is_found(content: str, category: str, field: str) -> None:
    raw = word(content.format(NAME)).build()

    assert found(raw) == {category: [(field, NAME)]}
    assert unknown(raw) == []


@pytest.mark.parametrize(("content", "field"), _WITH_AN_ACCOUNT)
def test_a_link_and_its_tip_are_found_only_with_an_account(content: str, field: str) -> None:
    for account in (MAIL, SHARED):
        assert found(word(content.format(account)).build()) == {"free_text": [(field, account)]}
    assert found(word(content.format("https://quornshire.example/")).build()) == {}


@pytest.mark.parametrize("element", _CHANGES)
def test_the_author_and_the_time_of_a_change_are_found(element: str) -> None:
    raw = word(f'<{element} w:id="1" w:author="{NAME}" w:date="{TIME}"/>').build()

    assert found(raw) == {
        "person": [(f"{element}@author", NAME)],
        "time": [(f"{element}@date", TIME)],
    }


def test_a_time_on_an_element_that_we_do_not_know_is_found() -> None:
    raw = word(f'<w:newInWord w:date="{TIME}" w16du:dateUtc="{TIME}"/>').build()

    assert found(raw) == {"time": [("w:date", TIME), ("w16du:dateUtc", TIME)]}
