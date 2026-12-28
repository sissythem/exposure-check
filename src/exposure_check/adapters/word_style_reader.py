"""Read the definitions of the styles in a Word file, for what they hide."""

from collections.abc import Mapping
from typing import Final

from exposure_check.adapters.office_namespaces import attribute_value
from exposure_check.core.word_styles import Style, StyleSheet, is_off

# What a style is for when it does not say.
_USUAL_TYPE: Final = "paragraph"


class StyleReader:
    """The style that is open, if any. Each goes to the style sheet when it ends."""

    def __init__(self, sheet: StyleSheet) -> None:
        self._sheet = sheet
        self._open: Style | None = None

    def open(self, attributes: Mapping[str, str]) -> None:
        default = attribute_value(attributes, "default")
        self._open = Style(
            name=attribute_value(attributes, "styleId"),
            type=attribute_value(attributes, "type") or _USUAL_TYPE,
            is_default=bool(default) and not is_off(default),
        )

    def set_based_on(self, attributes: Mapping[str, str]) -> None:
        if self._open is not None:
            self._open.based_on = attribute_value(attributes)

    def set_hidden(self, owner: str, *, is_hidden: bool) -> None:
        """Take a setting that hides text or shows it. `owner` is the element it belongs to."""
        if owner == "w:rPrDefault":
            self._sheet.hides_by_default |= is_hidden
        elif self._open is not None and (
            owner == "w:style" or (owner == "w:tblStylePr" and is_hidden)
        ):
            # A style for a part of a table hides that part, whatever the rest says.
            self._open.is_hidden = is_hidden

    def close(self) -> None:
        if self._open is not None:
            self._sheet.add(self._open)
            self._open = None
