"""What each field in the parts of a Word file gives away.

The names are those of ISO/IEC 29500 and of Microsoft's [MS-DOCX]. The text of
a document has some six hundred elements, so only the fields that give
something away are here: what is left out on purpose is in the known gaps of
`design/overview.md`. The settings and the lists that go with comments are
small. Each of their fields is here, and any other is named as unknown.

A field `parent/element@attribute` is an element that means something else
elsewhere, such as `w:name`.
"""

import re
from typing import Final

from exposure_check.core.field_codes import is_harmless_code
from exposure_check.core.field_table import FileCategoryKey, containers, table, words
from exposure_check.core.links import LinkMeaning, holds_an_account, meaning_of_link
from exposure_check.core.word_names import is_written_by_programs
from exposure_check.core.word_styles import PassageField

_K = FileCategoryKey

# Reported for each file once, whichever part of it they are in.
SESSION_NUMBER: Final = "w:rsid"
LANGUAGE: Final = "w:lang@val"
DELETED_CODE: Final = "w:delInstrText"
FIELD_CODE: Final = "w:instrText"
SIMPLE_CODE: Final = "w:fldSimple@instr"
COMMENT_TEXT: Final = "w:comment"
_LINK_TIP: Final = "w:hyperlink@tooltip"

# --- The text and its formatting ---

# Word tracks changes to all of these. One that is missing here still shows its author, by the
# name of the attribute alone.
_TRACKED: Final = (
    "ins del moveFrom moveTo moveFromRangeStart moveToRangeStart rPrChange pPrChange"
    " sectPrChange tblPrChange tblPrExChange tblGridChange trPrChange tcPrChange numberingChange"
    " cellIns cellDel cellMerge customXmlInsRangeStart customXmlDelRangeStart"
    " customXmlMoveFromRangeStart customXmlMoveToRangeStart comment"
)
_CONFLICTS: Final = (
    "conflictIns conflictDel customXmlConflictInsRangeStart customXmlConflictDelRangeStart"
)


def _attributes(name: str) -> str:
    """This attribute of every element that a tracked change can be."""
    fields = [f"w:{element}@{name}" for element in _TRACKED.split()]
    return " ".join(fields + [f"w14:{element}@{name}" for element in _CONFLICTS.split()])


TEXT_FIELDS: Final = table(
    "",
    {
        _K.PERSON: f"{_attributes('author')} w:author w:comment@initials w:initials"
        " w:permStart@ed o:signatureline@suggestedsigner o:signatureline@suggestedsigner2",
        _K.CONTACT: "o:signatureline@suggestedsigneremail",
        _K.TIME: f"{_attributes('date')} w:date w16du:dateUtc",
        _K.LANGUAGE: LANGUAGE,
        _K.IDENTIFIER: SESSION_NUMBER,
        _K.DELETED_TEXT: f"{PassageField.DELETED} {PassageField.MOVED}",
        _K.HIDDEN_TEXT: f"{PassageField.HIDDEN} {PassageField.BUILDING_BLOCK}",
        _K.FREE_TEXT: f"{COMMENT_TEXT} {FIELD_CODE} {DELETED_CODE} {SIMPLE_CODE}"
        " w:numberingChange@original"
        " w:bookmarkStart@name w:moveFromRangeStart@name w:moveToRangeStart@name"
        " w:hyperlink@anchor w:hyperlink@docLocation w:hyperlink@tgtFrame"
        f" {_LINK_TIP}"
        " v:shape@href v:rect@href v:roundrect@href v:oval@href v:line@href v:polyline@href"
        " v:arc@href v:curve@href v:image@href v:group@href"
        # Content controls.
        " w:alias@val w:tag@val w:listItem@displayText w:listItem@value w:comboBox@lastValue"
        " w:dropDownList@lastValue w:docPart@val w:docPartCategory@val w15:sectionTitle@val"
        " w:dataBinding@prefixMappings w:dataBinding@xpath"
        " w15:dataBinding@prefixMappings w15:dataBinding@xpath"
        # Form fields.
        " w:ffData/w:name@val w:helpText@val w:statusText@val w:textInput/w:default@val"
        " w:textInput/w:format@val w:listEntry@val w:entryMacro@val w:exitMacro@val"
        # Smart tags and custom XML in the text.
        " w:attr@name w:attr@uri w:attr@val w:smartTag@element w:smartTag@uri"
        " w:customXml@element w:customXml@uri w:customXmlPr/w:placeholder@val"
        # Building blocks, frames of a web page, and what describes a table or a video.
        " w:docPartPr/w:name@val w:docPartPr/w:description@val w:category/w:name@val"
        " w:frame/w:name@val w:frame/w:title@val w:frameset/w:title@val"
        " w:tblCaption@val w:tblDescription@val wp15:webVideoPr@embeddedHtml"
        " o:signatureline@signinginstructions"
        " xml-comment xml-instruction",
    },
)


def is_ordinary(field: str, value: str) -> bool:
    """Whether the value of a field that can give something away is one that says nothing.

    A program wrote it by itself, or it is a web address without an account.
    """
    if field == SIMPLE_CODE:
        return is_harmless_code(value)
    if field == _LINK_TIP:
        return not holds_an_account(value)
    if field.endswith("@href"):
        return meaning_of_link(value) is LinkMeaning.WEB
    return is_written_by_programs(field, value)


# --- The lists that go with comments: authors, dates and replies ---

_HEX: Final = re.compile(r"[0-9A-Fa-f]{8}")
_GUID: Final = re.compile(r"\{[0-9A-Fa-f]{8}(?:-[0-9A-Fa-f]{4}){3}-[0-9A-Fa-f]{12}\}")
_ON_OFF: Final = re.compile(r"0|1|true|false|on|off")
_PROVIDER: Final = re.compile(r"None|AD|Windows Live|PeoplePicker|Teamlab")

_LIST_CONTAINERS, _LIST_CONTAINER_SHAPES = containers(
    "w15:people w15:person w15:presenceInfo w15:commentsEx w15:commentEx"
    " w16cid:commentsIds w16cid:commentId w16cex:commentsExtensible w16cex:commentExtensible"
    " w16cex:extLst w16:ext cr:reactions cr:reaction cr:reactionInfo cr:user"
)
_LIST_SHAPES: Final = {
    # These identify one comment, not who wrote it.
    **dict.fromkeys(
        words(
            "w15:commentEx@paraId w15:commentEx@paraIdParent w16cid:commentId@paraId "
            "w16cid:commentId@durableId w16cex:commentExtensible@durableId"
        ),
        _HEX,
    ),
    "w15:commentEx@done": _ON_OFF,
    "w16cex:commentExtensible@intelligentPlaceholder": _ON_OFF,
    "w15:presenceInfo@providerId": _PROVIDER,
    "cr:user@userProvider": _PROVIDER,
    "w16:ext@uri": _GUID,
}
WORD_COMMENT_FIELDS: Final = (
    TEXT_FIELDS
    | _LIST_CONTAINERS
    | table(
        f"cr:reaction@reactionType {' '.join(_LIST_SHAPES)}",
        {
            _K.PERSON: "w15:person@author cr:user@userName",
            _K.CONTACT: "w15:presenceInfo@userId cr:user@userId",
            _K.TIME: "w16cex:commentExtensible@dateUtc cr:reactionInfo@dateUtc",
        },
    )
)
WORD_COMMENT_SHAPES: Final = _LIST_CONTAINER_SHAPES | _LIST_SHAPES
