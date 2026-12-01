"""Model-call slots go to the document let in first, and a build lets documents in by the pages
held in memory, not by their number. Invented files only."""
from __future__ import annotations

import threading
import time
from concurrent.futures import ThreadPoolExecutor
from typing import Any

import pytest

from graphme.adapters.rendering.browser_office import RenderedPage
from graphme.server import state
from graphme.server.state import Demo
from tests.fakes.documents import named_document
from tests.public.server.conftest import FakeSpace, until


def _queue(slots: Any, lanes: list[Any]) -> list[int]:
    """Each lane waits for a slot while the only one is held; the order they get it in."""
    woken: list[int] = []
    slots.acquire(0)
    threads = []
    for n, lane in enumerate(lanes):
        def take(n: int = n, lane: Any = lane) -> None:
            with lane:
                woken.append(n)
        threads.append(threading.Thread(target=take))
        threads[-1].start()
        assert until(lambda n=n: len(slots._waiting) == n + 1)
    slots.release()
    for thread in threads:
        thread.join(5)
    return woken


def test_slots_favour_the_document_let_in_first() -> None:
    slots = state.OrderedSlots(1)
    # Arrived second, third, first -- but the first let in goes first, then by arrival.
    assert _queue(slots, [slots.lane(2), slots.lane(1), slots.lane(1)]) == [1, 2, 0]


def test_a_call_with_no_document_is_not_starved() -> None:
    slots = state.OrderedSlots(1)
    assert _queue(slots, [slots.lane(0), slots.lane(1), slots.lane()]) == [2, 0, 1]


def test_the_feed_lets_in_by_pages_held(
    demo: Demo, space: FakeSpace, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(state, "PAGES_HELD", 5)
    monkeypatch.setattr(state, "online_only", lambda path: False)
    monkeypatch.setattr(state, "embedded_in", lambda path: [])
    sizes = {"big": 8, "a": 2, "b": 2}
    files = []
    for name in sizes:
        path = demo.root / "drive" / f"{name}.pdf"
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_bytes(f"%PDF-1.4 invented {name}".encode())
        files.append(path)
    gates = {name: threading.Event() for name in sizes}
    let_in: list[str] = []

    def read(session: Any) -> None:
        gates[session.source.stem].wait(10)
        session.extracted = named_document({"big": "b1", "a": "a1", "b": "c1"}[session.source.stem],
                                           session.source.name)
        session.state = "done"

    starting = demo.start

    def start(doc: str, stop: Any = None) -> Any:
        session = starting(doc, stop)
        stem = session.source.stem
        session.pages = tuple(RenderedPage(index=i, width=1, height=1, png=b"x")
                              for i in range(sizes[stem]))
        let_in.append(stem)
        return session

    demo._run = read  # type: ignore[method-assign]
    demo.start = start  # type: ignore[method-assign]
    demo.readers = ThreadPoolExecutor(max_workers=4)
    demo.reading_at_once = 4
    build = demo.build_corpus([demo.open_path(str(f)) for f in files], "test")

    # Bigger than the cap, let in with nothing held; nothing more while its pages are held.
    assert until(lambda: let_in == ["big"])
    time.sleep(0.6)
    assert let_in == ["big"]
    gates["big"].set()
    assert until(lambda: sorted(let_in) == ["a", "b", "big"])
    gates["a"].set()
    gates["b"].set()
    assert until(lambda: build.state == "done", 10), build
