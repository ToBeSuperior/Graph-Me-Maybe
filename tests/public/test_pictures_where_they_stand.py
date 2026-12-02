"""A picture is sent where it stands in its passage, and the answer is told to read it.

A picture with no words of its own is not named in the passage's text: what stands where it was
is its caption, which a passage carries right after the picture. So a wordless picture is placed
before its caption's line -- placed by its label, which the text does not hold, it went to the
passage's top, beside the heading, away from what it shows.
"""
from __future__ import annotations

from graphme.adapters.storage.answer_prompt import SYSTEM
from graphme.adapters.storage.graph_rag import PICTURE_MARK, Picture, in_place

TEXT = "\n".join([
    "pumps.pdf > 2 Results",
    "The leak test ran on four valves.",
    "A bar chart of the pressure drop of each valve; valve C is the highest.",
    "Valve C was replaced.",
])


def test_a_wordless_picture_stands_before_its_caption() -> None:
    drawn: list[bytes] = []
    chart = Picture("chart", "A bar chart of the pressure drop of each valve; valve C is the "
                    "highest.", "Image 2", b"png", before=True)

    lines = in_place(TEXT, [chart], drawn).split("\n")

    assert lines[2] == f"[picture: Image 2]{PICTURE_MARK}"
    assert lines[3].startswith("A bar chart")
    assert drawn == [b"png"]


def test_a_picture_with_words_stands_after_them() -> None:
    drawn: list[bytes] = []
    photo = Picture("photo", "The leak test ran on four valves.", "Image 1", b"png")

    lines = in_place(TEXT, [photo], drawn).split("\n")

    assert lines[2] == f"[picture: Image 1]{PICTURE_MARK}"


def test_the_answer_is_told_the_pictures_are_context() -> None:
    assert "[picture:" in SYSTEM
