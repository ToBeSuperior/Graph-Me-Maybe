"""The period a question names -- "지난달", "최근", "2025년 3분기", "last week" -- read by the
call that already splits the question (`SPLIT_SYSTEM`), told the day it is asked on: no model
call of its own. A period the model writes unreadably, or none, keeps the question open.
Invented questions; a fake model."""
from __future__ import annotations

import json
from datetime import date
from types import SimpleNamespace
from typing import Any

import httpx
import pytest

from graphme.adapters.chat import Endpoint
from graphme.adapters.embedding import Remembered
from graphme.adapters.storage import graph_rag
from graphme.adapters.storage.answer_prompt import SPLIT_SYSTEM
from graphme.adapters.storage.graph_rag import GraphRag


def _rag(answer: dict[str, Any], sent: list[str]) -> GraphRag:
    def handle(request: httpx.Request) -> httpx.Response:
        sent.append(json.loads(request.content)["messages"][-1]["content"])
        return httpx.Response(200, json={"choices": [{"message": {"content": json.dumps(answer)}}]})

    return GraphRag(
        SimpleNamespace(driver=None), embedder=None,  # type: ignore[arg-type]
        endpoint=Endpoint("chat_completions", "https://split.test/v1", "invented-chat", None),
        client=httpx.Client(transport=httpx.MockTransport(handle)), model="m", dimensions=3,
        relevance_floor=0.0, dense_weight=0.6, rrf_k=60, wait=lambda _: None,
    )


@pytest.fixture(autouse=True)
def _today(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(graph_rag, "today", lambda: date(2026, 12, 1))
    monkeypatch.setattr(graph_rag, "SPLITS", Remembered(256))


def test_the_split_is_told_the_day_and_reads_the_period() -> None:
    sent: list[str] = []
    rag = _rag({"queries": ["payment receipt"], "period": {
        "said": "지난달", "since": "2026-11-01", "until": "2026-11-30", "files": False}}, sent)

    period = rag.question_period("지난달 결제 영수증")

    assert period == (date(2026, 11, 1), date(2026, 11, 30), "지난달", False)
    assert "2026-12-01" in sent[0] and "Tuesday" in sent[0]
    assert rag._asked("지난달 결제 영수증")[0][0] == "payment receipt"
    assert len(sent) == 1  # the search after it reads the same split


def test_an_open_end_is_kept_open() -> None:
    rag = _rag({"queries": ["contracts"], "period": {
        "said": "since March", "since": "2026-03-01", "until": "", "files": False}}, [])

    assert rag.question_period("contracts since March") == (date(2026, 3, 1), None, "since March",
                                                                    False)


@pytest.mark.parametrize("period", [None, {"said": "lately", "since": "soon", "until": "",
                                              "files": False},
                                    {"said": "", "since": "", "until": "", "files": False}])
def test_no_period_or_an_unreadable_one_keeps_the_question_open(period: Any) -> None:
    rag = _rag({"queries": ["quotes"], "period": period}, [])

    assert rag.question_period("quotes") is None


def test_the_split_is_asked_for_the_period() -> None:
    assert "`period`" in SPLIT_SYSTEM and "YYYY-MM-DD" in SPLIT_SYSTEM


def test_a_question_naming_a_period_is_also_searched_as_written() -> None:
    # The period's words are what the question asks about ("3분기 영업이익"): a search over
    # every date still weighs them, beside the query the split wrote without them.
    rag = _rag({"queries": ["operating income"], "period": {
        "said": "3분기", "since": "2026-07-01", "until": "2026-09-30", "files": False}}, [])

    assert rag._asked("3분기 영업이익")[0] == ("operating income", "3분기 영업이익")


def test_the_split_says_whether_the_period_dates_the_files_themselves() -> None:
    """"지난주에 받은 메일" dates the mail itself -- when it came -- and keeps the search to it;
    "3분기 영업이익" names what a report is about, which may be saved any day after."""
    rag = _rag({"queries": ["mail"], "period": {
        "said": "지난주에 받은", "since": "2026-11-23", "until": "2026-11-29", "files": True}}, [])

    assert rag.question_period("지난주에 받은 메일") == (
        date(2026, 11, 23), date(2026, 11, 29), "지난주에 받은", True)
    assert "`files`" in SPLIT_SYSTEM
