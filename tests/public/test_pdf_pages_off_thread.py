"""A PDF's pages are rastered in other processes, byte for byte what this one draws, in order.
Invented documents."""
from __future__ import annotations

from pathlib import Path

import pymupdf
import pytest

from graphme.adapters.rendering.pdf_pages import RENDER_DPI, PdfPageRenderer
from graphme.domain.enums import DocumentFormat


def test_pages_are_drawn_elsewhere_and_equal_the_ones_drawn_here(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    source = tmp_path / "invented.pdf"
    with pymupdf.open() as document:  # type: ignore[no-untyped-call]
        for number in range(1, 4):
            page = document.new_page()
            page.insert_text((72, 72 * number), f"Invented page {number}")
            page.draw_line((72, 300), (72 + 100 * number, 300))
        document.save(source)
    with pymupdf.open(source) as document:  # type: ignore[no-untyped-call]
        here = []
        for page in document:
            pixmap = page.get_pixmap(dpi=RENDER_DPI, colorspace=pymupdf.csRGB, alpha=False)
            here.append((pixmap.width, pixmap.height, pixmap.tobytes("png")))

    drawn_here: list[int] = []
    original = pymupdf.Page.get_pixmap

    def counted(self: pymupdf.Page, *args: object, **kwargs: object) -> object:
        drawn_here.append(1)
        return original(self, *args, **kwargs)  # type: ignore[arg-type]

    monkeypatch.setattr(pymupdf.Page, "get_pixmap", counted)
    pages = PdfPageRenderer().render(source, DocumentFormat.PDF)

    assert drawn_here == []
    assert [p.index for p in pages] == [1, 2, 3]
    assert [(p.width, p.height, p.png) for p in pages] == here
    assert len({p.png for p in pages}) == 3
