"""What each part of an Office file is, by its content type and by the relationships that reach it.

The content types and relationships are those of ISO/IEC 29500 and of the Open
XML SDK's data files, with a few that LibreOffice and other programs write. A
type that is not here raises, and the caller names it as not checked. So a
type whose content we are not sure of is left out on purpose.
"""

import re
from collections.abc import Mapping
from enum import StrEnum
from types import MappingProxyType
from typing import Final

from exposure_check.core.field_table import words
from exposure_check.core.file_read import ReadGap
from exposure_check.core.file_type import FileType


class PartReading(StrEnum):
    """How a part is read."""

    # Every text and attribute: document properties, comments and their authors.
    FIELDS = "fields"
    WORKBOOK = "workbook"
    SLIDE = "slide"
    # A picture of the first page. It is a finding, and its own metadata is not read.
    PREVIEW = "preview"


# None is content: what a reader of the document sees, and how it is laid out.
type PartMeaning = PartReading | ReadGap | None


class UnknownPartError(LookupError):
    """The table does not have the type. The message is fixed: a file can make up a type."""

    def __init__(self) -> None:
        super().__init__("The type of the part is not in the table.")


_READ = PartReading.FIELDS
_OPEN_XML: Final = "application/vnd.openxmlformats-officedocument."
_MS_EXCEL: Final = "application/vnd.ms-excel."
_MS_POWERPOINT: Final = "application/vnd.ms-powerpoint."
_MS_WORD: Final = "application/vnd.ms-word."
_MS_OFFICE: Final = "application/vnd.ms-office."

RELATIONSHIPS_TYPE: Final = "application/vnd.openxmlformats-package.relationships+xml"
OPEN_DOCUMENT_TYPE: Final = "application/vnd.oasis.opendocument"
BINARY_WORKBOOK_TYPE: Final = f"{_MS_EXCEL}sheet.binary.macroenabled.main"

# All keys are in lower case: a content type means the same in any mix of capitals.
MAIN_TYPES: Final[Mapping[str, FileType]] = MappingProxyType(
    {
        f"{_OPEN_XML}wordprocessingml.document.main+xml": FileType.WORD,
        f"{_OPEN_XML}wordprocessingml.template.main+xml": FileType.WORD,
        f"{_MS_WORD}document.macroenabled.main+xml": FileType.WORD,
        f"{_MS_WORD}template.macroenabledtemplate.main+xml": FileType.WORD,
        f"{_OPEN_XML}spreadsheetml.sheet.main+xml": FileType.EXCEL,
        f"{_OPEN_XML}spreadsheetml.template.main+xml": FileType.EXCEL,
        f"{_MS_EXCEL}sheet.macroenabled.main+xml": FileType.EXCEL,
        f"{_MS_EXCEL}template.macroenabled.main+xml": FileType.EXCEL,
        f"{_MS_EXCEL}addin.macroenabled.main+xml": FileType.EXCEL,
        BINARY_WORKBOOK_TYPE: FileType.EXCEL,
        f"{_OPEN_XML}presentationml.presentation.main+xml": FileType.POWERPOINT,
        f"{_OPEN_XML}presentationml.template.main+xml": FileType.POWERPOINT,
        f"{_OPEN_XML}presentationml.slideshow.main+xml": FileType.POWERPOINT,
        f"{_MS_POWERPOINT}presentation.macroenabled.main+xml": FileType.POWERPOINT,
        f"{_MS_POWERPOINT}template.macroenabled.main+xml": FileType.POWERPOINT,
        f"{_MS_POWERPOINT}slideshow.macroenabled.main+xml": FileType.POWERPOINT,
        f"{_MS_POWERPOINT}addin.macroenabled.main+xml": FileType.POWERPOINT,
    }
)


def _main_meaning(content_type: str, file_type: FileType) -> PartMeaning:
    if content_type == BINARY_WORKBOOK_TYPE:
        return ReadGap.BINARY_WORKBOOK
    match file_type:
        case FileType.WORD:
            return ReadGap.WORD_REVISIONS
        case FileType.EXCEL:
            return PartReading.WORKBOOK
        case _:
            return None


type _Rows = list[tuple[str, PartMeaning]]


def _rows(meaning: PartMeaning, names: str, *, before: str = "", after: str = "") -> _Rows:
    return [(f"{before}{name}{after}", meaning) for name in names.split()]


def _table(*groups: _Rows) -> Mapping[str, PartMeaning]:
    rows = [row for group in groups for row in group]
    table = dict(rows)
    if len(table) != len(rows):
        message = "A type is in the table twice."
        raise ValueError(message)
    return MappingProxyType(table)


def _lowered(*groups: _Rows) -> Mapping[str, PartMeaning]:
    return _table([(name.lower(), meaning) for group in groups for name, meaning in group])


CONTENT_TYPES: Final[Mapping[str, PartMeaning]] = _lowered(
    [(name, _main_meaning(name, file_type)) for name, file_type in MAIN_TYPES.items()],
    # The type says no more than "XML". What it is comes from the relationship.
    _rows(None, f"application/xml text/xml {RELATIONSHIPS_TYPE}"),
    _rows(_READ, "application/vnd.openxmlformats-package.core-properties+xml"),
    _rows(_READ, "extended-properties custom-properties", before=_OPEN_XML, after="+xml"),
    # Excel.
    _rows(_READ, "spreadsheetml.comments", before=_OPEN_XML, after="+xml"),
    _rows(_READ, "threadedcomments person", before=_MS_EXCEL, after="+xml"),
    _rows(
        None,
        "worksheet chartsheet dialogsheet sharedStrings styles calcChain sheetMetadata table"
        " tableSingleCells pivotTable",
        before=f"{_OPEN_XML}spreadsheetml.",
        after="+xml",
    ),
    _rows(
        None,
        "slicer timeline wsSortMap featurepropertybag rdarray rdrichvalue rdrichvaluestructure"
        " rdrichvaluetypes rdsupportingpropertybag rdsupportingpropertybagstructure richstyles",
        before=_MS_EXCEL,
        after="+xml",
    ),
    _rows(
        ReadGap.COPIED_DATA,
        "pivotCacheDefinition pivotCacheRecords",
        before=f"{_OPEN_XML}spreadsheetml.",
        after="+xml",
    ),
    _rows(ReadGap.COPIED_DATA, "slicerCache timelineCache", before=_MS_EXCEL, after="+xml"),
    _rows(
        ReadGap.DATA_CONNECTIONS,
        "connections externalLink queryTable volatileDependencies",
        before=f"{_OPEN_XML}spreadsheetml.",
        after="+xml",
    ),
    _rows(ReadGap.DATA_CONNECTIONS, "rdrichvaluewebimage", before=_MS_EXCEL, after="+xml"),
    _rows(
        ReadGap.SHARED_HISTORY,
        "revisionHeaders revisionLog userNames",
        before=f"{_OPEN_XML}spreadsheetml.",
        after="+xml",
    ),
    _rows(ReadGap.SHARED_HISTORY, "documenttasks", before=_MS_OFFICE, after="+xml"),
    # What PowerPoint keeps for people who edit together. No list of parts has these two.
    _rows(ReadGap.SHARED_HISTORY, "changesinfo revisioninfo", before=_MS_POWERPOINT, after="+xml"),
    # The parts of an .xlsb file, from [MS-XLSB].
    _rows(
        ReadGap.BINARY_WORKBOOK,
        "worksheet chartsheet dialogsheet sharedStrings styles calcChain sheetMetadata table"
        " tableSingleCells pivotTable pivotCacheDefinition pivotCacheRecords connections"
        " externalLink queryTable volatileDependencies revisionHeaders revisionLog userNames"
        " comments binIndexWs binIndexMs",
        before=_MS_EXCEL,
    ),
    # PowerPoint.
    _rows(_READ, "comments commentAuthors", before=f"{_OPEN_XML}presentationml.", after="+xml"),
    _rows(_READ, "comments authors", before=_MS_POWERPOINT, after="+xml"),
    _rows(PartReading.SLIDE, "presentationml.slide", before=_OPEN_XML, after="+xml"),
    _rows(
        None,
        "slideLayout slideMaster notesMaster handoutMaster presProps viewProps tableStyles",
        before=f"{_OPEN_XML}presentationml.",
        after="+xml",
    ),
    _rows(ReadGap.SPEAKER_NOTES, "presentationml.notesSlide", before=_OPEN_XML, after="+xml"),
    _rows(ReadGap.ADD_IN_DATA, "presentationml.tags", before=_OPEN_XML, after="+xml"),
    _rows(
        ReadGap.DATA_CONNECTIONS, "presentationml.slideUpdateInfo", before=_OPEN_XML, after="+xml"
    ),
    # Word. Piece 9 of the plan reads these.
    _rows(
        ReadGap.WORD_REVISIONS,
        "document.glossary styles settings webSettings fontTable numbering footnotes endnotes"
        " header footer comments commentsExtended commentsExtensible commentsIds people",
        before=f"{_OPEN_XML}wordprocessingml.",
        after="+xml",
    ),
    _rows(ReadGap.WORD_REVISIONS, "stylesWithEffects", before=_MS_WORD, after="+xml"),
    # All three.
    _rows(
        None,
        "theme themeOverride drawing drawingml.chart drawingml.chartshapes"
        " drawingml.diagramColors drawingml.diagramData drawingml.diagramLayout"
        " drawingml.diagramStyle",
        before=_OPEN_XML,
        after="+xml",
    ),
    _rows(
        None,
        "chartcolorstyle chartstyle chartex drawingml.diagramDrawing",
        before=_MS_OFFICE,
        after="+xml",
    ),
    _rows(None, "vmlDrawing", before=_OPEN_XML),
    _rows(
        ReadGap.MACROS,
        f"{_MS_OFFICE}vbaProject {_MS_OFFICE}vbaProjectSignature {_MS_OFFICE}activeX"
        f" {_MS_OFFICE}activeX+xml {_MS_EXCEL}controlproperties+xml {_MS_EXCEL}macrosheet+xml"
        f" {_MS_EXCEL}intlmacrosheet+xml {_MS_EXCEL}macrosheet {_MS_EXCEL}intlmacrosheet"
        f" {_MS_EXCEL}attachedToolbars {_MS_WORD}attachedToolbars {_MS_WORD}vbaData+xml"
        f" {_MS_WORD}keyMapCustomizations+xml",
    ),
    _rows(ReadGap.CUSTOM_XML, "customXmlProperties", before=_OPEN_XML, after="+xml"),
    _rows(
        ReadGap.ADD_IN_DATA,
        f"{_MS_OFFICE}webextension+xml {_MS_OFFICE}webextensiontaskpanes+xml"
        f" {_MS_EXCEL}customDataProperties+xml application/binary",
    ),
    _rows(
        ReadGap.PRINTER_SETTINGS,
        "spreadsheetml.printerSettings wordprocessingml.printerSettings"
        " presentationml.printerSettings",
        before=_OPEN_XML,
    ),
    _rows(ReadGap.SENSITIVITY_LABELS, "classificationlabels", before=_MS_OFFICE, after="+xml"),
    _rows(
        ReadGap.SIGNATURES,
        "digital-signature-origin digital-signature-xmlsignature+xml digital-signature-certificate",
        before="application/vnd.openxmlformats-package.",
    ),
    _rows(
        ReadGap.EMBEDDED_FILES,
        "oleObject package obfuscatedFont wordprocessingml.document wordprocessingml.template"
        " spreadsheetml.sheet spreadsheetml.template presentationml.presentation"
        " presentationml.template presentationml.slideshow presentationml.slide",
        before=_OPEN_XML,
    ),
    _rows(
        ReadGap.EMBEDDED_FILES,
        f"application/msword application/vnd.ms-excel application/vnd.ms-powerpoint"
        f" application/vnd.visio application/pdf application/rtf"
        f" {_MS_WORD}document.macroEnabled.12 {_MS_EXCEL}sheet.macroEnabled.12"
        f" {_MS_EXCEL}sheet.binary.macroEnabled.12 {_MS_POWERPOINT}presentation.macroEnabled.12"
        f" {_MS_POWERPOINT}slide.macroEnabled.12 application/x-fontdata application/x-font-ttf"
        " application/x-font-otf font/ttf font/otf",
    ),
    _rows(
        ReadGap.MEDIA,
        "png x-png jpeg jpg pjpeg gif tiff bmp x-ms-bmp svg svg+xml webp heic avif emf x-emf wmf"
        " x-wmf pict x-pict x-pcx x-icon vnd.ms-photo",
        before="image/",
    ),
    _rows(
        ReadGap.MEDIA,
        "mpeg mp3 mp4 x-m4a aac wav x-wav aiff x-aiff midi mid basic x-ms-wma unknown",
        before="audio/",
    ),
    _rows(
        ReadGap.MEDIA,
        "mp4 mpeg mpg avi x-msvideo msvideo quicktime x-ms-wmv x-ms-asf x-m4v webm unknown",
        before="video/",
    ),
    _rows(ReadGap.MEDIA, "model/gltf-binary"),
)

# Transitional and Strict addresses, and Microsoft's own. In lower case: some
# versions of Office write "officedocument".
_ADDRESSES: Final = (
    ("http://schemas.openxmlformats.org/officedocument/2006/relationships/", ""),
    ("http://schemas.openxmlformats.org/package/2006/relationships/", ""),
    ("http://purl.oclc.org/ooxml/officedocument/relationships/", ""),
    ("http://schemas.microsoft.com/office/", "ms:"),
)
# Strict Open XML writes these two in another way.
_OTHER_NAMES: Final = {
    "extendedproperties": "extended-properties",
    "customproperties": "custom-properties",
}

HYPERLINK: Final = "hyperlink"
MAIN_PART: Final = "officeDocument"

# By the last part of the address. `ms:` is Microsoft's.
RELATIONSHIPS: Final[Mapping[str, PartMeaning]] = _table(
    _rows(
        _READ,
        "metadata/core-properties extended-properties custom-properties comments commentAuthors"
        " ms:2017/10/relationships/threadedComment ms:2017/10/relationships/person"
        " ms:2018/10/relationships/authors ms:2018/10/relationships/comments",
    ),
    _rows(PartReading.PREVIEW, "metadata/thumbnail"),
    _rows(PartReading.SLIDE, "slide"),
    _rows(
        None,
        f"{MAIN_PART} {HYPERLINK} worksheet chartsheet dialogsheet sharedStrings styles calcChain"
        " sheetMetadata table tableSingleCells pivotTable theme themeOverride drawing chart"
        " chartUserShapes diagramColors diagramData diagramLayout diagramQuickStyle vmlDrawing"
        " slideLayout slideMaster notesMaster handoutMaster presProps viewProps tableStyles"
        " settings webSettings fontTable numbering footnotes endnotes header footer"
        " ms:2007/relationships/diagramDrawing ms:2007/relationships/slicer"
        " ms:2011/relationships/timeline ms:2011/relationships/chartColorStyle"
        " ms:2011/relationships/chartStyle ms:2014/relationships/chartEx"
        " ms:2006/relationships/wsSortMap ms:2007/relationships/stylesWithEffects"
        " ms:2022/11/relationships/FeaturePropertyBag ms:2017/06/relationships/rdArray"
        " ms:2017/06/relationships/rdRichValue ms:2017/06/relationships/rdRichValueStructure"
        " ms:2017/06/relationships/rdRichValueTypes"
        " ms:2017/06/relationships/rdSupportingPropertyBag"
        " ms:2017/06/relationships/rdSupportingPropertyBagStructure"
        " ms:2017/06/relationships/richStyles",
    ),
    # Only ever outside the file, so the link itself is all there is.
    _rows(
        None,
        "attachedTemplate frame subDocument transform externalLinkPath"
        " ms:2006/relationships/xlExternalLinkPath/xlPathMissing"
        " ms:2006/relationships/xlExternalLinkPath/xlStartup"
        " ms:2006/relationships/xlExternalLinkPath/xlAlternateStartup"
        " ms:2006/relationships/xlExternalLinkPath/xlLibrary",
    ),
    _rows(
        ReadGap.WORD_REVISIONS,
        "glossaryDocument ms:2011/relationships/commentsExtended"
        " ms:2018/08/relationships/commentsExtensible ms:2016/09/relationships/commentsIds"
        " ms:2011/relationships/people",
    ),
    _rows(ReadGap.SPEAKER_NOTES, "notesSlide"),
    _rows(
        ReadGap.MEDIA,
        "image audio video ms:2007/relationships/media ms:2007/relationships/hdphoto"
        " ms:2017/06/relationships/model3d",
    ),
    _rows(ReadGap.EMBEDDED_FILES, "oleObject package aFChunk font"),
    _rows(
        ReadGap.MACROS,
        "control ctrlProp ms:2006/relationships/activeXControlBinary"
        " ms:2006/relationships/vbaProject ms:2006/relationships/vbaProjectSignature"
        " ms:2014/relationships/vbaProjectSignatureAgile"
        " ms:2020/07/relationships/vbaProjectSignatureV3 ms:2006/relationships/wordVbaData"
        " ms:2006/relationships/xlMacrosheet ms:2006/relationships/xlIntlMacrosheet"
        " ms:2006/relationships/attachedToolbars ms:2006/relationships/keyMapCustomizations",
    ),
    _rows(ReadGap.CUSTOM_XML, "customXml customXmlProps xmlMaps"),
    _rows(
        ReadGap.ADD_IN_DATA,
        "tags customProperty ms:2007/relationships/customData"
        " ms:2007/relationships/customDataProps ms:2011/relationships/webextension"
        " ms:2011/relationships/webextensiontaskpanes ms:2006/relationships/ui/extensibility"
        " ms:2007/relationships/ui/extensibility ms:2006/relationships/ui/userCustomization",
    ),
    _rows(
        ReadGap.COPIED_DATA,
        "pivotCacheDefinition pivotCacheRecords ms:2007/relationships/slicerCache"
        " ms:2011/relationships/timelineCache",
    ),
    _rows(
        ReadGap.DATA_CONNECTIONS,
        "connections externalLink queryTable volatileDependencies slideUpdateInfo recipientData"
        " mailMergeSource mailMergeHeaderSource ms:2020/07/relationships/rdRichValueWebImage",
    ),
    _rows(
        ReadGap.SHARED_HISTORY,
        "revisionHeaders revisionLog usernames ms:2019/05/relationships/documenttasks"
        " ms:2016/11/relationships/changesInfo ms:2015/10/relationships/revisionInfo",
    ),
    _rows(ReadGap.PRINTER_SETTINGS, "printerSettings"),
    _rows(
        ReadGap.SIGNATURES,
        "digital-signature/origin digital-signature/signature digital-signature/certificate",
    ),
    _rows(ReadGap.SENSITIVITY_LABELS, "ms:2020/02/relationships/classificationlabels"),
)

_BY_LOWERED_NAME: Final = {name.lower(): name for name in RELATIONSHIPS}

# The same relationship serves Word's comments, which piece 9 of the plan reads.
_COMMENTS: Final = "comments"


def meaning_of_content_type(content_type: str) -> PartMeaning:
    """Raises `UnknownPartError` for a type that is not in the table."""
    return _meaning(CONTENT_TYPES, content_type.lower())


def meaning_of_relationship(name: str, file_type: FileType) -> PartMeaning:
    """What a part is that a relationship of this name leads to. Raises `UnknownPartError`."""
    if name == _COMMENTS and file_type is FileType.WORD:
        return ReadGap.WORD_REVISIONS
    return _meaning(RELATIONSHIPS, name)


def _meaning(table: Mapping[str, PartMeaning], name: str) -> PartMeaning:
    if name in table:
        return table[name]
    raise UnknownPartError


def relationship_name(address: str) -> str:
    """The short name of a relationship's type, or the address as it is when it is not ours."""
    lowered = address.lower()
    for start, prefix in _ADDRESSES:
        if lowered.startswith(start):
            name = lowered.removeprefix(start)
            name = prefix + _OTHER_NAMES.get(name, name)
            return _BY_LOWERED_NAME.get(name, address)
    return address


# The names that Office, LibreOffice and the common libraries give to the parts
# we read or call content. Any other name could be the message.
_ANY_PROGRAM: Final = (
    r"docProps/(?:app|core|custom)#\.xml"
    r"|docProps/thumbnail\.(?:jpe?g|png|emf|wmf)"
    r"|package/services/metadata/core-properties/[0-9a-f]{32}\.psmdcp"
)
_IN_ITS_FOLDER: Final = (
    r"theme/theme(?:Override)?#\.xml"
    r"|charts/(?:chart|chartEx|style|colors)#\.xml"
    r"|(?:diagrams|graphics)/(?:data|layout|quickStyle|colors|drawing)#\.xml"
    r"|drawings/(?:drawing#\.xml|(?:vmlDrawing|commentsDrawing|legacyDrawing)#\.vml)"
)
_WORD_PARTS: Final = (
    r"(?:glossary/)?(?:document|styles|stylesWithEffects|settings|webSettings|fontTable"
    r"|numbering|footnotes|endnotes|header|footer|comments|commentsExtended"
    r"|commentsExtensible|commentsIds|people)#\.xml"
)
_EXCEL_PARTS: Final = (
    r"(?:workbook|styles|sharedStrings|calcChain|metadata|comments)#\.xml"
    r"|comments/comment#\.xml|persons/person#\.xml"
    r"|threadedComments/threadedComment#\.xml"
    r"|(?:worksheets|chartsheets|dialogsheets)/(?:sheet|wsSortMap)#\.xml"
    r"|tables/(?:table|tableSingleCells)#\.xml|pivotTables/pivotTable#\.xml"
    r"|slicers/slicer#\.xml|timelines/timeline#\.xml"
    r"|featurePropertyBag/featurePropertyBag#\.xml"
    r"|richData/(?:rdarray|richStyles|rdRichValue(?:Structure|Types)?"
    r"|rdSupportingPropertyBag(?:Structure)?)#\.xml"
)
_POWERPOINT_PARTS: Final = (
    r"(?:presentation|presProps|viewProps|tableStyles|commentAuthors|authors)#\.xml"
    r"|(?:slides/slide|slideLayouts/slideLayout|slideMasters/slideMaster"
    r"|notesMasters/notesMaster|handoutMasters/handoutMaster|comments/comment)#\.xml"
    r"|comments/modernComment_[0-9A-F]{1,8}_[0-9A-F]{1,8}\.xml"
)


def _names(folder: str, parts: str) -> re.Pattern[str]:
    names = rf"{_ANY_PROGRAM}|{folder}/(?:{_IN_ITS_FOLDER}|{parts})"
    # "#" is the number that tells two parts of one kind apart.
    return re.compile(names.replace("#", "[0-9]{0,6}"), re.IGNORECASE)


_PART_NAMES: Final[Mapping[FileType, re.Pattern[str]]] = MappingProxyType(
    {
        FileType.WORD: _names("word", _WORD_PARTS),
        FileType.EXCEL: _names("xl", _EXCEL_PARTS),
        FileType.POWERPOINT: _names("ppt", _POWERPOINT_PARTS),
    }
)


def is_usual_name(part: str, file_type: FileType) -> bool:
    """Whether a program gives this name to a part of this type of file by itself."""
    return _PART_NAMES[file_type].fullmatch(part) is not None


# What programs declare a type for in every file they write, used or not.
USUAL_EXTENSIONS: Final = words(
    "rels xml bin vml png jpg jpeg jpe jfif gif tif tiff bmp dib svg webp "
    "heic avif emf wmf pict pct pcx ico wdp fntdata odttf ttf otf doc docx "
    "docm dot dotx xls xlsx xlsm xlsb ppt pptx pptm sldx sldm vsd vsdx pdf "
    "rtf mp3 mp4 m4a m4v mov avi mpg mpeg wav wma wmv aac aif aiff mid midi "
    "au webm glb sigs psmdcp"
)
