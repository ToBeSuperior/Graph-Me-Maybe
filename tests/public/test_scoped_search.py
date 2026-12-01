"""A question about chosen documents: only their passages, and only links inside them."""
from __future__ import annotations

from graphme.adapters.storage.graph_rag import collected, linked_within, linked_without, within


def _ranked() -> list[dict[str, str]]:
    return [{"id": f"{d}:{n}", "document_id": d} for n in range(3) for d in "abc"]


def _same(ids: list[str]) -> dict[str, str]:
    """Every document as it was chosen: none rebuilt since."""
    return {i: i for i in ids}


def test_only_keeps_passages_of_the_chosen_documents() -> None:
    taken = collected(within(_ranked(), frozenset({"b"})), 3)

    assert taken and {p["document_id"] for p in taken} == {"b"}
    assert len(within(_ranked(), None)) == 9  # no scope: everything


def test_linked_documents_outside_the_scope_are_not_brought() -> None:
    linked = [{"document_id": "a", "hop": 2, "via": "s"},
              {"document_id": "z", "hop": 2, "via": "s"},
              {"document_id": "a", "hop": 3, "via": "z"}]

    assert linked_within(linked, frozenset({"a"})) == [linked[0]]  # not hop 3 through z
    assert linked_within(linked, None) == linked


def test_only_naming_nothing_in_the_graph_finds_nothing() -> None:
    from types import SimpleNamespace

    from graphme.adapters.storage.graph_rag import GraphRag

    rag = GraphRag(SimpleNamespace(driver=None, version_pairs=list, current=_same), embedder=None,  # type: ignore[arg-type]
                   endpoint=None, client=None, model="m", dimensions=3,  # type: ignore[arg-type]
                   relevance_floor=0.0, dense_weight=0.6, rrf_k=60, wait=lambda _: None)
    rag._asked = lambda question, history=(): (("q",), (), "q", None)  # type: ignore[method-assign]
    rag._shared = lambda key, work: _ranked() if key[0] == "found" else work()  # type: ignore[method-assign]

    assert rag._found("invented", 3, only=frozenset({"deleted-since"})) == []


def _scoped_query(text_only: bool) -> tuple[str, dict[str, object]]:
    from types import SimpleNamespace

    from graphme.adapters.storage.hybrid_search import _OnceRetriever

    sent: list[tuple[str, dict[str, object]]] = []

    class Driver:
        def execute_query(self, query: str, params: dict[str, object], **_: object) -> tuple:
            sent.append((query, params))
            return [], None, None

    retriever = object.__new__(_OnceRetriever)  # the constructor checks real indexes
    retriever.__dict__.update(
        driver=Driver(), floor=0.0, dense_weight=0.6, rrf_k=60, vector_index_name="v",
        fulltext_index_name="t", retrieval_query="RETURN 1", vector_property="embedding",
        embedder=None if text_only else SimpleNamespace(embed_query=lambda q: [1.0, 0.0]),
        text_only=text_only, scope=SimpleNamespace(cypher=lambda q: q), neo4j_database=None)
    retriever.fused("invented", {"b"})
    return sent[0]


def test_a_chosen_document_below_the_unscoped_depth_is_still_found() -> None:
    """Only the chosen documents' passages are scored: the dense side by their own vectors,
    the words side read to the end of the index's matches, keeping the chosen ones."""
    from graphme.adapters.storage.hybrid_search import _FUSED

    query, params = _scoped_query(text_only=False)

    assert params["only"] == ["b"] and params["vector_property"] == "embedding"
    assert "vector.similarity.cosine(node[$vector_property], $query_vector)" in query
    assert query.count("node.document_id IN $only") == 3  # dense, words, every word
    assert "node.document_id IN $only" not in _FUSED  # the unscoped search is untouched


def test_a_scoped_query_never_asks_for_the_whole_index_top_k() -> None:
    for text_only in (False, True):
        query, params = _scoped_query(text_only)

        assert "db.index.vector.queryNodes" not in query
        assert "limit:" not in query and "reach" not in params
        assert query.count("db.index.fulltext.queryNodes") == 2


def test_linked_documents_left_out_are_not_brought_nor_what_hangs_from_them() -> None:
    linked = [{"document_id": "a", "hop": 2, "via": "s"},
              {"document_id": "z", "hop": 2, "via": "s"},
              {"document_id": "y", "hop": 3, "via": "z"}]

    assert linked_without(linked, frozenset({"z"})) == [linked[0]]
    assert linked_without(linked, frozenset()) == linked


def test_a_document_left_out_has_no_passage_found() -> None:
    from types import SimpleNamespace

    from graphme.adapters.storage.graph_rag import GraphRag

    rag = GraphRag(SimpleNamespace(driver=None, version_pairs=list, current=_same), embedder=None,  # type: ignore[arg-type]
                   endpoint=None, client=None, model="m", dimensions=3,  # type: ignore[arg-type]
                   relevance_floor=0.0, dense_weight=0.6, rrf_k=60, wait=lambda _: None)
    rag._asked = lambda question, history=(): (("q",), (), "q", None)  # type: ignore[method-assign]
    rag._shared = lambda key, work: _ranked() if key[0] == "found" else work()  # type: ignore[method-assign]
    rag._linked = lambda found, question, only=None, exclude=frozenset(): found  # type: ignore[method-assign]

    found = rag._found("invented", 3, exclude=frozenset({"b"}))
    assert found and {p["document_id"] for p in found} == {"a", "c"}


def test_a_document_left_out_takes_its_other_versions_with_it() -> None:
    from types import SimpleNamespace

    from graphme.adapters.storage.graph_rag import GraphRag
    from graphme.application.versions import Member, by_document

    rag = GraphRag(SimpleNamespace(driver=None, version_pairs=list, current=_same), embedder=None,  # type: ignore[arg-type]
                   endpoint=None, client=None, model="m", dimensions=3,  # type: ignore[arg-type]
                   relevance_floor=0.0, dense_weight=0.6, rrf_k=60, wait=lambda _: None)
    rag._asked = lambda question, history=(): (("q",), (), "q", None)  # type: ignore[method-assign]
    rag._shared = lambda key, work: _ranked() if key[0] == "found" else work()  # type: ignore[method-assign]
    rag._linked = lambda found, question, only=None, exclude=frozenset(): found  # type: ignore[method-assign]
    # handbook 2026 (b) and its 2025 version (c)
    family = by_document([(Member("b", "Handbook 2026.docx", 2.0),
                           Member("c", "Handbook 2025.docx", 1.0))])

    found = rag._found("invented", 3, exclude=frozenset({"b"}), family=family)
    assert found and {p["document_id"] for p in found} == {"a"}



def test_a_version_the_scope_names_stays_when_another_is_left_out() -> None:
    """Scoped to both versions, each is its own row; leaving one out keeps the other."""
    from types import SimpleNamespace

    from graphme.adapters.storage.graph_rag import GraphRag
    from graphme.application.versions import Member, by_document

    rag = GraphRag(SimpleNamespace(driver=None, version_pairs=list, current=_same), embedder=None,  # type: ignore[arg-type]
                   endpoint=None, client=None, model="m", dimensions=3,  # type: ignore[arg-type]
                   relevance_floor=0.0, dense_weight=0.6, rrf_k=60, wait=lambda _: None)
    rag._asked = lambda question, history=(): (("q",), (), "q", None)  # type: ignore[method-assign]
    rag._shared = lambda key, work: _ranked() if key[0] == "found" else work()  # type: ignore[method-assign]
    rag._linked = lambda found, question, only=None, exclude=frozenset(): found  # type: ignore[method-assign]
    family = by_document([(Member("b", "Handbook 2026.docx", 2.0),
                           Member("c", "Handbook 2025.docx", 1.0))])

    found = rag._found("invented", 3, only=frozenset({"b", "c"}), exclude=frozenset({"b"}),
                       family=family)
    assert {p["document_id"] for p in found} == {"c"}

def test_a_scope_naming_a_rebuilt_document_finds_the_one_built_in_its_place() -> None:
    from types import SimpleNamespace

    from graphme.adapters.storage.graph_rag import GraphRag

    asked: list[list[str]] = []

    def current(ids: list[str]) -> dict[str, str]:
        asked.append(ids)
        return {"old-b": "b", "a": "a"}  # old-b was edited and built again as b

    rag = GraphRag(SimpleNamespace(driver=None, version_pairs=list, current=current),  # type: ignore[arg-type]
                   embedder=None, endpoint=None, client=None, model="m",  # type: ignore[arg-type]
                   dimensions=3, relevance_floor=0.0, dense_weight=0.6, rrf_k=60,
                   wait=lambda _: None)
    rag._asked = lambda question, history=(): (("q",), (), "q", None)  # type: ignore[method-assign]
    rag._shared = lambda key, work: _ranked() if key[0] == "found" else work()  # type: ignore[method-assign]
    rag._linked = lambda found, question, only=None, exclude=frozenset(): found  # type: ignore[method-assign]

    found = rag._found("invented", 3, only=frozenset({"old-b", "gone"}),
                       exclude=frozenset({"a"}))
    assert {p["document_id"] for p in found} == {"b"}
    assert len(asked) == 1 and sorted(asked[0]) == ["a", "gone", "old-b"], "one lookup"


def test_a_korean_particle_is_asked_with_and_without() -> None:
    from graphme.adapters.storage.hybrid_search import every_word

    assert every_word("보증금은 반환") == '(("보증금은" OR "보증금") AND "반환")'
    assert every_word("가스켓 시험에서") == '("가스켓" AND ("시험에서" OR "시험"))'
    assert every_word("나이 평가") == '("나이" AND "평가")'  # one syllable is no word to keep
    assert every_word("보증금으로") == '(("보증금으로" OR "보증금"))'  # the longest particle
    assert every_word("회의에서는") == '(("회의에서는" OR "회의"))'  # particles written together
