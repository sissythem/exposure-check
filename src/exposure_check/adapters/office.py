"""Inspect one Office file: its properties, comments and links, and what was not read.

This runs only inside a worker process. An Office file is a ZIP of parts, most
of them XML. The inspector goes through every part, not only those at the usual
paths, and asks the core what each is by its content type and relationships.
"""

from bisect import bisect_right
from collections import deque
from collections.abc import Callable, Iterable
from contextlib import suppress
from typing import BinaryIO, Final

from exposure_check.adapters.byte_reader import ByteReader, DamagedError
from exposure_check.adapters.collector import Collector, room_for_observations, with_short_name
from exposure_check.adapters.office_package import (
    CONTENT_TYPES_KEY,
    ContentTypes,
    ContentTypesReader,
    Relationship,
    RelationshipsReader,
    reached_from_package,
    source_of,
)
from exposure_check.adapters.office_xml import (
    SLIDE,
    ContentReader,
    PropertyReader,
    RootFoundError,
    RootReader,
)
from exposure_check.adapters.word_findings import WordFindings
from exposure_check.adapters.word_parts import read_word_parts
from exposure_check.adapters.xml_reader import XmlProblem, XmlTarget, parse_xml
from exposure_check.adapters.zip_reader import (
    Part,
    TooLargeError,
    ZipArchive,
    is_plain_name,
)
from exposure_check.core.file_read import (
    FileRead,
    Inspection,
    MetadataKind,
    Observation,
    PreviewPlace,
    ReadGap,
    bytes_value,
    encoded_length,
    text_value,
)
from exposure_check.core.file_type import FileType
from exposure_check.core.office_fields import MADE_UP_NAMES
from exposure_check.core.office_names import is_properties_name, is_usual_name
from exposure_check.core.office_parts import (
    MAIN_PART,
    MAIN_TYPES,
    OPEN_DOCUMENT_TYPE,
    PartMeaning,
    PartReading,
    UnknownPartError,
    meaning_of_content_type,
    meaning_of_relationship,
)
from exposure_check.core.rules import UnknownFieldError, category_of, gives_nothing_away
from exposure_check.core.shares import Shares

_OPEN_DOCUMENT_KEY: Final = "mimetype"
_ROOT: Final = ""
_UNKNOWN: Final = "unknown"

# With one of these, a ZIP that says it is no Office file may still be one.
_HIDES_THE_TYPE: Final = frozenset(
    {
        ReadGap.DAMAGED,
        ReadGap.ENCRYPTED_PART,
        ReadGap.UNKNOWN_COMPRESSION,
        ReadGap.TOO_MANY_PARTS,
        ReadGap.TOO_LARGE_PART,
        ReadGap.TOO_MUCH_METADATA,
        ReadGap.REFUSED_XML,
        ReadGap.MISSING_PART,
    }
)
_XML_GAPS: Final = {
    XmlProblem.DAMAGED: ReadGap.DAMAGED,
    XmlProblem.DOCUMENT_TYPE: ReadGap.REFUSED_XML,
    XmlProblem.TOO_LARGE: ReadGap.TOO_LARGE_PART,
}
_ALL_GAPS: Final = frozenset(ReadGap)
_CONTENT_KINDS: Final = {
    PartReading.WORKBOOK: MetadataKind.WORKBOOK,
    PartReading.PRESENTATION: MetadataKind.PRESENTATION,
    PartReading.SHEET: MetadataKind.SHEET,
}


def inspect_zip(file: BinaryIO) -> FileRead:
    """Tell what a file that starts as a ZIP is, and read it if it is an Office file."""
    try:
        archive = ZipArchive(ByteReader(file))
    except DamagedError:
        return FileRead(FileType.ZIP, Inspection((), (ReadGap.DAMAGED,)))
    if _is_open_document(archive):
        return FileRead(FileType.OPEN_DOCUMENT)
    inspector = _Inspector(archive)
    file_type = inspector.inspect()
    inspection = inspector.result()
    if file_type is FileType.ZIP and _HIDES_THE_TYPE.isdisjoint(inspection.gaps):
        return FileRead(FileType.ZIP)
    return FileRead(file_type, inspection)


def _is_open_document(archive: ZipArchive) -> bool:
    if CONTENT_TYPES_KEY in archive.parts:
        return False
    start = OPEN_DOCUMENT_TYPE.encode()
    for part in archive.parts.get(_OPEN_DOCUMENT_KEY, []):
        try:
            if next(archive.unpack(part), b"").startswith(start):
                return True
        except DamagedError, TooLargeError:
            archive.notes.gaps.add(ReadGap.DAMAGED)
    return False


class _Inspector(Collector):
    def __init__(self, archive: ZipArchive) -> None:
        super().__init__()
        # What is wrong with the ZIP, and what is wrong with its parts, in one set.
        self.gaps = archive.notes.gaps
        self._archive = archive
        self._types = ContentTypes()
        self._relationships: list[Relationship] = []
        self._seen: set[Observation] = set()
        self._shares: Shares[Observation] = Shares(room_for_observations())

    def inspect(self) -> FileType:
        """Read everything this version reads. `ZIP` for a file that is no Office file."""
        self._read_all(CONTENT_TYPES_KEY, lambda: ContentTypesReader(self._take, self._types))
        self._read_relationships(_ROOT)
        file_type = self._file_type()
        if file_type is not FileType.ZIP:
            self._read_document(file_type)
        self._hand_out()
        return file_type

    def _hand_out(self) -> None:
        selected, is_cut = self._shares.select()
        for observation in selected:
            self.observe(observation)
        if is_cut:
            self.gaps.add(ReadGap.TOO_MUCH_METADATA)

    def _read_document(self, file_type: FileType) -> None:
        for key in self._archive.parts:
            source = source_of(key)
            if source:
                self._read_relationships(source)
        readings = self._judge_parts(file_type)
        self._judge_declarations(file_type)
        # Sheets come last: a large one must not use up the time that the properties need.
        for part, reading in sorted(readings, key=lambda each: each[1] is PartReading.SHEET):
            self._read_part(part, reading)
        word_parts = [part for part, reading in readings if reading is PartReading.WORD]
        read_word_parts(word_parts, WordFindings(self._take, self.gaps), self._read_xml)
        for observation in self._archive.notes.observations:
            self._take(observation)

    def _take(self, observation: Observation) -> None:
        """Keep an observation, unless the report would not mention it or has it already."""
        if observation in self._seen:
            return
        group = _group_of(observation)
        if self._shares.is_full(group) or gives_nothing_away(observation):
            return
        kept = with_short_name(observation)
        self._shares.add(group, kept, encoded_length(kept))
        # Two texts that were cut may differ in the part we do not have.
        if not observation.value.is_cut:
            self._seen.add(observation)

    # --- What the file is ---

    def _file_type(self) -> FileType:
        has_types = CONTENT_TYPES_KEY in self._archive.parts
        if has_types and _relationships_key(_ROOT) not in self._archive.parts:
            self.gaps.add(ReadGap.DAMAGED)
        for relationship in self._relationships:
            if relationship.name != MAIN_PART:
                continue
            for part in self._archive.parts.get(relationship.target, []):
                for content_type in sorted(self._types.of(part)):
                    if content_type.lower() in MAIN_TYPES:
                        return MAIN_TYPES[content_type.lower()]
        return FileType.ZIP

    # --- What each part is ---

    def _judge_parts(self, file_type: FileType) -> list[tuple[Part, PartReading]]:
        """Note what each part is, and return those to read."""
        reached = reached_from_package(self._relationships)
        names: dict[str, set[str]] = {}
        for relationship in self._relationships:
            names.setdefault(relationship.target, set()).add(relationship.name)
        readings: list[tuple[Part, PartReading]] = []
        sorted_keys = sorted(self._archive.parts)
        for key, parts in self._archive.parts.items():
            for part in parts:
                if part.is_folder:
                    self._judge_folder(part, sorted_keys)
                    continue
                meanings = self._meanings(part, names.get(key, set()), file_type)
                source = source_of(key)
                is_package = key == CONTENT_TYPES_KEY or source is not None
                # A part that is listed as not checked needs no name as well.
                must_be_usual = not is_package and meanings and _ALL_GAPS.isdisjoint(meanings)
                has_odd_name = not is_plain_name(part.name) or (
                    must_be_usual and not is_usual_name(part.name, file_type)
                )
                if has_odd_name:
                    self._name_part(part.name)
                is_reached = (
                    key == CONTENT_TYPES_KEY
                    or key in reached
                    or (source is not None and (not source or source in reached))
                )
                if not is_reached:
                    self.gaps.add(ReadGap.UNREACHED_PART)
                for meaning in meanings:
                    if isinstance(meaning, PartReading):
                        readings.append((part, meaning))
                    elif meaning is not None:
                        self.gaps.add(meaning)
        return readings

    def _meanings(
        self, part: Part, relationships: Iterable[str], file_type: FileType
    ) -> list[PartMeaning]:
        """Everything a part is said to be. Its type and what leads to it may disagree."""
        meanings: set[PartMeaning] = set()
        content_types = self._types.of(part)
        if not content_types and part.key != CONTENT_TYPES_KEY:
            self._name_part(part.name)
        for content_type in content_types:
            try:
                meanings.add(meaning_of_content_type(content_type))
            except UnknownPartError:
                self._take(Observation(MetadataKind.PACKAGE, content_type, bytes_value(0)))
        for name in relationships:
            try:
                meanings.add(meaning_of_relationship(name, file_type))
            except UnknownPartError:
                # The relationship was named when it was read.
                continue
        if is_properties_name(part.key):
            # Its type may say no more than "XML", and what leads to it may be wrong.
            meanings.add(PartReading.FIELDS)
        return sorted(meanings, key=str)

    def _judge_folder(self, part: Part, sorted_keys: list[str]) -> None:
        """A folder needs no entry of its own, and its name could be the message."""
        following = bisect_right(sorted_keys, part.key)
        holds_a_part = following < len(sorted_keys) and sorted_keys[following].startswith(part.key)
        if not is_plain_name(part.name) or not holds_a_part:
            self._name_part(part.name)
        if part.compressed_size:
            # Two bytes are "nothing", compressed. Anything else is noted.
            self._unless_stopped(lambda: deque(self._archive.unpack(part), maxlen=0))

    def _judge_declarations(self, file_type: FileType) -> None:
        """Name what `[Content_Types].xml` declares and no program would, used or not."""
        for content_type in sorted(self._types.declared):
            try:
                meaning_of_content_type(content_type)
            except UnknownPartError:
                self._take(Observation(MetadataKind.PACKAGE, content_type, bytes_value(0)))
        used = {key.rpartition(".")[2] for key in self._archive.parts}
        for extension in self._types.odd_extensions:
            if extension not in used:
                self._take(Observation(MetadataKind.PACKAGE, extension, bytes_value(0)))
        for name, key in self._types.part_names.items():
            parts = self._archive.parts.get(key, [])
            if name in {f"/{part.name}" for part in parts}:
                # Judged with the part itself.
                continue
            is_plain = name.startswith("/") and is_plain_name(name[1:])
            if not is_plain or not (parts or is_usual_name(name[1:], file_type)):
                self._name_part(name)

    def _name_part(self, name: str) -> None:
        self._take(Observation(MetadataKind.PART, name, text_value("")))

    # --- What is in the parts we read ---

    def _read_relationships(self, source: str) -> None:
        def reader() -> RelationshipsReader:
            return RelationshipsReader(self._take, source, self._archive.parts, self.gaps)

        for each in self._read_all(_relationships_key(source), reader):
            self._relationships += each.found

    def _read_all[Target: XmlTarget](self, key: str, reader: Callable[[], Target]) -> list[Target]:
        """Read every part that has this name with a reader of its own."""
        readers: list[Target] = []
        for part in self._archive.parts.get(key, []):
            readers.append(reader())
            self._read_xml(part, readers[-1])
        return readers

    def _read_part(self, part: Part, reading: PartReading) -> None:
        match reading:
            case PartReading.FIELDS:
                self._read_xml(part, PropertyReader(self._take))
            case PartReading.WORKBOOK | PartReading.PRESENTATION | PartReading.SHEET:
                content = ContentReader(self._take, _CONTENT_KINDS[reading])
                self._read_xml(part, content)
                if content.has_hidden_sheet:
                    self.gaps.add(ReadGap.HIDDEN_PAGES)
            case PartReading.SLIDE:
                self._read_slide(part)
            case PartReading.PREVIEW:
                self.gaps.add(ReadGap.MEDIA)
                size = bytes_value(part.size)
                self._take(Observation(MetadataKind.PREVIEW, PreviewPlace.DOCUMENT, size))
            case PartReading.WORD:
                # These depend on each other, so they are read together.
                pass

    def _read_slide(self, part: Part) -> None:
        slide = RootReader()
        with suppress(RootFoundError):
            self._read_xml(part, slide)
        if slide.is_hidden:
            self.gaps.add(ReadGap.HIDDEN_PAGES)
        if slide.name not in {"", SLIDE}:
            self._take(Observation(MetadataKind.PACKAGE, slide.name, text_value("")))

    def _read_xml(self, part: Part, target: XmlTarget) -> None:
        """Parse one part. One that cannot be read was listed when the ZIP was."""
        if part.can_be_read:
            problem = self._unless_stopped(lambda: parse_xml(self._archive.unpack(part), target))
            if problem is not None:
                self.gaps.add(_XML_GAPS[problem])

    def _unless_stopped[Result](self, read: Callable[[], Result]) -> Result | None:
        """What `read` returns, or None and a gap where a part could not be unpacked to its end."""
        try:
            return read()
        except DamagedError:
            self.gaps.add(ReadGap.DAMAGED)
        except TooLargeError:
            self.gaps.add(ReadGap.TOO_LARGE_PART)
        return None


def _group_of(observation: Observation) -> str:
    """What shares the room in the result with others: one field, or all that have no fixed name."""
    kind, field = observation.kind, observation.field
    if kind in MADE_UP_NAMES:
        return kind
    try:
        category_of(kind, field)
    except UnknownFieldError:
        return _UNKNOWN
    return field


def _relationships_key(source: str) -> str:
    folder, slash, name = source.rpartition("/")
    return f"{folder}{slash}_rels/{name}.rels"
