"""What the page says is drawn as one figure, applied to the crop and to the outline.

Territory is measured: whatever lies inside a picture is part of it. A drawing's labels
are written beside the part they point at -- over the gap they name, under the piece they
describe -- so measurement leaves them outside while they are what the drawing is saying.
Nothing in the shapes tells that apart from a heading that happens to sit near a
photograph; the page does, and the hierarchy pass is asked.

What it names becomes part of the picture: the crop is cut again around the picture and
its parts, and each part reads under the picture. The parts keep their own nodes and
their own text -- they are still the words on the page -- and only what a reader is shown
for the picture changes.
"""
from __future__ import annotations

import logging
from collections.abc import Mapping, Sequence
from typing import Any, cast

from graphme.application.unit_placement import UnitPlacer
from graphme.application.visual_crops import (
    CONTAINER_TYPES,
    CROP_ASSET_KEY,
    FIGURE_LEADER_KEY,
    crop_box,
    put_crop,
)
from graphme.domain.enums import EdgeType, NodeType
from graphme.domain.models import ExtractedDocument, GraphNode, HierarchyFigureGroup
from graphme.ports.storage import AssetStore

_log = logging.getLogger(__name__)


def widen_figures(
    extracted: ExtractedDocument,
    *,
    figures: Sequence[HierarchyFigureGroup],
    placers: Mapping[int, UnitPlacer],
    page_of: Mapping[str, int],
    crop: Any,
    asset_store: AssetStore,
) -> ExtractedDocument:
    """Cut each named figure's crop again, around the figure and the parts drawn with it.

    `crop` cuts a box out of the page the figure is on, the way the binding cut the first
    one; `placers` is how a box is found on that page, one per page index.
    """
    if not figures:
        return extracted
    nodes = {node.id: node for node in extracted.nodes}
    widened: dict[str, tuple[str, tuple[int, int, int, int]]] = {}
    part_of: dict[str, str] = {}
    tables: dict[str, dict[str, float]] = {}  # a table figure -> each piece's top, to order rows
    for group in figures:
        figure = nodes.get(group.figure_id)
        page = page_of.get(group.figure_id)
        placer = placers.get(page) if page is not None else None
        if figure is None or placer is None:
            continue
        # The territory it already holds, not its own rectangle: whatever the binding
        # took in is part of the figure, and cutting again from the rectangle sliced a
        # photograph the figure owned in half.
        box = crop_box(figure) or placer.box(figure)
        if box is None:
            continue
        table = figure.type in CONTAINER_TYPES
        # A table is its grid: its frame is what its own pieces cover, and words outside
        # that frame are not in it, whatever the page grouped them with. A heading named
        # with a table stretched it up to the heading, and every summary line in between
        # was then taken as the table's -- the outline read them all under the table they
        # introduce. A picture's labels are the other way round: they stand outside it.
        frame = box
        if table:
            for member_id in group.member_ids:
                member = nodes.get(member_id)
                if (member is not None and member.type in CONTAINER_TYPES
                        and page_of.get(member_id) == page
                        and (piece := crop_box(member) or placer.box(member)) is not None):
                    frame = frame.union(piece)
        members: list[str] = []
        for member_id in group.member_ids:
            member = nodes.get(member_id)
            if member is None or page_of.get(member_id) != page:
                continue  # a part on another page is not drawn with this figure
            # The part's territory too: a photograph that took in the ones beside it
            # brings all of them, and adding only its own rectangle cut the rest in half.
            part = crop_box(member) or placer.box(member)
            if (table and member.type is NodeType.TEXT_CHUNK
                    and (part is None or not frame.contains(part))):
                continue  # outside the grid: the outline places it
            members.append(member_id)
            if part is not None:
                box = box.union(part)
        rounded = box.rounded()
        # Nothing moved: the page named parts that are not drawn where this figure is.
        if list(rounded) == (figure.metadata.get("crop_bbox") or []):
            continue
        try:
            asset_hash = put_crop(asset_store, crop(page, rounded))
        except (OSError, ValueError) as error:
            _log.warning("figure %s could not be cut again -- %s", group.figure_id, error)
            continue
        widened[group.figure_id] = (asset_hash, rounded)
        for member_id in members:
            part_of[member_id] = group.figure_id
        if table:
            # Its tables and the words in its grid are its rows; a picture drawn with it
            # stays a picture, a part of it.
            tops = tables.setdefault(group.figure_id, {})
            for node_id in (group.figure_id, *members):
                unit = nodes[node_id]
                if (unit.type in CONTAINER_TYPES or unit.type is NodeType.TEXT_CHUNK) and (
                        at := crop_box(unit) or placer.box(unit)) is not None:
                    tops[node_id] = at.y0
        if table:
            # A table drawn with a band across it is measured as two tables with the
            # band's words standing between them. Once the page has said they are one
            # table, those words are its row -- the page named the tables and left the
            # band out, and it hung outside the table it is printed in. A picture is not
            # widened this way: a paragraph can stand between two photographs of one
            # figure, and a table's frame cannot hold one.
            for node in extracted.nodes:
                if (
                    node.type is NodeType.TEXT_CHUNK
                    and node.id not in part_of
                    and page_of.get(node.id) == page
                    and (where := placer.box(node)) is not None
                    and frame.contains(where)
                ):
                    part_of[node.id] = group.figure_id
                    tables[group.figure_id][node.id] = where.y0
    if not widened:
        return extracted
    reshaped = extracted.model_copy(
        update={
            "nodes": tuple(_reshaped(node, widened, part_of) for node in extracted.nodes)
        }
    )
    for figure_id, tops in tables.items():
        if figure_id in widened:
            reshaped = one_table(reshaped, figure_id, sorted(tops, key=lambda n: tops[n]))
    return reshaped


def one_table(extracted: ExtractedDocument, table_id: str,
              pieces: Sequence[str]) -> ExtractedDocument:
    """The pieces the page says are one table, made that table: `pieces` in reading order
    (the table among them), each table's rows and each line of words a row, one node. A table
    is one node in the graph -- its pieces as nodes of their own read as separate tables, and
    an answer holding the value asked for said the table was not in its context. What a piece
    held, the table holds; a piece's own evidence goes with it."""
    nodes = {node.id: node for node in extracted.nodes}
    gone = {piece for piece in pieces if piece != table_id and piece in nodes}
    if not gone:
        return extracted
    values = {item.node_id: item for item in extracted.evidence
              if isinstance(item.data, dict) and "rows" in item.data}
    rows: list[Any] = []
    texts: list[str] = []
    for piece in pieces:
        node = nodes.get(piece)
        if node is None:
            continue
        if piece in values:
            rows += list(cast(dict[str, Any], values[piece].data)["rows"])
        elif node.text:
            rows.append([node.text])
        if node.text:
            texts.append(node.text)
    table = nodes[table_id]
    merged = table.model_copy(update={
        "text": "\n".join(texts),
        "metadata": {**table.metadata, "row_count": len(rows)},
    })
    evidence = tuple(
        item.model_copy(update={"data": {**cast(dict[str, Any], item.data), "rows": rows}})
        if item.node_id == table_id and item.node_id in values and item is values[table_id]
        else item
        for item in extracted.evidence if item.node_id not in gone)
    edges = tuple(
        edge.model_copy(update={"source_id": table_id, "id": f"{edge.id}>{table_id}"})
        if edge.source_id in gone and edge.type is EdgeType.CONTAINS
        else edge
        for edge in extracted.edges
        if edge.target_id not in gone and not (edge.source_id in gone
                                               and edge.type is not EdgeType.CONTAINS))
    return extracted.model_copy(update={
        "nodes": tuple(merged if node.id == table_id else node
                       for node in extracted.nodes if node.id not in gone),
        "edges": edges,
        "evidence": evidence,
    })


def _reshaped(
    node: GraphNode,
    widened: Mapping[str, tuple[str, tuple[int, int, int, int]]],
    part_of: Mapping[str, str],
) -> GraphNode:
    """The figure with its new crop, or a part with the figure it was drawn with."""
    cut = widened.get(node.id)
    if cut is not None:
        asset_hash, box = cut
        return node.model_copy(
            update={
                "metadata": {
                    **node.metadata,
                    CROP_ASSET_KEY: asset_hash,
                    "crop_bbox": list(box),
                    # The first cut was measured; this one is what the page said.
                    FIGURE_LEADER_KEY: "figure_parts",
                }
            }
        )
    figure_id = part_of.get(node.id)
    if figure_id is None:
        return node
    # A part is shown with the figure it belongs to, not on its own beside it: every reader
    # sends the figure's crop, which holds it, so its own is let go (the sweep takes it).
    kept = {k: v for k, v in node.metadata.items() if k != CROP_ASSET_KEY}
    return node.model_copy(update={"metadata": {**kept, "part_of_figure": figure_id}})
