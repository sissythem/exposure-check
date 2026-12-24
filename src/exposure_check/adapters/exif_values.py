"""Turn the values that Pillow decodes from EXIF into the values we report."""

import math
import warnings
from typing import Final, cast

from PIL import ExifTags, Image, TiffImagePlugin

from exposure_check.adapters.text import decode_text, decode_utf16
from exposure_check.core.file_read import Value, ValueForm

_DEGREES_MINUTES_SECONDS: Final = 3
# Above this a float no longer holds every whole number.
_LARGEST_EXACT_FLOAT: Final = 2**53


def pillow_value(exif: Image.Exif, tag: int) -> object:
    """A tag's value as Pillow decodes it, or None when it is not there or cannot be decoded."""
    with warnings.catch_warnings():
        warnings.simplefilter("ignore")
        # Pillow raises a KeyError for some tags with the wrong number of values,
        # and `get` turns that into None too.
        return exif.get(tag)


def numbers_in(value: object) -> tuple[int | float, ...]:
    """A value of Pillow's as numbers. A zero denominator gives nan."""
    parts = cast(tuple[object, ...], value) if isinstance(value, tuple) else (value,)
    return tuple(_number(part) for part in parts)


def _number(part: object) -> int | float:
    if isinstance(part, int):
        return part
    if isinstance(part, TiffImagePlugin.IFDRational) and not part.denominator:
        return math.nan
    return float(part)  # pyright: ignore[reportArgumentType] # Pillow gives only numbers for the types that are neither text nor bytes


def numbers_value(numbers: tuple[int | float, ...]) -> Value:
    """The numbers with every digit they have."""
    shown = ", ".join(map(_digits, numbers))
    return Value(ValueForm.NUMBERS, shown, len(shown))


def _digits(number: float) -> str:
    if isinstance(number, float) and number.is_integer() and abs(number) <= _LARGEST_EXACT_FLOAT:
        return str(int(number))
    return str(number)


def readable_text(raw: bytes) -> str | None:
    """`raw` as text when every byte of it is, and None for anything else."""
    try:
        text = raw.rstrip(b"\0").decode("utf-8")
    except UnicodeDecodeError:
        return None
    return text if all(letter.isprintable() or letter in "\t\r\n" for letter in text) else None


def coded_text(raw: bytes, *, is_big_endian: bool) -> str | None:
    """A text that starts with the name of its encoding, or None when it names none we know."""
    code, rest = raw[:8], raw[8:]
    if code == b"UNICODE\0":
        return decode_utf16(rest, is_big_endian=is_big_endian)
    if code == b"JIS\0\0\0\0\0":
        return rest.decode("iso2022_jp", "replace")
    if code in {b"ASCII\0\0\0", bytes(8)}:
        return decode_text(rest)
    return None


def position_of(exif: Image.Exif) -> Value | None:
    """Latitude and longitude in decimal degrees, or None when a part is missing or unusable."""
    latitude = _degrees(exif, ExifTags.GPS.GPSLatitudeRef, "NS", limit=90)
    longitude = _degrees(exif, ExifTags.GPS.GPSLongitudeRef, "EW", limit=180)
    if latitude is None or longitude is None:
        return None
    # Seven decimals are about a centimetre. Adding 0 turns -0 into 0.
    shown = ", ".join(
        f"{round(degrees, 7) + 0:.7f}".rstrip("0").rstrip(".") for degrees in (latitude, longitude)
    )
    return Value(ValueForm.NUMBERS, shown, len(shown))


def _degrees(exif: Image.Exif, ref_tag: int, directions: str, *, limit: int) -> float | None:
    """One half of a position. Its value is in the tag after the one with its direction."""
    direction = pillow_value(exif, ref_tag)
    value = pillow_value(exif, ref_tag + 1)
    if not isinstance(direction, str) or isinstance(value, str | bytes | None):
        return None
    letter = direction.strip("\0 ").upper()
    numbers = numbers_in(value)
    if letter not in set(directions) or len(numbers) > _DEGREES_MINUTES_SECONDS:
        return None
    if not all(math.isfinite(number) and number >= 0 for number in numbers):
        return None
    degrees = sum(number / 60**power for power, number in enumerate(numbers))
    if degrees > limit:
        return None
    return -degrees if letter in "SW" else degrees
