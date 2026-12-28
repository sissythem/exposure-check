"""Builds invented Office files and ZIPs, byte by byte, so that a test can break any part of them.

Run as a program, it writes the workbook in examples/ again:
`uv run --locked python tests/adapters/office_files.py examples/memo.xlsx`
"""

import struct
import sys
import zlib
from collections.abc import Mapping
from dataclasses import dataclass, field
from pathlib import Path
from typing import Final, Self
from xml.sax.saxutils import quoteattr

OWNER: Final = "Zebedee Quorn"

# 1 January 1980, which Office writes in every entry.
NO_DATE: Final = 0x0021
A_DATE: Final = (2026 - 1980) << 9 | 12 << 5 | 24
A_TIME: Final = 9 << 11 | 41 << 5 | 3


@dataclass(frozen=True)
class Entry:
    """One entry. `local` and `listed` change what its header and the directory say."""

    name: str | bytes
    data: bytes = b""
    is_packed: bool = True
    # What stands for the compressed data, whatever `data` is.
    raw: bytes | None = None
    local: Mapping[str, int | bytes] = field(default_factory=dict[str, int | bytes])
    listed: Mapping[str, int | bytes] = field(default_factory=dict[str, int | bytes])
    after: bytes = b""


def deflated(data: bytes) -> bytes:
    packer = zlib.compressobj(wbits=-zlib.MAX_WBITS)
    return packer.compress(data) + packer.flush()


def descriptor(data: bytes, form: str = "<LLL", signature: bytes = b"PK\7\x08") -> bytes:
    return signature + struct.pack(form, zlib.crc32(data), len(deflated(data)), len(data))


def zip_file(  # noqa: PLR0913 # each is one part of a ZIP that a test can break
    *entries: Entry,
    comment: bytes = b"",
    front: bytes = b"",
    before_directory: bytes = b"",
    after_directory: bytes = b"",
    end: Mapping[str, int] | None = None,
    has_64: bool = False,
) -> bytes:
    """A ZIP of these entries. Offsets are right unless an entry or `end` says otherwise."""
    out = bytearray(front)
    directory = b""
    for entry in entries:
        name = entry.name.encode() if isinstance(entry.name, str) else entry.name
        packed = deflated(entry.data) if entry.is_packed else entry.data
        packed = packed if entry.raw is None else entry.raw
        said: dict[str, int | bytes] = {
            "name": name,
            # A name that is not ASCII is marked as UTF-8.
            "flags": 0x800 if isinstance(entry.name, str) and not name.isascii() else 0,
            "method": 8 if entry.is_packed else 0,
            "time": 0,
            "date": NO_DATE,
            "crc": zlib.crc32(entry.data),
            "packed_size": len(packed),
            "size": len(entry.data),
            "extra": b"",
            "comment": b"",
            "disk": 0,
            "offset": len(out),
        }
        directory += _listed_header(said | dict(entry.listed))
        out += _local_header(said | dict(entry.local)) + packed + entry.after
    out += before_directory
    start = len(out)
    out += directory + after_directory
    numbers = {
        "disk": 0,
        "first_disk": 0,
        "count_here": len(entries),
        "count": len(entries),
        "size": len(directory),
        "offset": start,
    } | dict(end or {})
    if has_64:
        out += _end_64(numbers, len(out))
        numbers |= dict.fromkeys(("count_here", "count"), 0xFFFF)
        numbers |= dict.fromkeys(("size", "offset"), 0xFFFFFFFF)
    out += struct.pack(
        "<4s4H2LH",
        b"PK\5\6",
        numbers["disk"],
        numbers["first_disk"],
        numbers["count_here"],
        numbers["count"],
        numbers["size"],
        numbers["offset"],
        len(comment),
    )
    return bytes(out + comment)


def _numbers(said: Mapping[str, int | bytes]) -> tuple[int | bytes, ...]:
    names = ("flags", "method", "time", "date", "crc", "packed_size", "size")
    return tuple(said[name] for name in names)


def _local_header(said: Mapping[str, int | bytes]) -> bytes:
    name, extra = bytes(said["name"]), bytes(said["extra"])
    head = struct.pack("<4s5H3L2H", b"PK\3\4", 20, *_numbers(said), len(name), len(extra))
    return head + name + extra


def _listed_header(said: Mapping[str, int | bytes]) -> bytes:
    name, extra, comment = bytes(said["name"]), bytes(said["extra"]), bytes(said["comment"])
    lengths = (len(name), len(extra), len(comment), said["disk"], 0, 0, said["offset"])
    head = struct.pack("<4s6H3L5H2L", b"PK\1\2", 45, 20, *_numbers(said), *lengths)
    return head + name + extra + comment


def _end_64(numbers: Mapping[str, int], position: int) -> bytes:
    count, size, offset = numbers["count"], numbers["size"], numbers["offset"]
    record = struct.pack("<4sQ2H2L4Q", b"PK\6\6", 44, 45, 45, 0, 0, count, count, size, offset)
    return record + struct.pack("<4sLQL", b"PK\6\7", 0, position, 1)


# --- Packages ---

OPEN_XML: Final = "http://schemas.openxmlformats.org/officeDocument/2006/relationships/"
PACKAGE: Final = "http://schemas.openxmlformats.org/package/2006/relationships/"
MICROSOFT: Final = "http://schemas.microsoft.com/office/"
STRICT: Final = "http://purl.oclc.org/ooxml/officeDocument/relationships/"

VND: Final = "application/vnd.openxmlformats-officedocument."
CORE_TYPE: Final = "application/vnd.openxmlformats-package.core-properties+xml"
APP_TYPE: Final = f"{VND}extended-properties+xml"
CUSTOM_TYPE: Final = f"{VND}custom-properties+xml"

_NAMESPACES: Final = {
    "": "",
    "cp": "http://schemas.openxmlformats.org/package/2006/metadata/core-properties",
    "dc": "http://purl.org/dc/elements/1.1/",
    "dcterms": "http://purl.org/dc/terms/",
    "xsi": "http://www.w3.org/2001/XMLSchema-instance",
    "ep": "http://schemas.openxmlformats.org/officeDocument/2006/extended-properties",
    "op": "http://schemas.openxmlformats.org/officeDocument/2006/custom-properties",
    "vt": "http://schemas.openxmlformats.org/officeDocument/2006/docPropsVTypes",
    "r": "http://schemas.openxmlformats.org/officeDocument/2006/relationships",
    "x": "http://schemas.openxmlformats.org/spreadsheetml/2006/main",
    "p": "http://schemas.openxmlformats.org/presentationml/2006/main",
    "a": "http://schemas.openxmlformats.org/drawingml/2006/main",
    "w": "http://schemas.openxmlformats.org/wordprocessingml/2006/main",
    "mc": "http://schemas.openxmlformats.org/markup-compatibility/2006",
    "m": "http://schemas.openxmlformats.org/officeDocument/2006/math",
    "sl": "http://schemas.openxmlformats.org/schemaLibrary/2006/main",
    "v": "urn:schemas-microsoft-com:vml",
    "o": "urn:schemas-microsoft-com:office:office",
    "wp": "http://schemas.openxmlformats.org/drawingml/2006/wordprocessingDrawing",
    "w10": "urn:schemas-microsoft-com:office:word",
    "wp14": "http://schemas.microsoft.com/office/word/2010/wordprocessingDrawing",
    "wp15": "http://schemas.microsoft.com/office/word/2012/wordprocessingDrawing",
    "wps": "http://schemas.microsoft.com/office/word/2010/wordprocessingShape",
    "w14": "http://schemas.microsoft.com/office/word/2010/wordml",
    "w15": "http://schemas.microsoft.com/office/word/2012/wordml",
    "w16": "http://schemas.microsoft.com/office/word/2018/wordml",
    "w16cex": "http://schemas.microsoft.com/office/word/2018/wordml/cex",
    "w16cid": "http://schemas.microsoft.com/office/word/2016/wordml/cid",
    "w16du": "http://schemas.microsoft.com/office/word/2023/wordml/word16du",
    "cr": "http://schemas.microsoft.com/office/comments/2020/reactions",
    "xr": "http://schemas.microsoft.com/office/spreadsheetml/2014/revision",
    "x15ac": "http://schemas.microsoft.com/office/spreadsheetml/2010/11/ac",
    "x14": "http://schemas.microsoft.com/office/spreadsheetml/2009/9/main",
    "tc": "http://schemas.microsoft.com/office/spreadsheetml/2018/threadedcomments",
    "p14": "http://schemas.microsoft.com/office/powerpoint/2010/main",
    "p15": "http://schemas.microsoft.com/office/powerpoint/2012/main",
    "p188": "http://schemas.microsoft.com/office/powerpoint/2018/8/main",
}


def xml(content: str) -> bytes:
    """An XML part. The prefixes in `content` are bound to what they are for."""
    names = "".join(
        f" xmlns:{prefix}={quoteattr(address)}"
        for prefix, address in _NAMESPACES.items()
        if prefix and f"{prefix}:" in content
    )
    end_of_name = min(content.index(mark) for mark in " />" if mark in content)
    head = '<?xml version="1.0" encoding="UTF-8" standalone="yes"?>\n'
    return (head + content[:end_of_name] + names + content[end_of_name:]).encode()


def core(properties: str) -> bytes:
    return xml(f"<cp:coreProperties>{properties}</cp:coreProperties>")


def app(properties: str) -> bytes:
    return xml(f"<ep:Properties>{properties}</ep:Properties>")


def custom(properties: str) -> bytes:
    return xml(f"<op:Properties>{properties}</op:Properties>")


def custom_property(name: str, value: str, *, more: str = "") -> str:
    fmtid = "{D5CDD505-2E9C-101B-9397-08002B2CF9AE}"
    return (
        f'<op:property fmtid="{fmtid}" pid="2" name={quoteattr(name)}{more}>{value}</op:property>'
    )


@dataclass(frozen=True)
class Link:
    source: str
    type: str
    target: str
    mode: str = ""
    id: str = ""


class Package:
    """An Office file under construction. Every part is reached unless a test says it is not."""

    def __init__(self) -> None:
        self.parts: dict[str, bytes] = {}
        self.defaults: dict[str, str] = {
            "rels": "application/vnd.openxmlformats-package.relationships+xml",
            "xml": "application/xml",
        }
        self.overrides: list[tuple[str, str]] = []
        self.links: list[Link] = []
        self.more_types = ""

    def add(
        self,
        name: str,
        data: bytes,
        content_type: str | None = None,
        *,
        by: str | None = None,
        source: str = "",
    ) -> Self:
        """Add a part, with its type, and a relationship of the type `by` that leads to it."""
        self.parts[name] = data
        if content_type is not None:
            self.overrides.append((f"/{name}", content_type))
        if by is not None:
            self.link(by, f"/{name}", source=source)
        return self

    def link(
        self, link_type: str, target: str, *, source: str = "", mode: str = "", link_id: str = ""
    ) -> Self:
        self.links.append(Link(source, link_type, target, mode, link_id))
        return self

    def content_types(self) -> bytes:
        rows = [
            f"<Default Extension={quoteattr(name)} ContentType={quoteattr(kind)}/>"
            for name, kind in self.defaults.items()
        ] + [
            f"<Override PartName={quoteattr(name)} ContentType={quoteattr(kind)}/>"
            for name, kind in self.overrides
        ]
        address = "http://schemas.openxmlformats.org/package/2006/content-types"
        return f'<Types xmlns="{address}">{"".join(rows)}{self.more_types}</Types>'.encode()

    def relationships(self) -> dict[str, bytes]:
        by_source: dict[str, list[str]] = {}
        for number, link in enumerate(self.links, 1):
            mode = f' TargetMode="{link.mode}"' if link.mode else ""
            by_source.setdefault(link.source, []).append(
                f'<Relationship Id="{link.id or f"rId{number}"}" Type={quoteattr(link.type)}'
                f" Target={quoteattr(link.target)}{mode}/>"
            )
        address = "http://schemas.openxmlformats.org/package/2006/relationships"
        return {
            _relationships_name(source): (
                f'<Relationships xmlns="{address}">{"".join(rows)}</Relationships>'.encode()
            )
            for source, rows in by_source.items()
        }

    def entries(self) -> list[Entry]:
        parts = {"[Content_Types].xml": self.content_types(), **self.relationships(), **self.parts}
        return [Entry(name, data) for name, data in parts.items()]

    def build(self) -> bytes:
        return zip_file(*self.entries())


def _relationships_name(source: str) -> str:
    folder, slash, name = source.rpartition("/")
    return f"{folder}{slash}_rels/{name}.rels"


WORKBOOK: Final = "xl/workbook.xml"
SHEET: Final = "xl/worksheets/sheet1.xml"
PRESENTATION: Final = "ppt/presentation.xml"
SLIDE: Final = "ppt/slides/slide1.xml"
DOCUMENT: Final = "word/document.xml"

_ONE_SHEET: Final = '<x:sheets><x:sheet name="Costs" sheetId="1" r:id="rId2"/></x:sheets>'


def excel(
    workbook: str = _ONE_SHEET, *, main_type: str = f"{VND}spreadsheetml.sheet.main+xml"
) -> Package:
    """A workbook with one sheet, and nothing in it that this version reports."""
    return (
        Package()
        .add(
            WORKBOOK,
            xml(f"<x:workbook>{workbook}</x:workbook>"),
            main_type,
            by=f"{OPEN_XML}officeDocument",
        )
        .add(
            SHEET,
            xml("<x:worksheet><x:sheetData/></x:worksheet>"),
            f"{VND}spreadsheetml.worksheet+xml",
            by=f"{OPEN_XML}worksheet",
            source=WORKBOOK,
        )
    )


def powerpoint(
    slide: str = "<p:sld/>", *, main_type: str = f"{VND}presentationml.presentation.main+xml"
) -> Package:
    """A presentation with one slide."""
    return (
        Package()
        .add(PRESENTATION, xml("<p:presentation/>"), main_type, by=f"{OPEN_XML}officeDocument")
        .add(
            SLIDE,
            xml(slide),
            f"{VND}presentationml.slide+xml",
            by=f"{OPEN_XML}slide",
            source=PRESENTATION,
        )
    )


def word(body: str = "", *, main_type: str = f"{VND}wordprocessingml.document.main+xml") -> Package:
    """A document, with no text unless a test gives it some."""
    document = xml(f"<w:document><w:body>{body}</w:body></w:document>")
    return Package().add(DOCUMENT, document, main_type, by=f"{OPEN_XML}officeDocument")


def with_core(package: Package, properties: str) -> Package:
    return package.add(
        "docProps/core.xml", core(properties), CORE_TYPE, by=f"{PACKAGE}metadata/core-properties"
    )


def with_app(package: Package, properties: str) -> Package:
    return package.add(
        "docProps/app.xml", app(properties), APP_TYPE, by=f"{OPEN_XML}extended-properties"
    )


def with_custom(package: Package, properties: str) -> Package:
    return package.add(
        "docProps/custom.xml", custom(properties), CUSTOM_TYPE, by=f"{OPEN_XML}custom-properties"
    )


PERSON_ID: Final = "{0A0A0A0A-1B1B-4C4C-8D8D-0123456789AB}"
COMMENT_ID: Final = "{5E5E5E5E-6F6F-4A4A-9B9B-BA9876543210}"

OLD_COMMENTS: Final = (
    f"<x:comments><x:authors><x:author>{OWNER}</x:author></x:authors><x:commentList>"
    f'<x:comment ref="B2" authorId="0" shapeId="0" xr:uid="{COMMENT_ID}"><x:text>'
    '<x:r><x:rPr><x:b/><x:sz val="9"/><x:color indexed="81"/><x:rFont val="Tahoma"/>'
    f'<x:family val="2"/></x:rPr><x:t>{OWNER}:</x:t></x:r>'
    '<x:r><x:rPr><x:sz val="9"/></x:rPr><x:t xml:space="preserve">\nAsk Mabel in Quornshire.'
    "</x:t></x:r></x:text></x:comment></x:commentList></x:comments>"
)
THREADED_COMMENTS: Final = (
    f'<tc:ThreadedComments><tc:threadedComment ref="B3" dT="2026-12-24T09:41:07.12"'
    f' personId="{PERSON_ID}" id="{COMMENT_ID}"><tc:text>Leave this row out.</tc:text>'
    "</tc:threadedComment></tc:ThreadedComments>"
)
PERSONS: Final = (
    f'<tc:personList><tc:person displayName="{OWNER}" id="{PERSON_ID}"'
    ' userId="zebedee@quornshire.example" providerId="AD"/></tc:personList>'
)


def with_comments(package: Package) -> Package:
    """A workbook with comments of the old and the new kind."""
    return (
        package.add(
            "xl/comments1.xml",
            xml(OLD_COMMENTS),
            f"{VND}spreadsheetml.comments+xml",
            by=f"{OPEN_XML}comments",
            source=SHEET,
        )
        .add(
            "xl/threadedComments/threadedComment1.xml",
            xml(THREADED_COMMENTS),
            "application/vnd.ms-excel.threadedcomments+xml",
            by=f"{MICROSOFT}2017/10/relationships/threadedComment",
            source=SHEET,
        )
        .add(
            "xl/persons/person.xml",
            xml(PERSONS),
            "application/vnd.ms-excel.person+xml",
            by=f"{MICROSOFT}2017/10/relationships/person",
            source=WORKBOOK,
        )
    )


def example_workbook() -> bytes:
    """The workbook in examples/: a sheet of invented costs, with what Excel leaves in one."""
    package = excel(
        f'<x:fileSharing userName="{OWNER}"/>'
        '<x15ac:absPath url="C:\\Users\\zquorn\\Bridge inquiry\\"/>'
        '<x:sheets><x:sheet name="Costs" sheetId="1" r:id="rId2"/>'
        '<x:sheet name="Names" sheetId="2" state="hidden" r:id="rId3"/></x:sheets>'
    )
    package.parts[SHEET] = xml(
        "<x:worksheet><x:sheetData>"
        + _row(1, "Bridge", "Cost")
        + _row(2, "Quornshire viaduct", 1200)
        + _row(3, "Mill Lane footbridge", 85)
        + "</x:sheetData></x:worksheet>"
    )
    package.add(
        "xl/worksheets/sheet2.xml",
        xml(f"<x:worksheet><x:sheetData>{_row(1, 'Asked by', OWNER)}</x:sheetData></x:worksheet>"),
        f"{VND}spreadsheetml.worksheet+xml",
        by=f"{OPEN_XML}worksheet",
        source=WORKBOOK,
    )
    with_comments(package)
    with_core(
        package,
        "<dc:title>Bridge costs</dc:title>"
        f"<dc:creator>{OWNER}</dc:creator><cp:lastModifiedBy>Mabel Tansy</cp:lastModifiedBy>"
        '<dcterms:created xsi:type="dcterms:W3CDTF">2026-12-21T16:05:00Z</dcterms:created>',
    )
    with_app(
        package,
        "<ep:Application>Microsoft Excel</ep:Application><ep:DocSecurity>0</ep:DocSecurity>"
        "<ep:Company>Quornshire Bridges Office</ep:Company><ep:AppVersion>16.0300</ep:AppVersion>",
    )
    with_custom(package, custom_property("Case number", "<vt:lpwstr>QB-0001</vt:lpwstr>"))
    return package.build()


def _row(number: int, *values: str | int) -> str:
    cells = "".join(
        f'<x:c r="{column}{number}"><x:v>{value}</x:v></x:c>'
        if isinstance(value, int)
        else f'<x:c r="{column}{number}" t="inlineStr"><x:is><x:t>{value}</x:t></x:is></x:c>'
        for column, value in zip("AB", values, strict=True)
    )
    return f'<x:row r="{number}">{cells}</x:row>'


if __name__ == "__main__":
    Path(sys.argv[1]).write_bytes(example_workbook())
