"""Documents are drawn a few at a time: each render has its own process, port and folder, so
one document's drawing does not hold up the next one's first model call."""
from __future__ import annotations

from pathlib import Path

from graphme.server import state
from graphme.server.state import Demo
from tests.public.server.conftest import SETTINGS


def test_several_documents_draw_at_once(tmp_path: Path) -> None:
    demo = Demo(SETTINGS, renderer=None, root=tmp_path / "server")  # type: ignore[arg-type]
    at_once = getattr(state, "RENDERS_AT_ONCE", 2)
    assert at_once > 1
    held = [demo.drawing.acquire(blocking=False) for _ in range(at_once)]
    assert all(held)
    assert not demo.drawing.acquire(blocking=False)


def test_every_model_call_at_once_keeps_its_connection(tmp_path: Path) -> None:
    demo = Demo(SETTINGS, renderer=None, root=tmp_path / "server")  # type: ignore[arg-type]
    pool = demo.client._transport._pool  # type: ignore[attr-defined]
    assert pool._max_keepalive_connections >= state.VLM_CALLS_AT_ONCE
    assert pool._max_connections >= 100  # httpx's own cap, not lowered
