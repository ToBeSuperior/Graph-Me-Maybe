"""An answer no longer wanted -- its reader stopped the turn while the passages were still
being found -- is not asked of the model: no call is paid for that nobody will read."""
from __future__ import annotations

from types import SimpleNamespace

import pytest

from graphme.adapters.storage import graph_rag
from graphme.adapters.storage.graph_rag import GraphRag


def _rag(asked: list[str]) -> GraphRag:
    rag = GraphRag(SimpleNamespace(driver=None), embedder=None,  # type: ignore[arg-type]
                   endpoint=None, client=None, model="m", dimensions=3,  # type: ignore[arg-type]
                   relevance_floor=0.0, dense_weight=0.6, rrf_k=60)
    rag.answered = lambda question, *_: asked.append(question) or "an answer"  # type: ignore[method-assign,func-returns-value]
    return rag


def test_an_answer_stopped_before_it_is_asked_is_never_asked() -> None:
    asked: list[str] = []
    token = graph_rag.WANTED.set(lambda: False)
    try:
        with pytest.raises(graph_rag.Unwanted):
            _rag(asked).written("Hold time?", [], [])
    finally:
        graph_rag.WANTED.reset(token)
    assert asked == []


def test_an_answer_still_wanted_is_asked() -> None:
    asked: list[str] = []
    assert _rag(asked).written("Hold time?", [], []).text == "an answer"
    assert asked == ["Hold time?"]
