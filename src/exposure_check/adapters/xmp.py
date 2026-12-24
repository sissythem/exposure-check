"""Read XMP, the metadata that Adobe and many cameras write as XML.

The XML is read as it comes, without building a tree, so its depth does not
matter. A document type is refused, and with it every entity. Every text and
attribute comes out under the name of the property it belongs to, so nothing
is left out because it was written in an unusual way.
"""

import base64
import binascii
import re
from collections.abc import Iterator, Mapping
from typing import Final

from defusedxml import DefusedXmlException
from defusedxml.ElementTree import DefusedXMLParser, ParseError

from exposure_check.adapters.image_blocks import (
    Block,
    JpegBlock,
    preview,
    reader_of,
)
from exposure_check.adapters.jpeg_blocks import jpeg_size
from exposure_check.core.file_read import (
    MetadataKind,
    Observation,
    PreviewPlace,
    ReadGap,
    text_value,
)

# Parsing takes several times the memory and about a quarter of a second for each MiB.
MAX_XMP_BYTES: Final = 4 * 1024 * 1024
# The parser writes the whole address in front of every name, so a long one takes gigabytes.
_MAX_ADDRESS_LENGTH: Final = 300

# What Adobe asks for around the block. Anything more in it is text like any other.
_PLAIN_MARKER: Final = re.compile(
    r"""begin=(['"])\ufeff?\1 id=(['"])W5M0MpCehiHzreSzNTczkc9d\2(?: bytes=(['"])\d*\3)?"""
    r"""|end=(['"])[rw]\4"""
)

_RDF: Final = "http://www.w3.org/1999/02/22-rdf-syntax-ns#"

# A file may bind any prefix to any namespace, so these are ours.
PREFIXES: Final[Mapping[str, str]] = {
    "adobe:ns:meta/": "x",
    "http://www.w3.org/XML/1998/namespace": "xml",
    _RDF: "rdf",
    "http://purl.org/dc/elements/1.1/": "dc",
    "http://purl.org/dc/terms/": "dcterms",
    "http://ns.adobe.com/xap/1.0/": "xmp",
    "http://ns.adobe.com/xap/1.0/g/img/": "xmpGImg",
    "http://ns.adobe.com/xap/1.0/mm/": "xmpMM",
    "http://ns.adobe.com/xap/1.0/rights/": "xmpRights",
    "http://ns.adobe.com/xap/1.0/sType/ResourceEvent#": "stEvt",
    "http://ns.adobe.com/xap/1.0/sType/ResourceRef#": "stRef",
    "http://ns.adobe.com/xap/1.0/sType/Dimensions#": "stDim",
    "http://ns.adobe.com/xmp/sType/Area#": "stArea",
    "http://ns.adobe.com/xmp/note/": "xmpNote",
    "http://ns.adobe.com/tiff/1.0/": "tiff",
    "http://ns.adobe.com/exif/1.0/": "exif",
    "http://cipa.jp/exif/1.0/": "exifEX",
    "http://ns.adobe.com/exif/1.0/aux/": "aux",
    "http://ns.adobe.com/photoshop/1.0/": "photoshop",
    "http://ns.adobe.com/camera-raw-settings/1.0/": "crs",
    "http://ns.adobe.com/lightroom/1.0/": "lr",
    "http://iptc.org/std/Iptc4xmpCore/1.0/xmlns/": "Iptc4xmpCore",
    "http://iptc.org/std/Iptc4xmpExt/2008-02-29/": "Iptc4xmpExt",
    "http://ns.useplus.org/ldf/xmp/1.0/": "plus",
    "http://www.metadataworkinggroup.com/schemas/regions/": "mwg-rs",
}

# RDF's two ways to give a property its value as an attribute.
_VALUES: Final = frozenset({"rdf:resource", "rdf:value"})
_LINK_TO_CREDENTIALS: Final = "dcterms:provenance"
_THUMBNAIL: Final = "xmpGImg:image"


def walk_xmp(data: bytes) -> Iterator[Block]:
    """Every property in one block of XMP. What came before damage is still handed out."""
    data = _without_padding(data)
    if len(data) > MAX_XMP_BYTES:
        yield ReadGap.TOO_LARGE_PART
        return
    properties = _Properties()
    gap = _parse(data, properties)
    for name, text in properties.found:
        yield from _meaning(name, text)
    if gap is not None:
        yield gap


def _without_padding(data: bytes) -> bytes:
    """`data` without the NULs that some programs put after it, which are not XML."""
    if data.startswith((b"\xff\xfe", b"\xfe\xff", b"<\0", b"\0<")):
        # UTF-16, where a NUL can be half of the last letter.
        length = len(data.rstrip(b"\0"))
        return data[: length + length % 2]
    return data.strip(b"\0 \t\r\n")


def _parse(data: bytes, properties: _Properties) -> ReadGap | None:
    if not data:
        return None
    parser = DefusedXMLParser(target=properties, forbid_dtd=True)
    try:
        parser.feed(data)
        parser.close()
    except DefusedXmlException:
        return ReadGap.REFUSED_XMP
    except _LongAddressError:
        return ReadGap.TOO_LARGE_PART
    # ValueError and LookupError: an encoding the parser does not take or know.
    except ParseError, ValueError, LookupError:
        return ReadGap.DAMAGED
    return None


def _meaning(name: str, text: str) -> Iterator[Block]:
    if not text:
        yield Observation(MetadataKind.XMP, name, text_value(""))
    elif name == _LINK_TO_CREDENTIALS:
        yield ReadGap.CONTENT_CREDENTIALS
    elif name == _THUMBNAIL:
        try:
            jpeg = base64.b64decode(text)
        except binascii.Error, ValueError:
            yield ReadGap.DAMAGED
            return
        yield preview(PreviewPlace.XMP, jpeg_size(reader_of(jpeg)), len(jpeg))
        yield JpegBlock(jpeg)
    else:
        yield Observation(MetadataKind.XMP, name, text_value(text))


class _LongAddressError(Exception):
    """A namespace has an address that is too long to go in front of every name."""


class _Properties:
    """Takes what the parser meets, and keeps each text with the name of its property.

    A property without a text of its own is kept once, as an empty one: the
    core skips it, unless it does not know the name.
    """

    def __init__(self) -> None:
        self.found: list[tuple[str, str]] = []
        # The name and the text so far of each element that is open.
        self._open: list[tuple[str, list[str]]] = []
        self._empty: set[str] = set()

    def start_ns(self, _prefix: str, address: str, /) -> None:
        if len(address) > _MAX_ADDRESS_LENGTH:
            raise _LongAddressError

    def start(self, tag: str, attributes: dict[str, str], /) -> None:
        name = _name(tag)
        if name.startswith("rdf:") and self._open:
            # RDF's own elements wrap a property's value: lists, structures, qualifiers.
            name = self._open[-1][0]
        self._open.append((name, []))
        for attribute, value in attributes.items():
            attribute_name = _name(attribute)
            is_default_language = (attribute_name, value) == ("xml:lang", "x-default")
            if not is_default_language:
                self._keep(name if attribute_name in _VALUES else attribute_name, value)

    def data(self, text: str, /) -> None:
        self._open[-1][1].append(text)

    def end(self, _tag: str, /) -> None:
        name, parts = self._open.pop()
        self._keep(name, "".join(parts))

    def comment(self, text: str, /) -> None:
        self._keep("comment", text)

    def pi(self, target: str, text: str | None = None, /) -> None:
        if target != "xpacket" or not _PLAIN_MARKER.fullmatch((text or "").strip()):
            self._keep("instruction", f"{target} {text or ''}")

    def close(self) -> None:
        pass

    def _keep(self, name: str, text: str) -> None:
        if text.strip("\0 \t\r\n"):
            self.found.append((name, text))
        elif name not in self._empty:
            self._empty.add(name)
            self.found.append((name, ""))


def _name(tag: str) -> str:
    """`{address}name` with our prefix for the address, or as it is when we have none."""
    address, separator, name = tag.removeprefix("{").rpartition("}")
    if not separator:
        return tag
    prefix = PREFIXES.get(address)
    return tag if prefix is None else f"{prefix}:{name}"
