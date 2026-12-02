"""Strips of one picture are one region, and each strip names it.

A brochure draws one photograph as a run of thin strips. Binding merges them into one region
cut once, on the strip that names it; each other strip names that region and keeps no crop of
its own, so a reader shows the photograph once rather than every strip beside it, and the
strips are neither stored nor described apart.
"""
from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path

from graphme.application.page_regions import PixelBox
from graphme.application.visual_crops import bind_page_visuals
from graphme.domain.enums import DocumentFormat, EdgeType, NodeType
from graphme.domain.models import (
    DocumentRecord,
    ExtractedDocument,
    GraphEdge,
    GraphNode,
    SourceLocator,
)

BOXES = {
    **{f"s{i}": PixelBox(100 + i * 50, 200, 150 + i * 50, 600) for i in range(4)},
    "photo": PixelBox(600, 800, 900, 1000),  # a photograph of its own, apart from the strips
}


@dataclass
class _Page:
    index: int = 1
    width: int = 1000
    height: int = 1400
    png: bytes = b"\x89PNG\r\n\x1a\n"


class _Placer:
    def box(self, node: GraphNode) -> PixelBox | None:
        return BOXES.get(node.id)


class _Store:
    def put(self, payload: bytes, *, suffix: str = "") -> str:
        return "c" * 64


def test_each_strip_names_the_region_it_is_part_of() -> None:
    where = SourceLocator(file_name="r", label="r", page=1)
    nodes = tuple(GraphNode(id=k, document_id="d", type=NodeType.IMAGE, label=k,
                            locator=where, retrievable=False) for k in BOXES)
    root = GraphNode(id="d", document_id="d", type=NodeType.DOCUMENT, label="r",
                     locator=where, retrievable=False)
    extracted = ExtractedDocument(
        document=DocumentRecord(id="d", file_name="r", content_hash="b" * 64,
                                format=DocumentFormat.PDF, size_bytes=1, source_path=Path("r")),
        nodes=(root, *nodes),
        edges=tuple(GraphEdge(id=f"c-{n.id}", document_id="d", source_id="d", target_id=n.id,
                              type=EdgeType.CONTAINS) for n in nodes),
        evidence=(),
    )
    bound = {n.id: n.metadata for n in bind_page_visuals(
        extracted, page=_Page(), members=nodes, placer=_Placer(), asset_store=_Store(),
        crop=lambda box: b"png").nodes}

    assert bound["s0"]["crop_bbox"] == [100, 200, 300, 600]
    assert "in_region" not in bound["s0"]
    assert [bound[f"s{i}"].get("in_region") for i in (1, 2, 3)] == ["s0"] * 3
    assert [bool(bound[f"s{i}"].get("crop_asset_hash")) for i in range(4)] == [
        True, False, False, False]
    assert bound["photo"].get("crop_asset_hash")
    assert "in_region" not in bound["photo"]
