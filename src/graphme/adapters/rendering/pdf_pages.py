"""Rasterise a PDF into the same pages the OOXML renderer produces.

A PDF is already laid out, so there is nothing to draw with a browser: pymupdf renders
each page directly. What comes back is shaped like a browser-rendered page so the binding
and the hierarchy pass cannot tell the two apart.
"""
from __future__ import annotations

import multiprocessing
import os
import sys
import threading
from collections.abc import Sequence
from concurrent.futures import ProcessPoolExecutor
from concurrent.futures.process import BrokenProcessPool
from pathlib import Path

import pymupdf

from graphme.adapters.rendering.browser_office import RenderedPage
from graphme.application.page_regions import PixelBox
from graphme.domain.enums import DocumentFormat

RENDER_DPI = 144
"""Twice the 72 dpi a PDF states its own geometry in, so a point is two pixels."""
PREVIEW_DPI = 96
"""A page drawn for a reader to look at, not read."""


RASTER_PROCESSES = min(os.cpu_count() or 1, 8)
"""pymupdf holds the GIL while it rasters, so documents read side by side in threads would
draw one page at a time across the whole process; other processes draw in parallel."""
_pool: ProcessPoolExecutor | None = None
_pool_lock = threading.Lock()


def _raster_pool() -> ProcessPoolExecutor | None:
    """The process-wide pool, started on first use; none in a frozen app, which cannot start
    a Python of its own."""
    global _pool
    if getattr(sys, "frozen", False):
        return None
    with _pool_lock:
        if _pool is None:
            _pool = ProcessPoolExecutor(RASTER_PROCESSES,
                                        mp_context=multiprocessing.get_context("spawn"))
        return _pool


def _drawn_page(source: str, offset: int, dpi: int) -> tuple[int, int, bytes]:
    """Page `offset` (from 0) rastered: width, height and PNG. Top-level, so a spawned
    process can be handed it.
    ponytail: the file is opened once per page, a per-process open document if opening
    a large PDF shows up next to drawing its page."""
    with pymupdf.open(source) as document:  # type: ignore[no-untyped-call]
        pixmap = document.load_page(offset).get_pixmap(
            dpi=dpi, colorspace=pymupdf.csRGB, alpha=False)
        return pixmap.width, pixmap.height, pixmap.tobytes("png")


class PdfPageRenderer:
    """Every page of a PDF, drawn once."""

    def __init__(self, *, dpi: int = RENDER_DPI) -> None:
        self._dpi = dpi

    def render(
        self, source: Path, document_format: DocumentFormat
    ) -> tuple[RenderedPage, ...]:
        if document_format is not DocumentFormat.PDF:
            raise ValueError(f"{document_format} is not a PDF")
        with pymupdf.open(source) as document:  # type: ignore[no-untyped-call]
            count = document.page_count
        arguments = ([str(source)] * count, range(count), [self._dpi] * count)
        pool = _raster_pool()
        try:
            drawn = list(pool.map(_drawn_page, *arguments)) if pool else None
        except BrokenProcessPool:  # a worker died or could not start: draw here instead
            global _pool
            with _pool_lock:
                _pool = None
            drawn = None
        if drawn is None:
            drawn = list(map(_drawn_page, *arguments))
        return tuple(
            RenderedPage(index=offset + 1, width=width, height=height, png=png)
            for offset, (width, height, png) in enumerate(drawn)
        )

    def preview(self, source: Path, document_format: DocumentFormat, index: int) -> bytes:
        """Page `index` (from 1) alone, at PREVIEW_DPI."""
        if document_format is not DocumentFormat.PDF:
            raise ValueError(f"{document_format} is not a PDF")
        with pymupdf.open(source) as document:  # type: ignore[no-untyped-call]
            pixmap = document.load_page(index - 1).get_pixmap(
                dpi=PREVIEW_DPI, colorspace=pymupdf.csRGB, alpha=False)
            return bytes(pixmap.tobytes("png"))

    def previews(self, source: Path, document_format: DocumentFormat, indexes: Sequence[int]
                 ) -> dict[int, bytes]:
        """The pages `indexes` (from 1) for a reader: those the file has, by index."""
        with pymupdf.open(source) as document:  # type: ignore[no-untyped-call]
            count = document.page_count
        return {index: self.preview(source, document_format, index)
                for index in indexes if 1 <= index <= count}


INK_PAGE_SHARE = 0.1
"""How much of the page a vector path may cover and still be read as something drawn on
it. A report's layout is vector too -- the cell a column of text sits in, the band behind
a title -- and those cover a quarter of the page each."""
INK_PAGE_SPAN = 0.6
"""How much of a page's width or height a path may span. A rule drawn across the page
separates; it does not belong to whatever figure happens to touch it."""


def page_ink(source: Path, *, dpi: int = RENDER_DPI) -> dict[int, list[PixelBox]]:
    """Every vector path a PDF draws, in the pixels the page was rastered at.

    Frames, arrows and callouts are drawn, not placed: they never become nodes, so they
    are territory a figure's crop can take in rather than units of their own.
    """
    scale = dpi / 72.0
    found: dict[int, list[PixelBox]] = {}
    with pymupdf.open(source) as document:  # type: ignore[no-untyped-call]
        for offset in range(document.page_count):
            page = document.load_page(offset)
            width, height = page.rect.width, page.rect.height
            area = max(1.0, width * height)
            drawn: list[PixelBox] = []
            for path in page.get_drawings():
                rect = path["rect"] * page.rotation_matrix  # unrotated; the page is shown rotated
                if rect.width * rect.height > area * INK_PAGE_SHARE:
                    continue
                if rect.width > width * INK_PAGE_SPAN or rect.height > height * INK_PAGE_SPAN:
                    continue
                drawn.append(
                    PixelBox(
                        x0=rect.x0 * scale,
                        y0=rect.y0 * scale,
                        x1=rect.x1 * scale,
                        y1=rect.y1 * scale,
                    )
                )
            found[offset + 1] = drawn
    return found
