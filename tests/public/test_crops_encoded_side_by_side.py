"""A page's crops are encoded side by side: the encoder lets go of the interpreter while it
works, and a page of photographs otherwise waited on each in turn. Invented page only."""
from __future__ import annotations

import threading
from typing import Any

from graphme.application import visual_crops
from graphme.domain.enums import DocumentFormat
from tests.public.test_a_band_across_the_page_is_backdrop import _bound


def test_a_pages_crops_are_encoded_at_once(monkeypatch: Any) -> None:
    together = threading.Barrier(2, timeout=2)
    met: list[bool] = []

    def put(store: Any, image: bytes) -> str:
        try:
            together.wait()
            met.append(True)
        except threading.BrokenBarrierError:
            met.append(False)
        return "f" * 64

    monkeypatch.setattr(visual_crops, "put_crop", put)
    _bound(DocumentFormat.PDF)
    assert met.count(True) >= 2  # two met: they ran at once (an odd one out has no partner)
