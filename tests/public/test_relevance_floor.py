"""Whether a passage is about the question is not told by rank -- every search has a first -- but
by its cosine reaching the floor or by it holding the question's words (`every_word`)."""

from __future__ import annotations

from graphme.adapters.storage.hybrid_search import every_word


def test_every_word_is_asked_for_whole() -> None:
    assert every_word("가스켓 재질은?") == '("가스켓" AND ("재질은" OR "재질"))'


def test_a_named_number_alone_is_enough() -> None:
    number = '("q123456-7890" OR (q123456 AND /7890[가-힣]+/))'
    assert every_word("Q123456-7890 문서 요약") == (
        f'({number} AND "문서" AND "요약") OR ({number})')


def test_no_word_asks_for_nothing() -> None:
    assert every_word("?") == ""
    assert every_word("K4417") == '(("k4417" OR (/k4417[가-힣]+/)))'


def test_the_identifiers_a_question_names_are_said_apart() -> None:
    from graphme.adapters.storage.hybrid_search import named_identifiers

    assert named_identifiers("X9ZZT-07 검사 결과는?") == ["x9zzt-07"]
    assert named_identifiers("가스켓 재질은?") == []
