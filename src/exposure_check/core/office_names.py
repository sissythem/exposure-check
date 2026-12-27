"""The names that programs give to the parts of an Office file by themselves.

A part means what its type and relationships say, whatever its name is. But a
user can give a part any name, so one that no program gives could be the message.
"""

import re
from collections.abc import Mapping
from types import MappingProxyType
from typing import Final

from exposure_check.core.field_table import words
from exposure_check.core.file_type import FileType

# The names that Office, LibreOffice and the common libraries give to the parts
# we read or call content. Any other name could be the message.
_PROPERTIES: Final = (
    r"docProps/(?:app|core|custom)#\.xml"
    r"|package/services/metadata/core-properties/[0-9a-f]{32}\.psmdcp"
)
_ANY_PROGRAM: Final = rf"{_PROPERTIES}|docProps/thumbnail\.(?:jpe?g|png|emf|wmf)"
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
    r"|richValueRel|rdSupportingPropertyBag(?:Structure)?)#\.xml"
)
_POWERPOINT_PARTS: Final = (
    r"(?:presentation|presProps|viewProps|tableStyles|commentAuthors|authors)#\.xml"
    r"|(?:slides/slide|slideLayouts/slideLayout|slideMasters/slideMaster"
    r"|notesMasters/notesMaster|handoutMasters/handoutMaster|comments/comment)#\.xml"
    r"|comments/modernComment_[0-9A-F]{1,8}_[0-9A-F]{1,8}\.xml"
)


def _pattern(names: str) -> re.Pattern[str]:
    # "#" is the number that tells two parts of one kind apart. A longer one could be a date.
    return re.compile(names.replace("#", "[0-9]{0,4}"), re.IGNORECASE)


def _names(folder: str, parts: str) -> re.Pattern[str]:
    return _pattern(rf"{_ANY_PROGRAM}|{folder}/(?:{_IN_ITS_FOLDER}|{parts})")


_PROPERTY_NAMES: Final = _pattern(_PROPERTIES)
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


def is_properties_name(part: str) -> bool:
    """Whether programs give this name to a part that holds document properties."""
    return _PROPERTY_NAMES.fullmatch(part) is not None


# What programs declare a type for in every file they write, used or not.
USUAL_EXTENSIONS: Final = words(
    "rels xml bin vml png jpg jpeg jpe jfif gif tif tiff bmp dib svg webp "
    "heic avif emf wmf pict pct pcx ico wdp fntdata odttf ttf otf doc docx "
    "docm dot dotx xls xlsx xlsm xlsb ppt pptx pptm sldx sldm vsd vsdx pdf "
    "rtf mp3 mp4 m4a m4v mov avi mpg mpeg wav wma wmv aac aif aiff mid midi "
    "au webm glb sigs psmdcp"
)
