"""A question kept to the documents of a period: chosen on the page (`since`, `until`), or named
in the question ("지난달") and read with no model call. The search is handed only the documents
dated then, the answer says which period it kept to, and a period holding no document leaves
the search open, saying so. A fake GraphRAG; invented dates."""
from __future__ import annotations

from datetime import date, datetime, time
from typing import Any

from fastapi.testclient import TestClient

from graphme.server.state import Demo
from tests.public.server.test_questions import FakeRag


def _at(day: date) -> float:
    return datetime.combine(day, time(12)).timestamp()


DATED = {"sep": _at(date(2026, 9, 10)), "nov": _at(date(2026, 11, 10)),
         "dec": _at(date(2026, 12, 1))}


class Dated(FakeRag):
    def __init__(self) -> None:
        super().__init__()
        self.seen: list[Any] = []

    def find(self, question: str, *, documents: int, history: Any = (),
             only: Any = None) -> list[Any]:
        self.seen.append(only)
        return []

    def documents_between(self, start: float, end: float) -> set[str]:
        return {d for d, at in DATED.items() if start <= at < end}

    def question_period(self, question: str, history: Any = ()) -> Any:
        # As the split reads it: only "지난달" is a period here, and it dates the files
        # themselves when they were "받은" (received), not when it is what they are about.
        if "지난달" not in question:
            return None
        return date(2026, 11, 1), date(2026, 11, 30), "지난달", "받은" in question


def _rag(demo: Demo) -> Dated:
    rag = Dated()
    demo.graph._rag = rag  # type: ignore[attr-defined]
    return rag


def test_a_chosen_period_keeps_the_search_to_its_documents(demo: Demo,
                                                           client: TestClient) -> None:
    rag = _rag(demo)

    found = client.post("/v1/search", json={"question": "invented quote",
                                            "since": "2026-11-01", "until": "2026-11-30"}).json()

    assert rag.seen == [frozenset({"nov"})]
    assert found["period"] == {"since": "2026-11-01", "until": "2026-11-30", "said": None,
                               "kept": True}


def test_a_period_named_in_the_question_keeps_to_no_days_by_default(
    demo: Demo, client: TestClient
) -> None:
    # Every date is searched unless the question is asked to keep to its period: "3분기"
    # names what a document is about, seldom the day it was saved.
    rag = _rag(demo)

    found = client.post("/v1/search", json={"question": "지난달 견적서"}).json()

    assert rag.seen == [None] and found["period"] is None


def test_a_period_dating_the_files_themselves_keeps_to_them_by_default(
    demo: Demo, client: TestClient
) -> None:
    # "지난달 받은 견적서": the quotes received then, not every quote about last month.
    rag = _rag(demo)

    found = client.post("/v1/search", json={"question": "지난달 받은 견적서"}).json()

    assert rag.seen == [frozenset({"nov"})]
    assert found["period"]["said"] == "지난달" and found["period"]["kept"] is True


def test_every_date_asked_for_is_searched_even_for_files_dated_by_the_question(
    demo: Demo, client: TestClient
) -> None:
    rag = _rag(demo)

    found = client.post("/v1/search", json={"question": "지난달 받은 견적서",
                                            "read_period": False}).json()

    assert rag.seen == [None] and found["period"] is None


def test_a_period_named_in_the_question_is_read_when_asked(demo: Demo,
                                                           client: TestClient) -> None:
    rag = _rag(demo)

    found = client.post("/v1/search", json={"question": "지난달 견적서",
                                            "read_period": True}).json()

    assert rag.seen == [frozenset({"nov"})]
    assert found["period"]["said"] == "지난달" and found["period"]["kept"] is True


def test_the_question_is_not_read_for_a_period_when_told_not_to(demo: Demo,
                                                                client: TestClient) -> None:
    rag = _rag(demo)

    found = client.post("/v1/search", json={"question": "지난달 견적서",
                                            "read_period": False}).json()

    assert rag.seen == [None] and found["period"] is None


def test_a_period_with_no_documents_searches_everything_and_says_so(
    demo: Demo, client: TestClient
) -> None:
    rag = _rag(demo)

    found = client.post("/v1/search", json={"question": "invented",
                                            "since": "2020-01-01", "until": "2020-12-31"}).json()

    assert rag.seen == [None] and found["period"]["kept"] is False


def test_a_period_and_chosen_documents_both_hold(demo: Demo, client: TestClient) -> None:
    rag = _rag(demo)

    client.post("/v1/search", json={"question": "invented", "only": ["nov", "sep"],
                                    "since": "2026-10-01"})

    assert rag.seen == [frozenset({"nov"})]


def test_a_conversation_turn_is_kept_to_its_period() -> None:
    from graphme.server.models import Thread, TurnRequest
    from graphme.server.threads import question_of

    thread = Thread(id="t", workspace="w", created_at=0, updated_at=0)
    asked = question_of(thread, TurnRequest(
        question="invented", since=date(2026, 11, 1), until=date(2026, 11, 30),
        read_period=False))

    assert (asked.since, asked.until, asked.read_period) == (date(2026, 11, 1),
                                                             date(2026, 11, 30), False)
