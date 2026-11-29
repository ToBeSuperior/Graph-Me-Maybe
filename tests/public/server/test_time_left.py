"""How long a build's reading still takes, told from the pace it has kept: documents read (one
being read counts as far as it has come) a second, over what is left of those found so far."""
from __future__ import annotations

from graphme.server.jobs import time_left


def test_the_pace_so_far_tells_the_time_left() -> None:
    # Ten read in 100 s; ninety of the hundred found still to read: 900 s.
    assert time_left(began=(1000.0, 0.0), now=1100.0, read=10.0, found=100) == 900


def test_documents_found_later_add_to_what_is_left_not_to_the_pace() -> None:
    # Five were read before the pace was taken; the walk has since found a thousand.
    assert time_left(began=(1000.0, 5.0), now=1100.0, read=25.0, found=1000) == 4875


def test_no_time_is_told_before_anything_moved() -> None:
    assert time_left(began=(1000.0, 2.0), now=1100.0, read=2.0, found=50) is None
    assert time_left(began=None, now=1100.0, read=5.0, found=50) is None
