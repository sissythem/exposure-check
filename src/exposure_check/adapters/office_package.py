"""Read what ties the parts of an Office file together: their types and relationships.

The rules are those of ISO/IEC 29500-2, Open Packaging Conventions. The names
of the parts mean nothing here. A relationship leads from one part to another,
or out of the file, and a declaration gives each part its type.
"""

import re
from dataclasses import dataclass
from typing import Final

from exposure_check.adapters.office_xml import FieldReader, Observe
from exposure_check.adapters.zip_reader import Part, part_key
from exposure_check.core.file_read import MetadataKind, Observation, ReadGap, text_value
from exposure_check.core.links import LinkMeaning, meaning_of_link
from exposure_check.core.office_fields import EMAIL_LINK, OTHER_LINK
from exposure_check.core.office_names import USUAL_EXTENSIONS
from exposure_check.core.office_parts import (
    HYPERLINK,
    RELATIONSHIPS,
    relationship_name,
)

CONTENT_TYPES_KEY: Final = "[content_types].xml"
_RELATIONSHIPS_FILE: Final = re.compile(r"((?:.*/)?)_rels/([^/]*)\.rels", re.DOTALL)

# A path with nothing in it that leads nowhere, where someone could leave a word.
_PLAIN_PATH: Final = re.compile(r"(?:/|(?:\.\./)*)[^/.%#?\\][^/%#?\\]*(?:/[^/.%#?\\][^/%#?\\]*)*")


def source_of(relationships_key: str) -> str | None:
    """The key of the part that a part of relationships belongs to: "" for the whole package.

    None for a part that holds no relationships.
    """
    match = _RELATIONSHIPS_FILE.fullmatch(relationships_key)
    return None if match is None else match[1] + match[2]


class ContentTypes:
    """The types that `[Content_Types].xml` declares, by extension and by part.

    A part can be given two types. Both count, as programs may differ.
    """

    def __init__(self) -> None:
        self.by_extension: dict[str, set[str]] = {}
        self.by_part: dict[str, set[str]] = {}
        # The key for each name as the file writes it.
        self.part_names: dict[str, str] = {}

    @property
    def declared(self) -> set[str]:
        declarations = (*self.by_extension.values(), *self.by_part.values())
        return {content_type for types in declarations for content_type in types}

    @property
    def odd_extensions(self) -> list[str]:
        """Extensions that no program declares by itself. The word can be the message."""
        return [name for name in self.by_extension if name not in USUAL_EXTENSIONS]

    def of(self, part: Part) -> set[str]:
        if part.key in self.by_part:
            return self.by_part[part.key]
        _, _, extension = part.key.rpartition("/")[2].rpartition(".")
        return self.by_extension.get(extension, set())


class ContentTypesReader(FieldReader):
    def __init__(self, observe: Observe, types: ContentTypes) -> None:
        super().__init__(observe, MetadataKind.PACKAGE)
        self._types = types

    def _use_attributes(self, name: str, attributes: dict[str, str]) -> None:
        if name == "ct:Default" and {"Extension", "ContentType"} <= attributes.keys():
            extension = attributes.pop("Extension").lower()
            declared = self._types.by_extension.setdefault(extension, set())
            declared.add(attributes.pop("ContentType"))
        elif name == "ct:Override" and {"PartName", "ContentType"} <= attributes.keys():
            part_name = attributes.pop("PartName")
            key = part_key(part_name)
            self._types.part_names[part_name] = key
            self._types.by_part.setdefault(key, set()).add(attributes.pop("ContentType"))


@dataclass(frozen=True, slots=True)
class Relationship:
    """A relationship that leads to a place in the file. `target` is the key of a part."""

    source: str
    name: str
    target: str


class RelationshipsReader(FieldReader):
    """Reads one part of relationships. Links out of the file are handed out at once."""

    def __init__(
        self, observe: Observe, source: str, parts: dict[str, list[Part]], gaps: set[ReadGap]
    ) -> None:
        super().__init__(observe, MetadataKind.PACKAGE)
        self.found: list[Relationship] = []
        self._source = source
        self._parts = parts
        self._gaps = gaps

    def _use_attributes(self, name: str, attributes: dict[str, str]) -> None:
        if name != "rel:Relationship" or not {"Type", "Target"} <= attributes.keys():
            return
        address, target = attributes.pop("Type"), attributes.pop("Target")
        relationship = relationship_name(address)
        if relationship not in RELATIONSHIPS:
            self._keep(MetadataKind.PACKAGE, address, "")
        is_outside = attributes.get("TargetMode") == "External"
        if attributes.get("TargetMode") in {"External", "Internal"}:
            del attributes["TargetMode"]
        if is_outside:
            self._lead_out(relationship, target)
        else:
            self._lead_to(relationship, target)

    def _lead_out(self, relationship: str, target: str) -> None:
        meaning = meaning_of_link(target) if relationship == HYPERLINK else LinkMeaning.OTHER
        if meaning is LinkMeaning.EMAIL:
            self._observe(Observation(MetadataKind.LINK, EMAIL_LINK, text_value(target)))
        elif meaning is not LinkMeaning.WEB:
            self._link(relationship, target)

    def _lead_to(self, relationship: str, target: str) -> None:
        folder = self._source.rpartition("/")[0]
        # A path after "#" is a place in the part, and "?" has no use here.
        path = re.split(r"[#?]", target, maxsplit=1)[0]
        if not path:
            key = self._source
        elif path[0] in "/\\":
            key = part_key(path)
        else:
            key = part_key(f"{folder}/{path}")
        is_here = not key or key in self._parts
        if not is_here:
            self._gaps.add(ReadGap.MISSING_PART)
        if not is_here or not _is_plain(target, folder):
            self._link(relationship, target)
        self.found.append(Relationship(self._source, relationship, key))

    def _link(self, relationship: str, target: str) -> None:
        field = relationship if relationship in RELATIONSHIPS else OTHER_LINK
        self._observe(Observation(MetadataKind.LINK, field, text_value(target)))


def _is_plain(target: str, folder: str) -> bool:
    depth = folder.count("/") + 1 if folder else 0
    return target.count("../") <= depth and _PLAIN_PATH.fullmatch(target) is not None


def reached_from_package(relationships: list[Relationship]) -> set[str]:
    """The keys of every part that a chain of relationships leads to."""
    targets: dict[str, list[str]] = {}
    for relationship in relationships:
        targets.setdefault(relationship.source, []).append(relationship.target)
    reached: set[str] = set()
    waiting = [""]
    while waiting:
        for target in targets.pop(waiting.pop(), []):
            reached.add(target)
            waiting.append(target)
    return reached
