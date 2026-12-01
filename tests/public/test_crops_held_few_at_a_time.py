"""A page's crops are cut as they are stored, not all before the first is stored.

A page of many photographs held every crop's picture at once before storing any, and several
documents read side by side held hundreds of megabytes of pictures waiting to be stored.
"""
from __future__ import annotations

import threading
from dataclasses import dataclass
from pathlib import Path

from graphme.application.page_regions import PixelBox
from graphme.application.visual_crops import CROP_WORKERS, bind_page_visuals
from graphme.domain.enums import DocumentFormat, EdgeType, NodeType
from graphme.domain.models import (
    DocumentRecord,
    ExtractedDocument,
    GraphEdge,
    GraphNode,
    SourceLocator,
)

PHOTOS = {f"photo{i}": PixelBox(20 + 120 * (i % 8), 20 + 120 * (i // 8), 120 + 120 * (i % 8),
                                 120 + 120 * (i // 8))
          for i in range(CROP_WORKERS * 4)}


@dataclass
class _Page:
    index: int = 1
    width: int = 1000
    height: int = 1400
    png: bytes = b"\x89PNG\r\n\x1a\n"


class _Placer:
    def box(self, node: GraphNode) -> PixelBox | None:
        return PHOTOS.get(node.id)


class _Held:
    def __init__(self) -> None:
        self.lock = threading.Lock()
        self.now = 0
        self.most = 0

    def crop(self, box: tuple[int, int, int, int]) -> bytes:
        with self.lock:
            self.now += 1
            self.most = max(self.most, self.now)
        return b"not a picture"

    def put(self, payload: bytes, *, suffix: str = "") -> str:
        with self.lock:
            self.now -= 1
        return "c" * 64


def test_a_page_of_photographs_holds_only_the_crops_being_stored() -> None:
    where = SourceLocator(file_name="r", label="r", page=1)
    nodes = tuple(GraphNode(id=k, document_id="d", type=NodeType.IMAGE, label=k, locator=where,
                            retrievable=False) for k in PHOTOS)
    root = GraphNode(id="d", document_id="d", type=NodeType.DOCUMENT, label="r", locator=where,
                     retrievable=False)
    extracted = ExtractedDocument(
        document=DocumentRecord(id="d", file_name="r", content_hash="b" * 64,
                                format=DocumentFormat.PDF, size_bytes=1, source_path=Path("r")),
        nodes=(root, *nodes),
        edges=tuple(GraphEdge(id=f"c-{n.id}", document_id="d", source_id="d", target_id=n.id,
                              type=EdgeType.CONTAINS) for n in nodes),
        evidence=(),
    )
    held = _Held()
    bound = bind_page_visuals(extracted, page=_Page(), members=nodes, placer=_Placer(),
                              asset_store=held, crop=held.crop)
    assert sum("crop_asset_hash" in str(n.metadata) for n in bound.nodes) == len(PHOTOS)
    assert held.most <= CROP_WORKERS, held.most
