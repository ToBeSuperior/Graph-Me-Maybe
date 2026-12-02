"""A picture is chosen to be shown, never dropped.

The outline pass sees each picture's crop. It says which pictures show something a reader
needs that the words do not (`shows`); those an answer is sent. A picture it does not choose
stays in the graph with the words printed on it -- placed, previewed, found -- and is only
not sent. Dropping took the picture and everything it held out of the graph, and a picture
holding a title could not be dropped at all, so decoration stayed and was sent with every
answer. Words are still dropped: a page number left in is a passage a search returns.
"""
from __future__ import annotations

import json
from io import BytesIO
from pathlib import Path

import httpx
from PIL import Image

from graphme.adapters.vision.chat_completions import ChatCompletionsVLMAdapter
from graphme.adapters.vision.hierarchy_scope import pictured, pictures_chosen
from graphme.adapters.vision.prompts import HIERARCHY_SYSTEM_PROMPT
from graphme.application.hierarchy_decisions import apply_hierarchy_decisions, mark_unshown
from graphme.domain.enums import DocumentFormat, EdgeType, NodeType
from graphme.domain.models import (
    DocumentRecord,
    ExtractedDocument,
    GraphEdge,
    GraphNode,
    HierarchyDecision,
    HierarchyScopeRequest,
    HierarchyScopeResult,
    HierarchyUnit,
    SourceLocator,
)


def _png() -> bytes:
    output = BytesIO()
    Image.new("RGB", (40, 30), "white").save(output, format="PNG")
    return output.getvalue()


def _decision(subject: str, status: str, shows: bool | None = None,
              parent: str | None = None) -> HierarchyDecision:
    return HierarchyDecision(subject_id=subject, status=status, parent_id=parent,  # type: ignore[arg-type]
                             confidence=0.9, rationale="invented", shows=shows)


def test_a_picture_is_shown_only_when_chosen_and_a_dropped_one_stays_in_the_graph() -> None:
    read = HierarchyScopeResult(decisions=(
        _decision("ornament", "drop"),
        _decision("diagram", "parent", shows=True, parent="heading"),
        _decision("stock photo", "root"),
        _decision("heading", "root"),
        _decision("page number", "drop"),
    ))

    kept = {d.subject_id: d for d in pictures_chosen(
        read, {"ornament", "diagram", "stock photo"}).decisions}

    assert (kept["ornament"].status, kept["ornament"].shows) == ("root", False)
    assert (kept["diagram"].status, kept["diagram"].shows) == ("parent", True)
    assert (kept["stock photo"].status, kept["stock photo"].shows) == ("root", False)
    assert kept["heading"].shows is None
    assert kept["page number"].status == "drop"


def test_the_words_a_figure_is_drawn_around_are_shown_without_being_chosen() -> None:
    # The figure pass already found the chart a title leads; the outline sees the title as
    # words, and is asked about pictures alone.
    units = (HierarchyUnit(id="title", label="Sales by region", scope="page:1", order=1,
                           node_type=NodeType.TEXT_CHUNK),
             HierarchyUnit(id="logo", label="Image 1", scope="page:1", order=2,
                           node_type=NodeType.IMAGE),
             HierarchyUnit(id="note", label="Source: invented", scope="page:1", order=3,
                           node_type=NodeType.TEXT_CHUNK))

    assert pictured(units, {"title": b"png", "logo": b"png"}) == {"logo"}


def test_the_outline_is_asked_which_pictures_it_shows() -> None:
    sent: list[dict] = []  # type: ignore[type-arg]

    def handle(request: httpx.Request) -> httpx.Response:
        sent.append(json.loads(request.content))
        return httpx.Response(200, json={"choices": [{"message": {"content": json.dumps(
            {"decisions": [{"subject": "chart", "status": "root", "parent": None,
                            "shows": True, "confidence": 0.9, "rationale": "a chart"}]})}}]})

    adapter = ChatCompletionsVLMAdapter(
        base_url="http://127.0.0.1:8000/v1", model="vlm-test",
        client=httpx.Client(transport=httpx.MockTransport(handle)))
    request = HierarchyScopeRequest(
        request_id="r", document_id="doc", scope="page:1", page_index=1, scope_root_id="doc",
        units=(HierarchyUnit(id="chart", label="Image 1", scope="page:1", order=1,
                             node_type=NodeType.IMAGE),))
    result = adapter.resolve_hierarchy_scope(request=request, image=_png(),
                                             unit_images={"chart": _png()})

    assert result.decisions[0].shows is True
    schema = json.dumps(sent[0]["response_format"])
    assert '"shows"' in schema
    assert "`shows`" in HIERARCHY_SYSTEM_PROMPT


def test_a_picture_not_chosen_is_marked_and_kept() -> None:
    where = SourceLocator(file_name="r", label="r", page=1)
    root = GraphNode(id="d", document_id="d", type=NodeType.DOCUMENT, label="r",
                     locator=where, retrievable=False)
    pictures = tuple(GraphNode(id=k, document_id="d", type=NodeType.IMAGE, label=k,
                               locator=where, retrievable=False) for k in ("logo", "chart"))
    extracted = ExtractedDocument(
        document=DocumentRecord(id="d", file_name="r", content_hash="b" * 64,
                                format=DocumentFormat.PDF, size_bytes=1, source_path=Path("r")),
        nodes=(root, *pictures),
        edges=tuple(GraphEdge(id=f"c-{n.id}", document_id="d", source_id="d", target_id=n.id,
                              type=EdgeType.CONTAINS) for n in pictures),
        evidence=(),
    )

    marked = {n.id: n.metadata for n in mark_unshown(extracted, ("logo",)).nodes}

    assert marked["logo"].get("unshown") is True
    assert "unshown" not in marked["chart"]


def test_the_pieces_of_a_dropped_region_go_with_it() -> None:
    # A table drawn over a run of picture strips names the region they make; the outline
    # dropped the table as page furniture, and the strips are pieces of what it dropped.
    where = SourceLocator(file_name="r", label="r", page=1)
    root = GraphNode(id="d", document_id="d", type=NodeType.DOCUMENT, label="r",
                     locator=where, retrievable=False)
    frame = GraphNode(id="frame", document_id="d", type=NodeType.TABLE, label="frame",
                      text="frame", locator=where, retrievable=False)
    strips = tuple(GraphNode(id=f"strip {i}", document_id="d", type=NodeType.IMAGE,
                             label=f"strip {i}", locator=where, retrievable=False,
                             metadata={"in_region": "frame"}) for i in range(3))
    photo = GraphNode(id="photo", document_id="d", type=NodeType.IMAGE, label="photo",
                      locator=where, retrievable=False)
    extracted = ExtractedDocument(
        document=DocumentRecord(id="d", file_name="r", content_hash="b" * 64,
                                format=DocumentFormat.PDF, size_bytes=1, source_path=Path("r")),
        nodes=(root, frame, *strips, photo),
        edges=(GraphEdge(id="c-frame", document_id="d", source_id="d", target_id="frame",
                         type=EdgeType.CONTAINS),
               GraphEdge(id="c-photo", document_id="d", source_id="d", target_id="photo",
                         type=EdgeType.CONTAINS),
               *(GraphEdge(id=f"c-{n.id}", document_id="d", source_id="frame",
                           target_id=n.id, type=EdgeType.CONTAINS) for n in strips)),
        evidence=(),
    )

    kept = apply_hierarchy_decisions(extracted, (_decision("frame", "drop"),))

    assert {n.id for n in kept.nodes} == {"d", "photo"}
