"""Share out the room in a result, so that much of one thing cannot push out little of another.

A worker's answer has a limit. A document with thousands of deletions reaches
it, and the one name or hidden sentence at its end must still be in there.
"""

from collections.abc import Hashable
from dataclasses import dataclass, field


@dataclass(slots=True)
class _Group[Item]:
    items: list[tuple[int, Item, int]] = field(default_factory=list[tuple[int, Item, int]])
    size: int = 0
    is_cut: bool = False


class Shares[Item]:
    """Items in groups, of which the first ones of each group are kept.

    No group holds more than `room`, so the memory has a limit too.
    """

    def __init__(self, room: int) -> None:
        self._room = room
        self._groups: dict[Hashable, _Group[Item]] = {}
        self._count = 0

    def is_full(self, group: Hashable) -> bool:
        return group in self._groups and self._groups[group].is_cut

    def add(self, group: Hashable, item: Item, size: int) -> None:
        """Keep an item, unless its group has all it can ever get."""
        kept = self._groups.setdefault(group, _Group())
        if kept.size + size > self._room:
            kept.is_cut = True
            return
        self._count += 1
        kept.items.append((self._count, item, size))
        kept.size += size

    def select(self) -> tuple[list[Item], bool]:
        """What fits, in the order it was added, and whether anything was left out.

        What a small group does not need of its share goes to the larger ones.
        """
        selected: list[tuple[int, Item]] = []
        room = self._room
        is_cut = any(group.is_cut for group in self._groups.values())
        by_size = sorted(self._groups.values(), key=lambda group: group.size)
        for index, group in enumerate(by_size):
            share = room // (len(by_size) - index)
            for count, item, size in group.items:
                if size > share:
                    is_cut = True
                    break
                share -= size
                room -= size
                selected.append((count, item))
        selected.sort(key=lambda each: each[0])
        return [item for _, item in selected], is_cut
