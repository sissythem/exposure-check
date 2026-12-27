"""Holds what an inspector found and did not read, up to the size a result may have."""

from typing import Final

from exposure_check.core.file_read import (
    MAX_RESULT_BYTES,
    MAX_TEXT_LENGTH,
    Inspection,
    Observation,
    ReadGap,
    encoded_length,
)

# Leaves room for the gaps and the shape around the observations.
_MAX_OBSERVED_BYTES: Final = MAX_RESULT_BYTES - 4096


class FullError(Exception):
    """The result holds as much as it may."""


class Collector:
    def __init__(self) -> None:
        self.gaps: set[ReadGap] = set()
        self._observations: list[Observation] = []
        self._bytes_left = _MAX_OBSERVED_BYTES

    def result(self) -> Inspection:
        # In the enum's order, so that two runs on one file agree.
        gaps = tuple(gap for gap in ReadGap if gap in self.gaps)
        return Inspection(tuple(self._observations), gaps)

    def observe(self, observation: Observation) -> None:
        # A file can give a field any name, or none.
        field = observation.field[:MAX_TEXT_LENGTH] or "(no name)"
        kept = Observation(observation.kind, field, observation.value)
        self._bytes_left -= encoded_length(kept)
        if self._bytes_left < 0:
            raise FullError
        self._observations.append(kept)
