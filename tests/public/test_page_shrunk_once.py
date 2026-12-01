"""A page sent in several calls is shrunk to what the model reads once, not once a call: every
question about a page (figures, pieces, outline, captions, references) carries the same page.
Invented picture."""
from __future__ import annotations

from io import BytesIO

import pytest
from PIL import Image

from graphme.adapters import chat


def _page() -> bytes:
    out = BytesIO()
    Image.new("RGB", (1190, 1684), "white").save(out, format="PNG")
    return out.getvalue()


def test_the_same_page_is_shrunk_once(monkeypatch: pytest.MonkeyPatch) -> None:
    resized: list[tuple[int, int]] = []
    original = Image.Image.resize

    def counted(self: Image.Image, size: tuple[int, int], *a: object, **k: object) -> Image.Image:
        resized.append(size)
        return original(self, size, *a, **k)  # type: ignore[arg-type]

    monkeypatch.setattr(Image.Image, "resize", counted)
    page = _page()
    parts = [chat.image_part(bytes(page)) for _ in range(5)]

    assert len(resized) == 1
    assert all(part == parts[0] for part in parts)
