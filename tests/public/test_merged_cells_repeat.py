"""A cell merged down several rows names each of them; one merged across a row is said once.

A row label merged down two rows named only its first: the second row's values read as
nobody's ("| 2019 | 62"), and a search for the label found half its rows. Said again across
the columns it covers, a heading over a statement's years ("Year Ended December 31," a dozen
times) pushed the figures out of the passage's opening and the statement out of a search for
its total. Invented tables.
"""
from __future__ import annotations

from pathlib import Path

import pymupdf
from docx import Document

from graphme.adapters.extractors.docx import DocxExtractor
from graphme.adapters.extractors.pdf import PDFExtractor
from graphme.domain.enums import NodeType


def _table_text(extracted: object) -> str:
    tables = [n for n in extracted.nodes if n.type is NodeType.TABLE]  # type: ignore[attr-defined]
    assert len(tables) == 1
    return tables[0].text or ""


def test_a_word_table_names_each_row_of_a_label_merged_down(tmp_path: Path) -> None:
    document = Document()
    table = document.add_table(rows=4, cols=3)
    for row, values in enumerate([["Pump hours", "", ""], ["Site", "Year", "Hours"],
                                  ["Harbor", "2025", "410"], ["", "2026", "380"]]):
        for col, value in enumerate(values):
            if value:
                table.cell(row, col).text = value
    table.cell(0, 0).merge(table.cell(0, 2))    # a title across the table
    table.cell(2, 0).merge(table.cell(3, 0))    # "Harbor" down two rows
    path = tmp_path / "pumps.docx"
    document.save(path)

    lines = _table_text(DocxExtractor().extract(path)).splitlines()
    assert lines[0] == "Pump hours |  | "  # across: once
    assert lines[3] == "Harbor | 2026 | 380"


def test_a_pdf_tables_spanned_cells_repeat_their_words(tmp_path: Path) -> None:
    document = pymupdf.open()
    page = document.new_page()
    left, middle, right, rows = 72, 200, 400, (120, 160, 200, 240)
    for y in (rows[0], rows[1], rows[3]):
        page.draw_line((left, y), (right, y))
    page.draw_line((middle, rows[2]), (right, rows[2]))   # "Harbor" spans the last two rows
    for x in (left, middle, right):
        page.draw_line((x, rows[0]), (x, rows[-1]))
    for x, y, words in [(left, 145, "Site"), (middle, 145, "Hours"), (left, 185, "Harbor"),
                        (middle, 185, "410"), (middle, 225, "380")]:
        page.insert_text((x + 8, y), words, fontsize=12)
    path = tmp_path / "pumps.pdf"
    document.save(path)

    lines = _table_text(PDFExtractor().extract(path)).splitlines()
    assert lines[-1] == "Harbor | 380", lines


def test_a_pdf_heading_drawn_across_columns_is_said_once(tmp_path: Path) -> None:
    document = pymupdf.open()
    page = document.new_page()
    left, middle, right, rows = 72, 200, 400, (120, 160, 200)
    for y in rows:
        page.draw_line((left, y), (right, y))
    page.draw_line((middle, rows[1]), (middle, rows[2]))   # the heading spans both columns
    for x in (left, right):
        page.draw_line((x, rows[0]), (x, rows[-1]))
    for x, y, words in [(left, 145, "Year Ended"), (left, 185, "2025"), (middle, 185, "2026")]:
        page.insert_text((x + 8, y), words, fontsize=12)
    path = tmp_path / "years.pdf"
    document.save(path)

    lines = _table_text(PDFExtractor().extract(path)).splitlines()
    assert lines[0].count("Year Ended") == 1, lines
