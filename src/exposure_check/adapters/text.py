"""Turn bytes from a file into text, without failing and without guessing in silence."""


def decode_text(raw: bytes) -> str:
    """`raw` as UTF-8, which many programs write everywhere, or else as Latin-1.

    PNG and EXIF ask for Latin-1 or ASCII. Latin-1 gives every byte a character,
    and text in it is hardly ever valid UTF-8 by chance.
    """
    try:
        return raw.decode("utf-8")
    except UnicodeDecodeError:
        return raw.decode("latin-1")


def decode_utf16(raw: bytes, *, is_big_endian: bool) -> str:
    """`raw` as UTF-16. The order of its bytes is told by their content, where that shows it.

    Programs write UserComment in either order, whatever the file says.
    """
    zeros_first, zeros_second = raw[::2].count(0), raw[1::2].count(0)
    if zeros_first != zeros_second:
        is_big_endian = zeros_first > zeros_second
    return raw.decode("utf-16-be" if is_big_endian else "utf-16-le", "replace").lstrip("\ufeff")
