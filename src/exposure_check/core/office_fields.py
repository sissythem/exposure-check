"""What each field of an Office file, and of the ZIP it is in, gives away.

A field is an element, or an attribute as `element@attribute`, with our own
prefix for its namespace. The names are those of ISO/IEC 29500 and of Microsoft's
[MS-XLSX] and [MS-PPTX]. The fields of Word are in `word_fields.py` and `word_settings.py`.

A harmless field here is one of three. An element that only holds others must
be empty. One with a shape, such as an identifier, must have exactly that
shape. Any other must hold a number or a truth value. A field that holds
anything else is named with the unknown ones.
"""

import re
from collections.abc import Mapping
from types import MappingProxyType
from typing import Final

from exposure_check.core.field_table import FieldTable, FileCategoryKey, containers, table, words
from exposure_check.core.file_read import MetadataKind
from exposure_check.core.links import holds_an_account
from exposure_check.core.office_parts import RELATIONSHIPS
from exposure_check.core.word_fields import (
    TEXT_FIELDS,
    WORD_COMMENT_FIELDS,
    WORD_COMMENT_SHAPES,
)
from exposure_check.core.word_settings import SETTING_FIELDS, SETTING_SHAPES

_K = FileCategoryKey

# The target of a link whose type we do not know. The type is named on its own.
OTHER_LINK: Final = "other"
# The target of a link that is an e-mail address.
EMAIL_LINK: Final = "mailto"

_GUID: Final = re.compile(r"\{[0-9A-Fa-f]{8}(?:-[0-9A-Fa-f]{4}){3}-[0-9A-Fa-f]{12}\}")
_NUMBER: Final = re.compile(r"-?[0-9]{1,20}(?:\.[0-9]{1,20})?(?:[eE][+-]?[0-9]{1,3})?")
# The prefixes that Office and LibreOffice let an older program ignore.
_PREFIXES: Final = re.compile(
    r"(?:(?:xr|x|w|wp|p|a|am3d|cx|aink|oel|mv|v|tc|loext|xltc|xcalcf)[0-9]{0,3}(?:ac|r2|cid|cex|se|ex|sdtdh"
    r"|sdtfl|du)?(?:[ \t\r\n]+|$))*"
)


# --- In every part that is read in full ---

_EVERYWHERE: Final = table(
    "xml:space xsi:nil mc:Ignorable xr:uid",
    {_K.FREE_TEXT: "xml:lang xml-comment xml-instruction"},
)
_EVERYWHERE_SHAPES: Final = {
    "xml:space": re.compile(r"preserve|default"),
    "mc:Ignorable": _PREFIXES,
    "xr:uid": _GUID,
}

# --- Document properties ---

_PROPERTY_CONTAINERS, _PROPERTY_CONTAINER_SHAPES = containers(
    "cp:coreProperties ep:Properties op:Properties"
)
_PROPERTIES: Final = (
    _EVERYWHERE
    | _PROPERTY_CONTAINERS
    | table(
        "xsi:type"
        " ep:Pages ep:Words ep:Characters ep:CharactersWithSpaces ep:Lines ep:Paragraphs"
        " ep:Slides ep:Notes ep:HiddenSlides ep:MMClips ep:ScaleCrop ep:LinksUpToDate"
        " ep:SharedDoc ep:HyperlinksChanged ep:DocSecurity"
        " vt:i1 vt:i2 vt:i4 vt:i8 vt:int vt:ui1 vt:ui2 vt:ui4 vt:ui8 vt:uint vt:bool"
        " vt:vector@size vt:vector@baseType vt:array@lBounds vt:array@uBounds"
        " vt:array@baseType op:property@fmtid op:property@pid",
        {
            _K.PERSON: "dc:creator cp:lastModifiedBy ep:Company ep:Manager",
            _K.SOFTWARE: "ep:Application ep:AppVersion",
            _K.FILE_NAME: "ep:Template ep:HyperlinkBase",
            _K.TIME: "dcterms:created dcterms:modified cp:lastPrinted",
            _K.EDIT_HISTORY: "cp:revision cp:version ep:TotalTime",
            _K.IDENTIFIER: "dc:identifier ep:DigSig",
            _K.FREE_TEXT: "dc:title dc:subject dc:description dc:language cp:keywords cp:value"
            " cp:category cp:contentStatus cp:contentType ep:TitlesOfParts ep:HeadingPairs"
            " ep:HLinks ep:PresentationFormat op:property@linkTarget",
        },
    )
)
_PROPERTY_SHAPES: Final = (
    _EVERYWHERE_SHAPES
    | _PROPERTY_CONTAINER_SHAPES
    | {
        "xsi:type": re.compile(r"dcterms:W3CDTF"),
        # The one set of properties that a user can add to.
        "op:property@fmtid": re.compile(r"\{D5CDD505-2E9C-101B-9397-08002B2CF9AE\}", re.IGNORECASE),
        "op:property@pid": re.compile(r"[0-9]{1,10}"),
        "vt:vector@baseType": re.compile(r"variant|lpstr|lpwstr|bstr|date|filetime|bool|u?i[1248]"),
        "vt:array@baseType": re.compile(r"variant|bstr|date|bool|decimal|u?int|u?i[1248]|r[48]|cy"),
    }
)

# --- Comments and their authors ---

_COMMENT_CONTAINERS, _COMMENT_CONTAINER_SHAPES = containers(
    # Excel: old comments, threaded ones, and how the text of both is formatted.
    "x:comments x:authors x:commentList x:comment x:commentPr x:anchor x:rPr x:rPh x:phoneticPr"
    " x:rFont x:charset x:family x:b x:i x:strike x:outline x:shadow x:condense x:extend x:color"
    " x:sz x:u x:vertAlign x:scheme x:extLst x:ext xdr:from xdr:to"
    " mc:AlternateContent mc:Choice mc:Fallback"
    " tc:ThreadedComments tc:threadedComment tc:mentions tc:mention tc:personList tc:person"
    " tc:extLst tc:ext tc2:hyperlink"
    # PowerPoint: old comments, and the newer ones with replies.
    " p:cmAuthorLst p:cmAuthor p:cmLst p:cm p:pos p:extLst p:ext"
    " p15:presenceInfo p15:threadingInfo p15:parentCm"
    " p188:authorLst p188:author p188:cmLst p188:cm p188:pos p188:replyLst p188:reply"
    " p188:unknownAnchor p188:extLst p188:ext"
    " a:bodyPr a:lstStyle a:p a:pPr a:rPr a:endParaRPr a:br a:extLst a:ext"
    " ac:deMkLst ac:spMk ac:picMk ac:graphicFrameMk ac:txMkLst ac:txMk ac:context"
    " pc:docMk pc:sldMk pc:sldMkLst"
)
_FLAGS_AND_NUMBERS: Final = (
    "x:commentPr@colHidden x:commentPr@rowHidden"
    " x:comment@authorId x:comment@shapeId x:commentPr@locked x:commentPr@defaultSize"
    " x:commentPr@print x:commentPr@disabled x:commentPr@autoFill x:commentPr@autoLine"
    " x:commentPr@lockText x:commentPr@justLastX x:commentPr@autoScale x:anchor@moveWithCells"
    " x:anchor@sizeWithCells xdr:col xdr:colOff xdr:row xdr:rowOff x:rPh@sb x:rPh@eb"
    " x:phoneticPr@fontId x:charset@val x:family@val x:b@val x:i@val x:strike@val"
    " x:outline@val x:shadow@val x:condense@val x:extend@val x:color@auto x:color@indexed"
    " x:color@theme x:color@tint x:sz@val"
    " tc:threadedComment@done tc:mention@startIndex tc:mention@length tc2:checksum"
    " tc2:hyperlink@startIndex tc2:hyperlink@length"
    " p:cmAuthor@id p:cmAuthor@lastIdx p:cmAuthor@clrIdx p:cm@authorId p:cm@idx p:pos@x p:pos@y"
    " p15:parentCm@authorId p15:parentCm@idx p188:cm@complete p188:pos@x p188:pos@y"
    " a:rPr@dirty a:rPr@err a:rPr@b a:rPr@i a:rPr@sz a:endParaRPr@dirty a:endParaRPr@sz"
    " ac:spMk@id ac:picMk@id ac:graphicFrameMk@id ac:txMk@cp ac:txMk@len ac:context@len"
    " ac:context@hash pc:sldMk@cId pc:sldMk@sldId"
)
_COMMENT_FIELD_SHAPES: Final = {
    "x:comment@ref": re.compile(r"[A-Za-z]{1,3}[0-9]{1,7}"),
    "tc:threadedComment@ref": re.compile(r"[A-Za-z]{1,3}[0-9]{1,7}"),
    # These identify one comment, not who wrote it.
    **dict.fromkeys(
        words(
            "x:comment@guid tc:threadedComment@id tc:threadedComment@parentId "
            "tc:mention@mentionId p188:cm@id p188:reply@id ac:spMk@creationId "
            "ac:picMk@creationId ac:graphicFrameMk@creationId x:ext@uri tc:ext@uri "
            "p:ext@uri p188:ext@uri a:ext@uri"
        ),
        _GUID,
    ),
    **dict.fromkeys(
        ["tc:person@providerId", "p188:author@providerId", "p15:presenceInfo@providerId"],
        re.compile(r"None|AD|Windows Live|PeoplePicker"),
    ),
    "x:commentPr@textHAlign": re.compile(r"left|center|right|justify|distributed"),
    "x:commentPr@textVAlign": re.compile(r"top|center|bottom|justify|distributed"),
    "x:color@rgb": re.compile(r"[0-9A-Fa-f]{6}(?:[0-9A-Fa-f]{2})?"),
    "x:u@val": re.compile(r"none|(?:single|double)(?:Accounting)?"),
    "x:vertAlign@val": re.compile(r"baseline|superscript|subscript"),
    "x:scheme@val": re.compile(r"none|major|minor"),
    "x:phoneticPr@type": re.compile(r"(?:half|full)widthKatakana|Hiragana|noConversion"),
    "x:phoneticPr@alignment": re.compile(r"noControl|left|center|distributed"),
    "p188:cm@status": re.compile(r"active|resolved|closed"),
    "p188:reply@status": re.compile(r"active|resolved|closed"),
    "mc:Choice@Requires": _PREFIXES,
}
_COMMENTS: Final = (
    _EVERYWHERE
    | _COMMENT_CONTAINERS
    | table(f"{_FLAGS_AND_NUMBERS} {' '.join(_COMMENT_FIELD_SHAPES)}", {})
    | table(
        "",
        {
            _K.PERSON: "x:author tc:person@displayName p:cmAuthor@name p:cmAuthor@initials"
            " p188:author@name p188:author@initials",
            _K.CONTACT: "tc:person@userId p188:author@userId p15:presenceInfo@userId",
            # The bias is the time zone of the computer that the comment was written on.
            _K.TIME: "tc:threadedComment@dT p:cm@dt p15:threadingInfo@timeZoneBias"
            " p188:cm@created p188:reply@created p188:cm@startDate p188:cm@dueDate",
            # One person has the same identifier in every comment, and maybe in every file.
            _K.IDENTIFIER: "tc:person@id tc:threadedComment@personId tc:mention@mentionpersonId"
            " p188:author@id p188:cm@authorId p188:reply@authorId p188:cm@assignedTo",
            _K.FREE_TEXT: "x:text x:commentPr@altText x:rFont@val tc:text tc2:hyperlink@url"
            " p:text p188:txBody p188:cm@title a:rPr@lang a:rPr@altLang a:endParaRPr@lang",
        },
    )
)

# --- The workbook, its sheets and the presentation, of which only these are read ---

# The elements that such a part may start with.
_WORKBOOK_ROOTS, _WORKBOOK_ROOT_SHAPES = containers("x:workbook")
_SHEET_ROOTS, _SHEET_ROOT_SHAPES = containers("x:worksheet x:chartsheet x:dialogsheet")
_PRESENTATION_ROOTS, _PRESENTATION_ROOT_SHAPES = containers("p:presentation")

_WORKBOOK: Final = _WORKBOOK_ROOTS | table(
    "",
    {
        # A personal view of a shared workbook has the name of its user.
        _K.PERSON: "x:fileSharing@userName x:customWorkbookView@name",
        # Excel makes the identifier of a web page from the name of the file.
        _K.FILE_NAME: "x15ac:absPath@url x:webPublishObject@destinationFile"
        " x:webPublishObject@divId",
        _K.IDENTIFIER: "xr:revisionPtr@documentId",
        _K.FREE_TEXT: "x:webPublishObject@title x:webPublishObject@sourceObject"
        " x:definedName@comment x:definedName@description x:definedName@help"
        " x:definedName@statusBar x:definedName@customMenu x:functionGroup@name"
        " x:smartTagType@name x:smartTagType@namespaceUri x:smartTagType@url"
        " xml-comment xml-instruction",
    },
)
# What goes with a link: its tip, a place behind the address, and what the cell showed.
_LINK_TEXTS: Final = words("x:hyperlink@tooltip x:hyperlink@location x:hyperlink@display")
_SHEET: Final = _SHEET_ROOTS | table(
    "",
    {
        # Excel fills in who made or changed a scenario.
        _K.PERSON: "x:scenario@user",
        _K.FILE_NAME: "x:webPublishItem@destinationFile x:webPublishItem@divId x:oleObject@link",
        # The accounts that may edit a range.
        _K.IDENTIFIER: "x:protectedRange@securityDescriptor x:securityDescriptor"
        " x14:protectedRange@securityDescriptor x14:securityDescriptor",
        _K.FREE_TEXT: "x:scenario@name x:scenario@comment x:inputCells@val"
        " x:protectedRange@name x14:protectedRange@name"
        " x:webPublishItem@title x:webPublishItem@sourceObject"
        " x:dataRef@name x:dataRef@sheet x:customProperty@name"
        " x:cellSmartTagPr@key x:cellSmartTagPr@val x:objectPr@altText x:controlPr@altText"
        f" {' '.join(_LINK_TEXTS)}"
        " xml-comment xml-instruction",
    },
)
_PRESENTATION: Final = _PRESENTATION_ROOTS | table(
    "", {_K.FREE_TEXT: "p14:section@name p:custShow@name xml-comment xml-instruction"}
)

# PowerPoint gives this name to the first section by itself.
_DEFAULT_SECTION: Final = ("p14:section@name", "Default Section")


def is_ordinary_content(field: str, value: str) -> bool:
    """Whether a field of a workbook, sheet or presentation has a value that says nothing."""
    if field in _LINK_TEXTS:
        return not holds_an_account(value)
    return (field, value) == _DEFAULT_SECTION


# --- The package: its content types and relationships ---

_PACKAGE_CONTAINERS, _PACKAGE_CONTAINER_SHAPES = containers(
    "ct:Types ct:Default ct:Override rel:Relationships rel:Relationship"
)
_PACKAGE: Final = _PACKAGE_CONTAINERS | table(
    "rel:Relationship@Id", {_K.FREE_TEXT: "xml-comment xml-instruction"}
)

OFFICE_FIELDS: Final[Mapping[MetadataKind, FieldTable]] = MappingProxyType(
    {
        MetadataKind.OFFICE_PROPERTY: _PROPERTIES,
        # Any name goes here, as a user makes it up. `MADE_UP_NAMES` has the category.
        MetadataKind.CUSTOM_PROPERTY: {},
        MetadataKind.COMMENT: _COMMENTS | WORD_COMMENT_FIELDS,
        MetadataKind.DOCUMENT: TEXT_FIELDS,
        MetadataKind.SETTING: _EVERYWHERE | SETTING_FIELDS,
        MetadataKind.WORKBOOK: _WORKBOOK,
        MetadataKind.SHEET: _SHEET,
        MetadataKind.PRESENTATION: _PRESENTATION,
        MetadataKind.LINK: table(
            "",
            {_K.FILE_NAME: " ".join([*RELATIONSHIPS, OTHER_LINK]), _K.CONTACT: EMAIL_LINK},
        ),
        # No field: only a part whose name no program gives by itself is handed out.
        MetadataKind.PART: {},
        MetadataKind.PACKAGE: _PACKAGE,
        MetadataKind.ZIP: table("", {_K.TIME: "date", _K.FREE_TEXT: "comment entry/comment"}),
    }
)

# Kinds whose field names are data, and what every one of them gives away.
MADE_UP_NAMES: Final[Mapping[MetadataKind, FileCategoryKey]] = MappingProxyType(
    {MetadataKind.CUSTOM_PROPERTY: _K.FREE_TEXT}
)


def _shapes_of(kind: MetadataKind) -> dict[str, re.Pattern[str]]:
    match kind:
        case MetadataKind.OFFICE_PROPERTY:
            shapes = _PROPERTY_SHAPES
        case MetadataKind.COMMENT:
            shapes = (
                _EVERYWHERE_SHAPES
                | _COMMENT_CONTAINER_SHAPES
                | _COMMENT_FIELD_SHAPES
                | WORD_COMMENT_SHAPES
            )
        case MetadataKind.SETTING:
            shapes = _EVERYWHERE_SHAPES | SETTING_SHAPES
        case MetadataKind.WORKBOOK:
            shapes = _WORKBOOK_ROOT_SHAPES
        case MetadataKind.SHEET:
            shapes = _SHEET_ROOT_SHAPES
        case MetadataKind.PRESENTATION:
            shapes = _PRESENTATION_ROOT_SHAPES
        case MetadataKind.PACKAGE:
            shapes = _PACKAGE_CONTAINER_SHAPES | {
                # Office, LibreOffice and the common libraries number them, or use hex digits.
                "rel:Relationship@Id": re.compile(
                    r"(?:rId|Id|rel|R)[0-9]{1,6}|R[0-9a-fA-F]{15,32}|rId[0-9]{1,6}_[0-9]{1,6}"
                    # What openpyxl calls the two parts that hold a sheet's comments.
                    r"|comments|anysvml"
                )
            }
        case _:
            shapes = {}
    return shapes


# What a harmless field of an Office file must look like. A field with no other
# shape holds a number or a truth value.
SHAPES: Final[Mapping[MetadataKind, Mapping[str, re.Pattern[str]]]] = MappingProxyType(
    {
        kind: MappingProxyType(
            {
                name: re.compile(f"{_NUMBER.pattern}|true|false")
                for name, key in fields.items()
                if key is None
            }
            | _shapes_of(kind)
        )
        for kind, fields in OFFICE_FIELDS.items()
    }
)
