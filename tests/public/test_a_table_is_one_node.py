"""A table is one node, whatever its drawing broke it into.

A table set in a paper's style breaks three ways for the finder: its header row written above
the first rule reads as words beside the table, a rule between groups of rows ends one table and
starts another on the same columns, and the page may say pieces measured apart are one table.
Each piece a node of its own, the header cells came after the rows as loose words, and an answer
holding the value it was asked for said the table was not in its context.
"""
from __future__ import annotations

from dataclasses import dataclass, field
from pathlib import Path

from graphme.adapters.extractors.pdf import _FoundTable
from graphme.adapters.extractors.pdf_tables import touching
from graphme.application.figure_groups import widen_figures
from graphme.application.page_regions import PixelBox
from graphme.domain.enums import DocumentFormat, EdgeType, EvidenceKind, NodeType
from graphme.domain.models import (
    DocumentRecord,
    EvidenceRecord,
    ExtractedDocument,
    GraphEdge,
    GraphNode,
    HierarchyFigureGroup,
    SourceLocator,
)


@dataclass
class _Header:
    external: bool
    cells: list[tuple[float, float, float, float]]
    bbox: tuple[float, float, float, float]
    names: list[str] = field(default_factory=lambda: ["Valve", "Pressure (MPa)", "Result"])


class _Page:
    """A page whose words are given: each (x0, y0, x1, y1, word)."""

    def __init__(self, words: list[tuple[float, float, float, float, str]]) -> None:
        self.words = words

    def get_text(self, kind: str, clip: tuple[float, float, float, float]) -> list[tuple]:  # type: ignore[type-arg]
        return [w for w in self.words if w[1] >= clip[1] - 1 and w[3] <= clip[3] + 1]


HEADER_WORDS = [(76, 67, 105, 77, "Valve"), (204, 67, 300, 77, "Pressure"),
                (334, 67, 370, 77, "Result")]


@dataclass
class _Row:
    cells: list[tuple[float, float, float, float]]


@dataclass
class _Table:
    bbox: tuple[float, float, float, float]
    rows: list[_Row]
    header: _Header
    cells: list[tuple[float, float, float, float]] = field(default_factory=list)


def _row(y0: float, y1: float) -> list[tuple[float, float, float, float]]:
    return [(72, y0, 200, y1), (200, y0, 330, y1), (330, y0, 460, y1)]


def test_a_header_the_finder_sees_above_a_table_is_its_first_row() -> None:
    rows = [_Row(_row(80, 94)), _Row(_row(94, 108))]
    table = _Table(bbox=(72, 80, 460, 108), rows=rows,
                   header=_Header(True, _row(66, 78), (72, 66, 460, 78)),
                   cells=[c for r in rows for c in r.cells])

    found = _FoundTable.of(table, _Page(HEADER_WORDS))

    assert found.bbox == (72, 66, 460, 108)
    assert len(found.rows) == 3
    assert found.rows[0] == tuple(_row(66, 78))


def test_a_header_inside_the_table_is_not_added_again() -> None:
    rows = [_Row(_row(80, 94)), _Row(_row(94, 108))]
    table = _Table(bbox=(72, 80, 460, 108), rows=rows,
                   header=_Header(False, _row(80, 94), (72, 80, 460, 94)),
                   cells=[c for r in rows for c in r.cells])

    assert len(_FoundTable.of(table, _Page(HEADER_WORDS)).rows) == 2


def test_a_line_of_running_text_above_a_table_is_not_its_header() -> None:
    # A sentence or a title runs across the column edges; a header is written cell by cell.
    rows = [_Row(_row(80, 94)), _Row(_row(94, 108))]
    sentence = [(76, 67, 190, 77, "The"), (190, 67, 240, 77, "valves"),
                (240, 67, 330, 77, "below")]
    table = _Table(bbox=(72, 80, 460, 108), rows=rows,
                   header=_Header(True, _row(66, 78), (72, 66, 460, 78),
                                  ["The valves", "below", ""]),
                   cells=[c for r in rows for c in r.cells])

    assert len(_FoundTable.of(table, _Page(sentence)).rows) == 2


def test_a_title_alone_above_a_table_is_not_its_header() -> None:
    rows = [_Row(_row(80, 94)), _Row(_row(94, 108))]
    table = _Table(bbox=(72, 80, 460, 108), rows=rows,
                   header=_Header(True, _row(66, 78), (72, 66, 460, 78),
                                  ["Leak test results", "", ""]),
                   cells=[c for r in rows for c in r.cells])

    assert len(_FoundTable.of(table, _Page([(76, 67, 190, 77, "Leak")])).rows) == 2


@dataclass
class _Piece:
    page: int
    occurrence: int
    type: NodeType
    text: str | None
    bbox: tuple[float, float, float, float]
    metadata: dict = field(default_factory=dict)  # type: ignore[type-arg]


EDGES = [72.0, 200.0, 330.0, 460.0]


def test_two_tables_on_one_grid_with_nothing_between_are_one() -> None:
    upper = _Piece(1, 0, NodeType.TABLE, "A | 1.20 | pass", (72, 80, 460, 108),
                   {"row_count": 2, "column_edges": EDGES})
    lower = _Piece(1, 1, NodeType.TABLE, "C | 1.80 | fail", (72, 111, 460, 125),
                   {"row_count": 1, "column_edges": EDGES})
    caption = _Piece(1, 0, NodeType.TEXT_CHUNK, "Table 1: Leak test results.", (72, 140, 300, 150))

    assert touching(upper, lower, [upper, lower, caption])


def test_two_tables_with_a_paragraph_between_stay_two() -> None:
    upper = _Piece(1, 0, NodeType.TABLE, "A | 1.20 | pass", (72, 80, 460, 108),
                   {"row_count": 2, "column_edges": EDGES})
    words = _Piece(1, 0, NodeType.TEXT_CHUNK, "The second batch follows.", (72, 109, 300, 113))
    lower = _Piece(1, 1, NodeType.TABLE, "C | 1.80 | fail", (72, 114, 460, 128),
                   {"row_count": 1, "column_edges": EDGES})

    assert not touching(upper, lower, [upper, words, lower])


def test_tables_the_page_says_are_one_become_one_node() -> None:
    where = SourceLocator(file_name="r", label="r", page=1)
    boxes = {"t1": PixelBox(100, 100, 600, 200), "band": PixelBox(100, 205, 600, 215),
             "t2": PixelBox(100, 220, 600, 300), "inner": PixelBox(120, 240, 160, 260)}
    root = GraphNode(id="d", document_id="d", type=NodeType.DOCUMENT, label="r",
                     locator=where, retrievable=False)
    nodes = (
        root,
        GraphNode(id="t1", document_id="d", type=NodeType.TABLE, label="t1", locator=where,
                  text="Valve | Result\nA | pass", retrievable=True,
                  metadata={"row_count": 2, "crop_bbox": [100, 100, 600, 200]}),
        GraphNode(id="band", document_id="d", type=NodeType.TEXT_CHUNK, label="band",
                  locator=where, text="Second batch", retrievable=True),
        GraphNode(id="t2", document_id="d", type=NodeType.TABLE, label="t2", locator=where,
                  text="C | fail", retrievable=True, metadata={"row_count": 1}),
        GraphNode(id="inner", document_id="d", type=NodeType.IMAGE, label="inner",
                  locator=where, retrievable=False),
    )
    edges = (
        *(GraphEdge(id=f"c-{n}", document_id="d", source_id="d", target_id=n,
                    type=EdgeType.CONTAINS) for n in ("t1", "band", "t2")),
        GraphEdge(id="c-inner", document_id="d", source_id="t2", target_id="inner",
                  type=EdgeType.CONTAINS),
    )
    evidence = tuple(
        EvidenceRecord(id=f"e-{n}", document_id="d", node_id=n, kind=EvidenceKind.SOURCE_VALUES,
                       locator=where, data={"rows": rows})
        for n, rows in (("t1", [["Valve", "Result"], ["A", "pass"]]), ("t2", [["C", "fail"]]))
    ) + (EvidenceRecord(id="e-band", document_id="d", node_id="band",
                        kind=EvidenceKind.SOURCE_TEXT, locator=where, text="Second batch"),)
    extracted = ExtractedDocument(
        document=DocumentRecord(id="d", file_name="r", content_hash="b" * 64,
                                format=DocumentFormat.PDF, size_bytes=1, source_path=Path("r")),
        nodes=nodes, edges=edges, evidence=evidence)

    class _Placer:
        def box(self, node: GraphNode) -> PixelBox | None:
            return boxes.get(node.id)

    class _Store:
        def put(self, payload: bytes, *, suffix: str = "") -> str:
            return "c" * 64

    one = widen_figures(
        extracted,
        figures=(HierarchyFigureGroup(figure_id="t1", member_ids=("t2",)),),
        placers={1: _Placer()}, page_of={n.id: 1 for n in nodes if n.id != "d"},
        crop=lambda page, box: b"png", asset_store=_Store())

    kept = {n.id: n for n in one.nodes}
    assert set(kept) == {"d", "t1", "inner"}
    assert kept["t1"].text == "Valve | Result\nA | pass\nSecond batch\nC | fail"
    assert kept["t1"].metadata["row_count"] == 4
    rows = next(e.data for e in one.evidence if e.node_id == "t1")
    assert rows == {"rows": [["Valve", "Result"], ["A", "pass"], ["Second batch"], ["C", "fail"]]}
    assert not [e for e in one.evidence if e.node_id in ("t2", "band")]
    owner = {e.target_id: e.source_id for e in one.edges if e.type is EdgeType.CONTAINS}
    assert owner["inner"] == "t1"
    one.validate_canonical_semantic_graph()
