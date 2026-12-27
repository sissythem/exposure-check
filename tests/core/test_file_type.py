import pytest

from exposure_check.core.file_type import HEAD_LENGTH, FileType, detect_file_type

# The start of a real file of each type, as its format defines it.
HEADS = {
    "jpeg": (b"\xff\xd8\xff\xe1\x00\x18Exif\x00\x00", FileType.JPEG),
    "png": (b"\x89PNG\r\n\x1a\n\x00\x00\x00\r", FileType.PNG),
    "tiff, little-endian": (b"II*\x00\x08\x00\x00\x00", FileType.TIFF),
    "tiff, big-endian": (b"MM\x00*\x00\x00\x00\x08", FileType.TIFF),
    "bigtiff, little-endian": (b"II+\x00\x08\x00\x00\x00", FileType.TIFF),
    "bigtiff, big-endian": (b"MM\x00+\x00\x08\x00\x00", FileType.TIFF),
    "webp": (b"RIFF\x24\x00\x00\x00WEBPVP8 ", FileType.WEBP),
    "pdf": (b"%PDF-1.7\n%\xe2\xe3\xcf\xd3", FileType.PDF),
    "zip": (b"PK\x03\x04\x14\x00\x06\x00\x08\x00", FileType.ZIP),
    "ole": (b"\xd0\xcf\x11\xe0\xa1\xb1\x1a\xe1\x00\x00", FileType.OLE),
}


@pytest.mark.parametrize(("head", "expected"), HEADS.values(), ids=HEADS)
def test_each_type_is_told_by_its_first_bytes(head: bytes, expected: FileType) -> None:
    assert detect_file_type(head[:HEAD_LENGTH]) is expected


@pytest.mark.parametrize("head", [head for head, _ in HEADS.values()], ids=HEADS)
def test_a_signature_after_the_first_byte_does_not_count(head: bytes) -> None:
    assert detect_file_type(b"\n" + head) is None


@pytest.mark.parametrize(
    "head",
    [
        pytest.param(b"", id="empty"),
        pytest.param(b"%PDF", id="cut short"),
        pytest.param(b"RIFF\x24\x00\x00\x00WAVEfmt ", id="another RIFF format"),
        pytest.param(b"Quillfeather", id="text"),
    ],
)
def test_any_other_start_has_no_known_type(head: bytes) -> None:
    assert detect_file_type(head) is None


def test_every_type_has_a_signature_but_those_that_start_as_a_zip() -> None:
    in_a_zip = {FileType.WORD, FileType.EXCEL, FileType.POWERPOINT, FileType.OPEN_DOCUMENT}

    assert {file_type for _, file_type in HEADS.values()} == set(FileType) - in_a_zip
