"""Parse XML from a hostile file as it comes, without building a tree.

A document type is refused, and with it every entity. A namespace with a very
long address is refused too: the parser writes the whole address in front of
every name.
"""

from collections.abc import Iterable, Mapping
from enum import Enum, auto
from typing import Final

from defusedxml import DefusedXmlException
from defusedxml.ElementTree import DefusedXMLParser, ParseError

_MAX_ADDRESS_LENGTH: Final = 300


class XmlProblem(Enum):
    """Why the parser stopped before the end."""

    DAMAGED = auto()
    DOCUMENT_TYPE = auto()
    TOO_LARGE = auto()


class TooLargeXmlError(Exception):
    """A part of the XML is larger than what we hold in memory."""


class XmlTarget:
    """What the parser calls. A subclass takes what it needs of the rest."""

    def start_ns(self, _prefix: str, address: str, /) -> None:
        if len(address) > _MAX_ADDRESS_LENGTH:
            raise TooLargeXmlError

    def close(self) -> None:
        pass


def parse_xml(pieces: Iterable[bytes], target: XmlTarget) -> XmlProblem | None:
    """Hand everything in the XML to `target`. What came before a problem was handed over."""
    parser = DefusedXMLParser(target=target, forbid_dtd=True)
    try:
        for piece in pieces:
            parser.feed(piece)
        parser.close()
    except DefusedXmlException:
        return XmlProblem.DOCUMENT_TYPE
    except TooLargeXmlError:
        return XmlProblem.TOO_LARGE
    # ValueError and LookupError: an encoding the parser does not take or know.
    except ParseError, ValueError, LookupError:
        return XmlProblem.DAMAGED
    return None


def short_name(tag: str, prefixes: Mapping[str, str]) -> str:
    """`{address}name` with our prefix for the address, or as it is when we have none."""
    address, separator, name = tag.removeprefix("{").rpartition("}")
    if not separator:
        return tag
    prefix = prefixes.get(address)
    return tag if prefix is None else f"{prefix}:{name}"
