"""What the worker would return for the bytes of a file, in the forms the tests compare."""

import io

from exposure_check.adapters.byte_reader import mark_disk_errors
from exposure_check.adapters.worker import inspect_file
from exposure_check.core.file_read import (
    MAX_RESULT_BYTES,
    FileRead,
    MetadataKind,
    ReadGap,
    encode_result,
    parse_result,
)
from exposure_check.core.rules import judge


def read(raw: bytes) -> FileRead:
    """Through the encoding that a worker's answer goes through, and back."""
    encoded = encode_result(inspect_file(mark_disk_errors(io.BytesIO(raw))))
    assert len(encoded) <= MAX_RESULT_BYTES
    return parse_result(encoded)


def gaps(raw: bytes) -> set[ReadGap]:
    inspection = read(raw).inspection
    assert inspection is not None
    return set(inspection.gaps)


def found(raw: bytes) -> dict[str, list[tuple[str, str]]]:
    """The fields and values of each category in the report."""
    inspection = read(raw).inspection
    assert inspection is not None
    findings, _ = judge(inspection.observations)
    return {
        finding.category.key.value: [(field.field, field.value.shown) for field in finding.fields]
        for finding in findings
    }


def unknown(raw: bytes) -> list[tuple[MetadataKind, str]]:
    """The names that the report lists as not checked."""
    inspection = read(raw).inspection
    assert inspection is not None
    _, fields = judge(inspection.observations)
    return [] if fields is None else [(name.kind, name.field) for name in fields.names]


def is_clean(raw: bytes) -> bool:
    """Whether the report would say that nothing was found, with nothing left unchecked."""
    inspection = read(raw).inspection
    return inspection is not None and not inspection.gaps and not found(raw) and not unknown(raw)
