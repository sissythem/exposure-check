"""Our own prefix for each namespace that Office, LibreOffice and others write.

A file may bind any prefix to any namespace, so these are ours. The Strict form
of a namespace means the same as the usual one. In the text of a Word document
an element from a namespace that is not here is named as not checked.
"""

from collections.abc import Mapping
from types import MappingProxyType
from typing import Final

from exposure_check.adapters.xml_reader import short_name

_OPEN_XML: Final = "http://schemas.openxmlformats.org/"
_STRICT: Final = "http://purl.oclc.org/ooxml/"
_MICROSOFT: Final = "http://schemas.microsoft.com/office/"
_VML: Final = "urn:schemas-microsoft-com:"

_EVERYWHERE: Final = {
    "http://www.w3.org/XML/1998/namespace": "xml",
    "http://www.w3.org/2001/XMLSchema-instance": "xsi",
    f"{_OPEN_XML}markup-compatibility/2006": "mc",
    f"{_OPEN_XML}package/2006/content-types": "ct",
    f"{_OPEN_XML}package/2006/relationships": "rel",
    f"{_OPEN_XML}package/2006/metadata/core-properties": "cp",
    "http://purl.org/dc/elements/1.1/": "dc",
    "http://purl.org/dc/terms/": "dcterms",
    f"{_OPEN_XML}officeDocument/2006/extended-properties": "ep",
    f"{_STRICT}officeDocument/extendedProperties": "ep",
    f"{_OPEN_XML}officeDocument/2006/custom-properties": "op",
    f"{_STRICT}officeDocument/customProperties": "op",
    f"{_OPEN_XML}officeDocument/2006/docPropsVTypes": "vt",
    f"{_STRICT}officeDocument/docPropsVTypes": "vt",
    f"{_OPEN_XML}officeDocument/2006/relationships": "r",
    f"{_STRICT}officeDocument/relationships": "r",
}
_EXCEL_AND_POWERPOINT: Final = {
    f"{_OPEN_XML}spreadsheetml/2006/main": "x",
    f"{_STRICT}spreadsheetml/main": "x",
    f"{_OPEN_XML}drawingml/2006/spreadsheetDrawing": "xdr",
    f"{_STRICT}drawingml/spreadsheetDrawing": "xdr",
    f"{_OPEN_XML}presentationml/2006/main": "p",
    f"{_STRICT}presentationml/main": "p",
    f"{_MICROSOFT}spreadsheetml/2009/9/main": "x14",
    f"{_MICROSOFT}spreadsheetml/2010/11/ac": "x15ac",
    f"{_MICROSOFT}spreadsheetml/2014/revision": "xr",
    f"{_MICROSOFT}spreadsheetml/2018/threadedcomments": "tc",
    f"{_MICROSOFT}spreadsheetml/2020/threadedcomments2": "tc2",
    f"{_MICROSOFT}powerpoint/2010/main": "p14",
    f"{_MICROSOFT}powerpoint/2012/main": "p15",
    f"{_MICROSOFT}powerpoint/2018/8/main": "p188",
    f"{_MICROSOFT}drawing/2013/main/command": "ac",
    f"{_MICROSOFT}powerpoint/2013/main/command": "pc",
}
_WORD: Final = {
    f"{_OPEN_XML}wordprocessingml/2006/main": "w",
    f"{_STRICT}wordprocessingml/main": "w",
    f"{_MICROSOFT}word/2006/wordml": "wne",
    f"{_MICROSOFT}word/2010/wordml": "w14",
    f"{_MICROSOFT}word/2012/wordml": "w15",
    f"{_MICROSOFT}word/2015/wordml/symex": "w16se",
    f"{_MICROSOFT}word/2016/wordml/cid": "w16cid",
    f"{_MICROSOFT}word/2018/wordml": "w16",
    f"{_MICROSOFT}word/2018/wordml/cex": "w16cex",
    f"{_MICROSOFT}word/2020/wordml/sdtdatahash": "w16sdtdh",
    f"{_MICROSOFT}word/2023/wordml/word16du": "w16du",
    f"{_MICROSOFT}word/2024/wordml/sdtformatlock": "w16sdtfl",
    f"{_MICROSOFT}comments/2020/reactions": "cr",
    f"{_OPEN_XML}officeDocument/2006/math": "m",
    f"{_STRICT}officeDocument/math": "m",
    f"{_OPEN_XML}schemaLibrary/2006/main": "sl",
    f"{_STRICT}schemaLibrary/main": "sl",
    "http://schemas.libreoffice.org/": "loext",
    "urn:org:documentfoundation:names:experimental:office:xmlns:loext:1.0": "loext",
}
_DRAWINGS: Final = {
    f"{_OPEN_XML}drawingml/2006/main": "a",
    f"{_STRICT}drawingml/main": "a",
    f"{_OPEN_XML}drawingml/2006/wordprocessingDrawing": "wp",
    f"{_STRICT}drawingml/wordprocessingDrawing": "wp",
    f"{_OPEN_XML}drawingml/2006/picture": "pic",
    f"{_STRICT}drawingml/picture": "pic",
    f"{_OPEN_XML}drawingml/2006/chart": "c",
    f"{_STRICT}drawingml/chart": "c",
    f"{_OPEN_XML}drawingml/2006/chartDrawing": "cdr",
    f"{_STRICT}drawingml/chartDrawing": "cdr",
    f"{_OPEN_XML}drawingml/2006/diagram": "dgm",
    f"{_STRICT}drawingml/diagram": "dgm",
    f"{_OPEN_XML}drawingml/2006/lockedCanvas": "lc",
    f"{_STRICT}drawingml/lockedCanvas": "lc",
    f"{_OPEN_XML}drawingml/2006/compatibility": "comp",
    f"{_MICROSOFT}word/2010/wordprocessingCanvas": "wpc",
    f"{_MICROSOFT}word/2010/wordprocessingDrawing": "wp14",
    f"{_MICROSOFT}word/2010/wordprocessingGroup": "wpg",
    f"{_MICROSOFT}word/2010/wordprocessingInk": "wpi",
    f"{_MICROSOFT}word/2010/wordprocessingShape": "wps",
    f"{_MICROSOFT}word/2012/wordprocessingDrawing": "wp15",
    f"{_MICROSOFT}drawing/2007/8/2/chart": "c14",
    f"{_MICROSOFT}drawing/2008/diagram": "dsp",
    f"{_MICROSOFT}drawing/2010/main": "a14",
    f"{_MICROSOFT}drawing/2010/picture": "pic14",
    f"{_MICROSOFT}drawing/2010/slicer": "sle",
    f"{_MICROSOFT}drawing/2010/diagram": "dgm14",
    f"{_MICROSOFT}drawing/2012/chart": "c15",
    f"{_MICROSOFT}drawing/2012/main": "a15",
    f"{_MICROSOFT}drawing/2012/timeslicer": "tsle",
    f"{_MICROSOFT}drawing/2014/chart": "c16",
    f"{_MICROSOFT}drawing/2014/chart/ac": "c16ac",
    f"{_MICROSOFT}drawing/2017/03/chart": "c16r3",
    f"{_MICROSOFT}drawing/2015/06/chart": "c16r2",
    f"{_MICROSOFT}drawing/2014/chartex": "cx",
    f"{_MICROSOFT}drawing/2015/9/8/chartex": "cx1",
    f"{_MICROSOFT}drawing/2015/10/21/chartex": "cx2",
    f"{_MICROSOFT}drawing/2016/5/9/chartex": "cx3",
    f"{_MICROSOFT}drawing/2016/5/10/chartex": "cx4",
    f"{_MICROSOFT}drawing/2016/5/11/chartex": "cx5",
    f"{_MICROSOFT}drawing/2016/5/12/chartex": "cx6",
    f"{_MICROSOFT}drawing/2016/5/13/chartex": "cx7",
    f"{_MICROSOFT}drawing/2016/5/14/chartex": "cx8",
    f"{_MICROSOFT}drawing/2014/main": "a16",
    f"{_MICROSOFT}drawing/2016/11/main": "a1611",
    f"{_MICROSOFT}drawing/2016/12/diagram": "dgm1612",
    f"{_MICROSOFT}drawing/2016/ink": "aink",
    f"{_MICROSOFT}drawing/2016/SVG/main": "asvg",
    f"{_MICROSOFT}drawing/2017/decorative": "adec",
    f"{_MICROSOFT}drawing/2017/model3d": "am3d",
    f"{_MICROSOFT}drawing/2018/animation": "aanim",
    f"{_MICROSOFT}drawing/2018/animation/model3d": "a3danim",
    f"{_MICROSOFT}drawing/2018/hyperlinkcolor": "ahyp",
    f"{_MICROSOFT}drawing/2018/sketchyshapes": "ask",
    f"{_MICROSOFT}drawing/2019/extlst": "oel",
    f"{_MICROSOFT}drawing/2021/oembed": "aoe",
    f"{_MICROSOFT}drawing/2021/scriptlink": "asl",
    f"{_MICROSOFT}drawing/2023/main": "a16du",
    f"{_MICROSOFT}webextensions/webextension/2010/11": "we",
    f"{_MICROSOFT}mac/drawingml/2011/main": "ma14",
    f"{_MICROSOFT}mac/office/2008/main": "mo",
    "http://www.w3.org/2003/InkML": "inkml",
    f"{_VML}vml": "v",
    f"{_VML}mac:vml": "mv",
    f"{_VML}office:office": "o",
    f"{_VML}office:word": "w10",
    # Not `x`, which is the namespace of a workbook.
    f"{_VML}office:excel": "xvml",
    f"{_VML}office:powerpoint": "pvml",
    f"{_VML}office:activation": "oa",
}

PREFIXES: Final[Mapping[str, str]] = MappingProxyType(
    _EVERYWHERE | _EXCEL_AND_POWERPOINT | _WORD | _DRAWINGS
)


def name_of(tag: str) -> str:
    return short_name(tag, PREFIXES)


# Word qualifies every attribute in these, and gives its newer elements attributes of the old.
_QUALIFIES_ATTRIBUTES: Final = frozenset(
    {"cr", "m", "o", "sl", "v", "w", "w14", "w15", "w16", "w16cex", "w16cid"}
)
_NEWER_IN_WORD: Final = frozenset({"w14", "w15", "w16"})


def attribute_field(element: str, attribute: str) -> str:
    """The name of an attribute's field: with its element, unless it is from another namespace."""
    prefix, separator, name = attribute.rpartition(":")
    if not separator:
        return f"{element}@{attribute}"
    around = element.partition(":")[0]
    is_own = prefix == around and prefix in _QUALIFIES_ATTRIBUTES
    if is_own or (prefix == "w" and around in _NEWER_IN_WORD):
        return f"{element}@{name}"
    return attribute


def attribute_value(attributes: Mapping[str, str], wanted: str = "val") -> str:
    """An attribute, whether it has the usual namespace, the Strict one or none."""
    for attribute, value in attributes.items():
        if attribute.rpartition("}")[2] == wanted:
            return value
    return ""
