"""How the room in a result is shared between what a file has much of and little of."""

import pytest

from exposure_check.core.shares import Shares


@pytest.mark.parametrize(
    ("groups", "expected", "is_cut"),
    [
        # All of it fits.
        ("aabab", [0, 1, 2, 3, 4], False),
        # `b` needs little, so `a` has the rest, in the order that things came in.
        ("aaaaaaaaaaab", [0, 1, 2, 3, 4, 5, 6, 7, 8, 11], True),
        ("aaaaaaaabbbbbbbbc", [0, 1, 2, 3, 8, 9, 10, 11, 12, 16], True),
    ],
)
def test_a_large_group_does_not_push_out_a_small_one(
    groups: str, expected: list[int], is_cut: bool
) -> None:
    shares: Shares[int] = Shares(room=10)
    for index, group in enumerate(groups):
        shares.add(group, index, 1)

    assert shares.select() == (expected, is_cut)


def test_a_group_keeps_no_more_than_could_ever_be_used() -> None:
    shares: Shares[int] = Shares(room=2)
    for index in range(3):
        assert not shares.is_full("a")
        shares.add("a", index, 1)

    assert shares.is_full("a")
    assert shares.select() == ([0, 1], True)
