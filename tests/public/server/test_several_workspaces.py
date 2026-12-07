"""One question over several workspaces: each searched in its own scope, side by side, the
ranked lists fused by reciprocal rank with each workspace weighted the same, and each result
naming the workspace it came from. Invented workspaces and passages only."""
from __future__ import annotations

from collections.abc import Sequence
from pathlib import Path
from typing import Any

import pytest
from fastapi.testclient import TestClient
from neo4j_graphrag.types import RetrieverResultItem

from graphme.adapters.storage import local_neo4j
from graphme.adapters.storage.graph_rag import (
    GraphNotEmbedded,
    GraphRag,
    GraphSource,
    Turn,
)
from graphme.server import create_app, state
from graphme.server.state import Demo
from graphme.server.workspaces import FIRST
from tests.public.server.conftest import SETTINGS, FakeSpace

BASE = "http://127.0.0.1:8765"


class _Rag:
    """A workspace's search: the same document ids in every workspace (ids are content-derived),
    each passage's words naming the workspace it is in. One never embedded has no vector
    index, and is refused whether or not it is asked by words alone, as `GraphRag` is."""
    def question_period(self, question: str, history: Any = ()) -> Any:
        return None  # the split names no period

    def __init__(self, workspace: str, *, embedded: bool = True) -> None:
        self.workspace, self.embedded = workspace, embedded
        self.text_only = False
        self.answered_from: list[str] = []
        self.history: list[Turn] = []
        self.answered_after: list[Turn] = []

    def _check(self) -> None:
        if not self.embedded:
            raise GraphNotEmbedded("no vector index")

    def find(self, question: str, *, documents: int,
             history: Sequence[Turn] = (), only: Any = None) -> list[GraphSource]:
        self._check()
        self.history = list(history)
        return [GraphSource(id=f"{doc}:{n}", score=0.5, document_id=doc, file=f"{doc}.docx",
                            members=[f"{doc}-u{n}"], context=f"{self.workspace} {doc} {n}")
                for doc in ("memo", "spec") for n in (0, 1)][: 2 * documents]

    def read(self, question: str, *, documents: int,
             history: Sequence[Turn] = (), only: Any = None) -> list[RetrieverResultItem]:
        return [RetrieverResultItem(content=s.context, metadata={
                    "id": s.id, "score": s.score, "document_id": s.document_id, "file": s.file,
                    "members": s.members, "linked": [], "modified": None, "origin": None})
                for s in self.find(question, documents=documents, history=history)]

    def last_queries(self, question: str, history: Sequence[Turn] = ()) -> tuple[str, ...]:
        return (f"{question} as {self.workspace} searched it",)

    def pictures(self, items: list[RetrieverResultItem]) -> list[list[tuple[str, bytes]]]:
        assert all(str(i.content).startswith(self.workspace) for i in items)  # never crosses
        return [[] for _ in items]

    _check_answers = False
    written = GraphRag.written
    _link_discount = 0.85  # what `written` ranks linked documents with (`promoted`)

    def answered(self, question: str, items: list[RetrieverResultItem],
                 pictures: list[tuple[str, bytes]], history: Sequence[Turn] = ()) -> str:
        self.answered_from = [str(i.content) for i in items]
        self.answered_after = list(history)
        return "invented answer"


class _Graph:
    def __init__(self, settings: Any) -> None:
        self.settings = settings
        self.opened_space = self._space = FakeSpace()
        self._rag = _Rag(settings.workspace)

    def held_to(self, settings: Any, *, take: bool = False) -> _Graph:
        return type(self)(settings)

    def graph_space(self) -> FakeSpace:
        return self._space

    def rag(self) -> _Rag:
        return self._rag

    def forget_rag(self) -> None:
        pass

    def close(self) -> None:
        pass


@pytest.fixture
def demo_(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Demo:
    monkeypatch.setattr(state, "GraphMe", _Graph)
    monkeypatch.setattr(local_neo4j, "stop_graph", lambda graph: None)
    home = tmp_path / "home"
    return Demo(SETTINGS.model_copy(update={"local_neo4j": home, "workspace": FIRST}),
                renderer=None, root=home / "server")  # type: ignore[arg-type]


def _made(demo: Demo, name: str) -> str:
    return str(demo.workspaces.create(name)["id"])  # type: ignore[union-attr]


def test_a_search_over_two_workspaces_fuses_both_and_none_crosses(demo_: Demo) -> None:
    other = _made(demo_, "Invented project")
    client = TestClient(create_app(demo_), base_url=BASE)

    found = client.post("/v1/search", json={"question": "invented", "documents": 3,
                                            "workspaces": [FIRST, other]})

    assert found.status_code == 200, found.text
    sources = found.json()["sources"]
    # Ranks taken in turn, each workspace weighted the same; the same document id in two
    # workspaces is two documents, and the walk stops at the third.
    assert [(s["workspace"], s["id"]) for s in sources] == [
        (FIRST, "memo:0"), (other, "memo:0"), (FIRST, "memo:1"), (other, "memo:1"),
        (FIRST, "spec:0")]
    assert all(s["context"].startswith(s["workspace"]) for s in sources)


def test_one_workspace_is_searched_as_today_and_names_itself(demo_: Demo) -> None:
    client = TestClient(create_app(demo_), base_url=BASE)

    alone = client.post("/v1/search", json={"question": "invented", "documents": 1}).json()
    listed = client.post("/v1/search", json={"question": "invented", "documents": 1,
                                             "workspaces": []}).json()

    assert alone == listed
    assert [(s["workspace"], s["id"]) for s in alone["sources"]] == [
        (FIRST, "memo:0"), (FIRST, "memo:1")]


def test_a_workspace_never_embedded_adds_nothing_and_fails_nothing(demo_: Demo) -> None:
    other = _made(demo_, "Invented project")
    plain = _made(demo_, "Invented, never embedded")
    demo_.reader(plain)._rag.embedded = False  # type: ignore[attr-defined]
    client = TestClient(create_app(demo_), base_url=BASE)
    asked = {"question": "invented", "documents": 2, "workspaces": [plain, other]}

    found = client.post("/v1/search", json=asked)
    answered = client.post("/v1/ask", json=asked)

    assert found.status_code == 200, found.text
    assert {s["workspace"] for s in found.json()["sources"]} == {other}
    assert answered.status_code == 200, answered.text
    assert {s["workspace"] for s in answered.json()["sources"]} == {other}


def test_an_answer_reads_the_fused_passages_and_an_unknown_workspace_is_404(
    demo_: Demo
) -> None:
    other = _made(demo_, "Invented project")
    client = TestClient(create_app(demo_), base_url=BASE)

    answered = client.post("/v1/ask", json={"question": "invented", "documents": 2,
                                            "workspaces": [FIRST, other]})
    nowhere = client.post("/v1/search", json={"question": "invented",
                                              "workspaces": [FIRST, "no-such-workspace"]})

    assert answered.status_code == 200, answered.text
    assert answered.json()["answer"] == "invented answer"
    assert [(s["workspace"], s["id"]) for s in answered.json()["sources"]] == [
        (FIRST, "memo:0"), (other, "memo:0"), (FIRST, "memo:1"), (other, "memo:1")]
    assert nowhere.status_code == 404


def test_a_follow_up_over_two_workspaces_takes_its_turns_to_each(demo_: Demo) -> None:
    other = _made(demo_, "Invented project")
    client = TestClient(create_app(demo_), base_url=BASE)
    turns = [{"question": "What does the invented memo follow?", "answer": "The spec."}]

    answered = client.post("/v1/ask", json={"question": "And its hold time?", "documents": 2,
                                            "workspaces": [FIRST, other], "history": turns})

    assert answered.status_code == 200, answered.text
    said = [Turn("What does the invented memo follow?", "The spec.")]
    assert demo_.rag().history == said and demo_.reader(other).rag().history == said  # type: ignore[attr-defined]
    assert demo_.rag().answered_after == said  # type: ignore[attr-defined]
    assert answered.json()["queries"] == [f"And its hold time? as {FIRST} searched it"]


def test_an_answer_over_two_workspaces_streams_its_stages(demo_: Demo) -> None:
    other = _made(demo_, "Invented project")
    client = TestClient(create_app(demo_), base_url=BASE)

    streamed = client.post("/v1/ask", json={"question": "invented", "documents": 1,
                                            "workspaces": [FIRST, other]},
                           headers={"Accept": "text/event-stream"})

    names = [line.removeprefix("event: ") for line in streamed.text.splitlines()
             if line.startswith("event: ")]
    assert names == ["searched", "answered", "checked"], streamed.text


def _asked(demo: Demo, thread_id: str) -> None:
    """A question kept in the conversation: one never asked is not listed."""
    from graphme.server import models

    demo.thread_store(thread_id).append(
        thread_id, models.ThreadTurn(question="invented", asked_at=1.0))


def test_a_universe_conversation_asks_every_workspace_and_is_listed_in_each(demo_: Demo) -> None:
    other = _made(demo_, "Invented project")
    client = TestClient(create_app(demo_), base_url=BASE)
    mine = client.post("/v1/threads", json={"scope": None}).json()
    _asked(demo_, mine["id"])

    made = client.post("/v1/threads", json={"scope": None, "workspace": "universe"})

    assert made.status_code == 200, made.text
    thread = made.json()
    assert thread["workspace"] == "universe"
    turn = client.post(f"/v1/threads/{thread['id']}/turns", json={"question": "invented",
                                                                 "documents": 3},
                       headers={"accept": "application/json"})
    assert turn.status_code == 200, turn.text
    assert {s["workspace"] for s in turn.json()["found"]["sources"]} == {FIRST, other}
    # Listed beside the open workspace's own conversations, wherever the reader is.
    assert {t["id"] for t in client.get("/v1/threads").json()} == {mine["id"], thread["id"]}
    assert client.get(f"/v1/threads/{thread['id']}").json()["workspace"] == "universe"
    assert client.delete(f"/v1/threads/{thread['id']}").status_code == 200


def test_the_universe_is_the_default_and_opens_at_start_asking_every_workspace(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(state, "GraphMe", _Graph)
    monkeypatch.setattr(local_neo4j, "stop_graph", lambda graph: None)
    home = tmp_path / "home"
    settings = SETTINGS.model_copy(update={"local_neo4j": home, "workspace": FIRST})
    demo = Demo(settings, renderer=None, root=home / "server")  # type: ignore[arg-type]
    other = _made(demo, "Invented project")
    client = TestClient(create_app(demo), base_url=BASE)

    listed = client.get("/v1/workspaces").json()
    assert listed["default"] == "universe" and listed["universe"] is True
    # A conversation begun with no workspace named asks every one.
    assert client.post("/v1/threads", json={"scope": None}).json()["workspace"] == "universe"

    # Another made the default: the next start opens it, not the universe.
    chosen = client.put("/v1/workspaces/default", json={"workspace": other}).json()
    assert chosen["default"] == other
    again = Demo(settings, renderer=None, root=home / "server")  # type: ignore[arg-type]
    after = TestClient(create_app(again), base_url=BASE).get("/v1/workspaces").json()
    assert after["active"] == other and after["universe"] is False


def test_opening_a_workspace_leaves_the_universe_and_opening_the_universe_keeps_the_graph(
    demo_: Demo
) -> None:
    other = _made(demo_, "Invented project")
    client = TestClient(create_app(demo_), base_url=BASE)

    opened = client.post(f"/v1/workspaces/{other}/open").json()
    assert opened["active"] == other and opened["universe"] is False
    assert client.post("/v1/threads", json={"scope": None}).json()["workspace"] == other

    back = client.post("/v1/workspaces/universe/open").json()
    assert back["universe"] is True and back["active"] == other  # managed: the one last open
    assert client.put("/v1/workspaces/default",
                      json={"workspace": "no-such"}).status_code == 404


def test_the_default_deleted_falls_back_to_the_universe(demo_: Demo) -> None:
    other = _made(demo_, "Invented project")
    client = TestClient(create_app(demo_), base_url=BASE)
    client.put("/v1/workspaces/default", json={"workspace": other})

    assert client.delete(f"/v1/workspaces/{other}").json()["default"] == "universe"


def test_every_workspaces_conversations_are_listed_each_naming_its_workspace(demo_: Demo) -> None:
    other = _made(demo_, "Invented project")
    client = TestClient(create_app(demo_), base_url=BASE)
    here = client.post("/v1/threads", json={"scope": None, "workspace": FIRST}).json()
    there = client.post("/v1/threads", json={"scope": None, "workspace": other}).json()
    everywhere = client.post("/v1/threads", json={"scope": None, "workspace": "universe"}).json()
    for made in (here, there, everywhere):
        _asked(demo_, made["id"])

    listed = client.get("/v1/threads", params={"every": True}).json()

    assert {(t["id"], t["workspace"]) for t in listed} == {
        (here["id"], FIRST), (there["id"], other), (everywhere["id"], "universe")}


def _filled(demo: Demo) -> str:
    """Two workspaces with a document each, and a line between the open one's two."""
    other = _made(demo, "Field notes")
    demo.reader(None).graph_space().documents = [  # type: ignore[attr-defined]
        {"id": "memo", "label": "memo.docx", "title": None, "mentions": 1},
        {"id": "spec", "label": "spec.docx", "title": None, "mentions": 0}]
    demo.reader(None).graph_space().links = [  # type: ignore[attr-defined]
        {"from": "memo", "to": "spec", "count": 2, "matched_by": ["number"]}]
    demo.reader(other).graph_space().documents = [  # type: ignore[attr-defined]
        {"id": "visit", "label": "visit.eml", "title": None, "mentions": 0}]
    return other


def test_every_workspaces_documents_are_mapped_each_naming_its_workspace(demo_: Demo) -> None:
    other = _filled(demo_)
    with TestClient(create_app(demo_), base_url=BASE) as client:
        drawn = client.get("/v1/graph/map", params={"every": True}).json()
        alone = client.get("/v1/graph/map").json()
    assert {(d["id"], d["workspace"]) for d in drawn["documents"]} == {
        ("memo", FIRST), ("spec", FIRST), ("visit", other)}
    assert drawn["total"] == 3 and [x["from"] for x in drawn["links"]] == ["memo"]
    assert {d["id"] for d in alone["documents"]} == {"memo", "spec"}  # the open one's, as before


def test_every_workspaces_documents_are_listed_each_naming_its_workspace(demo_: Demo) -> None:
    other = _filled(demo_)
    with TestClient(create_app(demo_), base_url=BASE) as client:
        listed = client.get("/v1/documents", params={"every": True}).json()["items"]
    assert {(i["document_id"], i["workspace"]) for i in listed if i["in_space"]} == {
        ("memo", FIRST), ("spec", FIRST), ("visit", other)}


def test_every_workspaces_map_shares_its_room_so_a_busy_one_never_fills_it(
        demo_: Demo, monkeypatch: pytest.MonkeyPatch) -> None:
    from graphme.server import app as app_module
    monkeypatch.setattr(app_module, "MAP_LIMIT", 4)
    other = _made(demo_, "Invented mailbox")
    demo_.reader(None).graph_space().documents = [  # type: ignore[attr-defined]
        {"id": f"doc{n}", "label": f"doc{n}.docx", "title": None, "mentions": 0} for n in range(3)]
    mail = [{"id": f"m{n}", "label": f"m{n}.eml", "title": None, "mentions": 0} for n in range(6)]
    demo_.reader(other).graph_space().documents = mail  # type: ignore[attr-defined]
    demo_.reader(other).graph_space().links = [  # type: ignore[attr-defined]
        {"from": f"m{n}", "to": f"m{n + 1}", "count": 1, "matched_by": ["reply"]} for n in range(5)]
    with TestClient(create_app(demo_), base_url=BASE) as client:
        drawn = client.get("/v1/graph/map", params={"every": True}).json()
    shown = [d["workspace"] for d in drawn["documents"]]
    assert drawn["total"] == 9 and shown.count(FIRST) == 2 and shown.count(other) == 2
