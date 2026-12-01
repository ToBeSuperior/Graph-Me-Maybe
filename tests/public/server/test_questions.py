"""Questions over the graph space: what they find, what they are answered with, and why one
is not."""
from __future__ import annotations

from typing import Any

from fastapi.testclient import TestClient

from graphme.adapters.storage.graph_rag import (
    MAX_DOCUMENTS,
    Claim,
    GraphAnswer,
    GraphNotEmbedded,
    GraphSource,
    LinkedDocument,
    Turn,
)
from graphme.server import app as server_app
from graphme.server.state import Demo


class FakeRag:
    def question_period(self, question: str, history: Any = ()) -> Any:
        return None  # the split names no period

    text_only = False

    def __init__(self, failure: Exception | None = None) -> None:
        self.asked: list[int] = []
        self.failure = failure

    def ask(self, question: str, *, documents: int,
           history: Any = (), only: Any = None, shown: Any = None) -> GraphAnswer:
        if self.failure:
            raise self.failure
        self.asked.append(documents)
        return GraphAnswer(
            text="합격 [spec.docx]",
            sources=[GraphSource(id="d:0", score=0.9, document_id="d", file="spec.docx",
                                 members=["n1"], context="spec.docx\n합격")],
        )

    def find(self, question: str, *, documents: int,
             history: Any = (), only: Any = None) -> list[GraphSource]:
        if self.failure:
            raise self.failure
        return [GraphSource(id="d:0", score=0.9, document_id="d", file="memo.docx",
                            members=["n1"], context="memo", linked=[LinkedDocument(
                                document_id="s", file="spec.docx", hop=2, via="d",
                                direction="cites", passages=[])])][:documents]

    def last_queries(self, question: str, history: Any = ()) -> tuple[str, ...]:
        return (question,)


def _asking(demo: Demo, rag: Any) -> None:
    demo.graph._rag = rag


def test_a_question_is_answered_with_its_sources_and_a_bad_one_is_told_why(
    demo: Demo, client: TestClient
) -> None:
    rag = FakeRag()
    _asking(demo, rag)

    answered = client.post("/v1/ask", json={"question": "판정은?"})
    assert answered.status_code == 200
    assert answered.json()["sources"][0]["members"] == ["n1"]
    assert rag.asked == [demo.settings.retrieval_documents]

    for documents in ("many", 0, MAX_DOCUMENTS + 1):
        told = client.post("/v1/ask", json={"question": "판정은?", "documents": documents})
        assert told.status_code == 400, documents
    # The old name is read as the number of documents.
    assert client.post("/v1/ask", json={"question": "판정은?", "top_k": 3}).status_code == 200
    assert rag.asked[-1] == 3
    assert client.post("/v1/ask", json={"question": " "}).status_code == 400


def test_an_answer_carries_its_checked_claims(demo: Demo, client: TestClient) -> None:
    class CheckedRag(FakeRag):
        def ask(self, question: str, *, documents: int,
               history: Any = (), only: Any = None, shown: Any = None) -> GraphAnswer:
            return GraphAnswer(text="합격 [spec.docx]", sources=[], checked=True, claims=[
                Claim("합격", False, "불합격", ["spec.docx"])])

    _asking(demo, CheckedRag())

    said = client.post("/v1/ask", json={"question": "판정은?"}).json()

    assert said["checked"] is True
    assert said["claims"] == [{"text": "합격", "supported": False, "correction": "불합격",
                               "files": ["spec.docx"]}]


def test_a_search_finds_documents_with_no_answer_written(demo: Demo, client: TestClient) -> None:
    _asking(demo, FakeRag())

    found = client.post("/v1/search", json={"question": "누설", "documents": 10})

    assert found.status_code == 200
    [source] = found.json()["sources"]
    assert source["file"] == "memo.docx" and source["linked"][0]["file"] == "spec.docx"
    assert "answer" not in found.json()
    assert client.post("/v1/search", json={"question": ""}).status_code == 400


def test_found_says_its_queries_and_a_follow_up_takes_its_turns(
    demo: Demo, client: TestClient
) -> None:
    class SplitRag(FakeRag):
        history: list[Turn] = []

        def find(self, question: str, *, documents: int,
                 history: Any = (), only: Any = None) -> list[GraphSource]:
            self.history = list(history)
            return super().find(question, documents=documents)

        def last_queries(self, question: str, history: Any = ()) -> tuple[str, ...]:
            return ("QP-9 hold time", "QP-9 유지 시간") if history else (question,)

    rag = SplitRag()
    _asking(demo, rag)
    turns = [{"question": "What does WO-1 follow?", "answer": "QP-9 [WO-1.docx]."}]

    found = client.post("/v1/search", json={"question": "Its hold time?", "history": turns})
    alone = client.post("/v1/search", json={"question": "Its hold time?"})

    assert found.status_code == 200, found.text
    assert found.json()["queries"] == ["QP-9 hold time", "QP-9 유지 시간"]
    assert alone.json()["queries"] == ["Its hold time?"]
    assert rag.history == []  # the last search was asked with no turns
    client.post("/v1/search", json={"question": "Its hold time?", "history": turns})
    assert rag.history == [Turn("What does WO-1 follow?", "QP-9 [WO-1.docx].")]


def test_a_mail_source_says_which_mail_it_came_from(demo: Demo, client: TestClient) -> None:
    origin = "from mail: Kim <kim@invented.test>, 견적, on 2026-10-12"

    class MailRag(FakeRag):
        def find(self, question: str, *, documents: int,
             history: Any = (), only: Any = None) -> list[GraphSource]:
            return [GraphSource(id="m:0", score=0.9, document_id="m", file="m.eml",
                                members=["n1"], context="견적", origin=origin)]

    _asking(demo, MailRag())

    [source] = client.post("/v1/search", json={"question": "견적"}).json()["sources"]

    assert source["origin"] == origin


def test_a_question_too_long_to_be_one_is_turned_away_before_any_model(
    demo: Demo, client: TestClient
) -> None:
    _asking(demo, FakeRag(AssertionError("never searched")))
    limit = server_app.MAX_QUESTION_CHARS

    for route in ("/v1/search", "/v1/ask"):
        told = client.post(route, json={"question": "가" * (limit + 1)})
        assert told.status_code == 400 and f"{limit:,}" in told.json()["detail"], route


def test_a_question_without_an_embedding_key_says_what_is_missing(client: TestClient) -> None:
    """The test settings' embedder has no key to embed with: GraphMe says which is needed."""
    told = client.post("/v1/ask", json={"question": "x"})

    assert told.status_code == 503 and "GRAPHME_EMBEDDING_PROVIDER" in told.json()["detail"]


def test_a_space_not_embedded_yet_is_a_409(demo: Demo, client: TestClient) -> None:
    _asking(demo, FakeRag(GraphNotEmbedded("embed the graph space first")))

    told = client.post("/v1/search", json={"question": "x"})

    assert told.status_code == 409 and told.json()["detail"] == "embed the graph space first"


def test_a_model_that_fails_is_a_502_said_without_this_machines_paths(
    demo: Demo, client: TestClient
) -> None:
    _asking(demo, FakeRag(RuntimeError("/private/path/of/this/machine")))

    told = client.post("/v1/ask", json={"question": "x"})

    assert told.status_code == 502 and "/private/path" not in told.json()["detail"]


def test_a_question_with_the_space_down_is_a_503(demo: Demo) -> None:
    def down() -> None:
        raise ConnectionError("no Neo4j")

    demo.graph._space = None  # never opened
    demo.graph.graph_space = down  # type: ignore[method-assign]
    client = TestClient(server_app.create_app(demo, web=None), base_url="http://127.0.0.1:8765",
                        raise_server_exceptions=False)

    for route in ("/v1/ask", "/v1/search"):
        assert client.post(route, json={"question": "x"}).status_code == 503, route


def test_a_graph_db_lost_mid_question_is_a_503_not_a_model_failure(demo: Demo) -> None:
    """Reached once and lost since: still the graph DB that cannot be reached (503)."""
    from neo4j.exceptions import ServiceUnavailable

    _asking(demo, FakeRag(ServiceUnavailable("invented: connection lost")))
    client = TestClient(server_app.create_app(demo, web=None), base_url="http://127.0.0.1:8765",
                        raise_server_exceptions=False)

    told = client.post("/v1/ask", json={"question": "x"})
    assert told.status_code == 503 and "invented" not in told.json()["detail"]
