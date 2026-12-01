"""A table is read from its own words; only one that is mostly pictures is described.

A table's cells are read from the file and searched as they are, and a reader is shown the
table itself. Its caption cost a model call per page of tables and said what the words
already say. The pictures inside a table are still described, each on its own; a table
holding more than `TABLE_PICTURES` of them reads as a picture, and is described as one.
"""
from __future__ import annotations

import io
from dataclasses import dataclass
from pathlib import Path
from typing import Any

from PIL import Image

from graphme.application.visual_captions import TABLE_PICTURES, caption_visuals
from graphme.application.visual_crops import CROP_ASSET_KEY
from graphme.domain.enums import DocumentFormat, EdgeType, NodeType
from graphme.domain.models import (
    DocumentRecord,
    ExtractedDocument,
    GraphEdge,
    GraphNode,
    SourceLocator,
    VisualCaption,
    VisualCaptionResult,
)

WHERE = SourceLocator(file_name="r.pdf", label="r.pdf", page=1)


@dataclass
class _Page:
    index: int = 1
    width: int = 1000
    height: int = 1400
    png: bytes = b"\x89PNG\r\n\x1a\n"
    label: str | None = None


class _Crops:
    def read(self, asset_hash: str, suffix: str = "") -> bytes:
        buffer = io.BytesIO()
        Image.new("RGB", (10, 10), (240, 240, 235)).save(buffer, "PNG")
        return buffer.getvalue()


class _Captioner:
    def __init__(self) -> None:
        self.asked: list[str] = []

    def caption_visuals(self, *, request: Any, image: bytes,
                        unit_images: Any = None) -> VisualCaptionResult:
        self.asked += [unit.id for unit in request.units]
        return VisualCaptionResult(captions=tuple(
            VisualCaption(subject_id=u.id, caption="a valve, cut open", confidence=0.9)
            for u in request.units))


def _node(node_id: str, kind: NodeType) -> GraphNode:
    return GraphNode(id=node_id, document_id="d", type=kind, label=node_id,
                     text="inlet | 40 bar" if kind is NodeType.TABLE else None,
                     locator=WHERE, retrievable=False, metadata={CROP_ASSET_KEY: "a" * 64})


def _report(pictures: dict[str, int]) -> ExtractedDocument:
    """Tables named by how many photographs each holds."""
    nodes: list[GraphNode] = []
    edges: list[GraphEdge] = []
    for table, count in pictures.items():
        nodes.append(_node(table, NodeType.TABLE))
        edges.append(GraphEdge(id=f"c-{table}", document_id="d", source_id="d",
                               target_id=table, type=EdgeType.CONTAINS))
        for at in range(count):
            photo = f"{table}-photo{at}"
            nodes.append(_node(photo, NodeType.IMAGE))
            edges.append(GraphEdge(id=f"c-{photo}", document_id="d", source_id=table,
                                   target_id=photo, type=EdgeType.CONTAINS))
    root = GraphNode(id="d", document_id="d", type=NodeType.DOCUMENT, label="r.pdf",
                     locator=WHERE, retrievable=False)
    return ExtractedDocument(
        document=DocumentRecord(id="d", file_name="r.pdf", content_hash="c" * 64,
                                format=DocumentFormat.PDF, size_bytes=1,
                                source_path=Path("r.pdf")),
        nodes=(root, *nodes), edges=tuple(edges), evidence=())


def test_a_table_is_not_described_but_its_pictures_are() -> None:
    captioner = _Captioner()
    caption_visuals(_report({"plain": 0, "parts": 2}), pages=(_Page(),),
                    vision=captioner, asset_store=_Crops())  # type: ignore[arg-type]
    assert sorted(captioner.asked) == ["parts-photo0", "parts-photo1"]


def test_a_table_of_mostly_pictures_is_described_as_a_picture() -> None:
    captioner = _Captioner()
    caption_visuals(_report({"catalogue": TABLE_PICTURES + 1}), pages=(_Page(),),
                    vision=captioner, asset_store=_Crops())  # type: ignore[arg-type]
    assert "catalogue" in captioner.asked
