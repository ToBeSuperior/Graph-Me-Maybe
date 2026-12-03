"""A chart is drawn as large as its anchor says. Invented workbook.

openpyxl writes a chart's frame with a zero transform and puts the size on the anchor
(`<xdr:oneCellAnchor><xdr:ext>`), so a chart measured by its transform alone was placed on the
one cell it starts in, and its source box covered only the corner."""
from __future__ import annotations

from pathlib import Path

from openpyxl import Workbook
from openpyxl.chart import BarChart, Reference

from graphme.adapters.extractors.excel import ExcelExtractor
from graphme.application.page_regions import SheetPixelGrid
from graphme.application.unit_placement import CellRangePlacer
from graphme.domain.enums import NodeType

COLUMN, ROW = 100, 20  # pixels a column and a row take on the invented page


def test_a_chart_anchored_at_one_cell_is_placed_at_its_own_size(tmp_path: Path) -> None:
    book = Workbook()
    sheet = book.active
    sheet.title = "Plan"
    for row in (("Item", "Target"), ("Visits", 12), ("Orders", 30)):
        sheet.append(row)
    chart = BarChart()
    chart.title = "Target by item"
    chart.add_data(Reference(sheet, min_col=2, min_row=1, max_row=3), titles_from_data=True)
    chart.width, chart.height = 12.7, 7.62  # 5 by 3 inches
    sheet.add_chart(chart, "D2")
    book.save(tmp_path / "plan.xlsx")

    extracted = ExcelExtractor().extract(tmp_path / "plan.xlsx")
    node = next(n for n in extracted.nodes if n.type == NodeType.CHART)
    grid = SheetPixelGrid(column_edges={c: (c - 1) * COLUMN for c in range(1, 40)},
                          row_edges={r: (r - 1) * ROW for r in range(1, 80)},
                          scale=1.0, device_pixel_ratio=1.0)
    box = CellRangePlacer(grid).box(node)

    assert box is not None
    assert (box.x0, box.y0) == (3 * COLUMN, 1 * ROW)  # D2
    assert round(box.x1 - box.x0) == round(grid.emu(4572000))  # 5 inches
    assert round(box.y1 - box.y0) == round(grid.emu(2743200))  # 3 inches
