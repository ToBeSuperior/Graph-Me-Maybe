"""A build from a cloud drive downloads no more than it reads at once and as many again waiting
their turn: a whole folder fetched ahead filled the disk faster than it was read. Each file is
given back to the cloud as soon as it is read. Invented files only."""
from __future__ import annotations

import threading
import time
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from typing import Any

import pytest

from graphme.server import state
from graphme.server.state import Demo
from tests.fakes.documents import named_document
from tests.public.server.conftest import FakeSpace, until


def test_a_build_keeps_no_more_downloaded_than_it_reads_and_queues(
    demo: Demo, space: FakeSpace, monkeypatch: pytest.MonkeyPatch
) -> None:
    files = []
    for n in range(10):
        path = demo.root / "drive" / f"memo{n}.pdf"
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_bytes(f"%PDF-1.4 invented {n}".encode())
        files.append(path)
    here: set[Path] = set()  # downloaded and not given back yet
    peak = [0]
    lock = threading.Lock()

    def fetched(path: Path) -> None:
        with lock:
            here.add(Path(path))
            peak[0] = max(peak[0], len(here))

    real_hash = state.content_hash

    def hashing(path: Path) -> Any:
        fetched(path)  # reading the content downloads it
        return real_hash(path)

    def given_back(paths: Any) -> int:
        with lock:
            here.difference_update(Path(p) for p in paths)
        return len(list(paths))

    monkeypatch.setattr(state, "content_hash", hashing)
    monkeypatch.setattr(state, "online_only", lambda path: True)
    monkeypatch.setattr(state, "evict", given_back)
    monkeypatch.setattr(state, "embedded_in", lambda path: [])

    def read(session: Any) -> None:
        fetched(session.source)
        time.sleep(0.05)
        session.extracted = named_document(f"{int(session.source.stem[4:]) + 1:x}",
                                           session.source.name)
        session.state = "done"

    demo._run = read  # type: ignore[method-assign]
    demo.readers = ThreadPoolExecutor(max_workers=2)
    demo.reading_at_once = 2

    build = demo.build_corpus([demo.open_path(str(f)) for f in files], "test")

    assert until(lambda: build.state == "done", 10), build
    assert len(space.put) == 10 and build.documents == 10
    assert peak[0] <= 4  # two read at once, two waiting -- never the folder
    assert until(lambda: not here)  # every one given back


def test_a_file_downloaded_again_after_it_was_given_back_is_given_back_again(
    demo: Demo, space: FakeSpace, monkeypatch: pytest.MonkeyPatch
) -> None:
    # macOS's Spotlight indexes a file a build downloaded, reading it -- after the build gave it
    # back -- and the drive downloads it again. Once indexed it is left alone.
    path = demo.root / "drive" / "memo.pdf"
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_bytes(b"%PDF-1.4 invented")
    online = {path: True}
    indexed: list[Path] = []

    def given_back(paths: Any) -> int:
        for p in paths:
            online[Path(p)] = True
            if not indexed:  # the indexer reads it once, a moment later
                indexed.append(Path(p))
                threading.Timer(0.05, lambda: online.__setitem__(path, False)).start()
        return 1

    monkeypatch.setattr(state, "online_only", lambda p: online.get(Path(p), False))
    monkeypatch.setattr(state, "evict", given_back)
    monkeypatch.setattr(state, "embedded_in", lambda p: [])
    monkeypatch.setattr(state, "SETTLE_SECONDS", (0.2, 0.4))

    def read(session: Any) -> None:
        online[Path(session.source)] = False  # read: downloaded
        session.extracted = named_document("a", session.source.name)
        session.state = "done"

    demo._run = read  # type: ignore[method-assign]
    build = demo.build_corpus([demo.open_path(str(path))], "test")

    assert until(lambda: build.state == "done"), build
    assert until(lambda: bool(indexed))
    time.sleep(0.6)  # past the indexer's read and the checks after the build
    assert online[path]  # given back again, for good


def test_a_document_let_in_is_never_looked_for_before_its_reading_exists(
    demo: Demo, space: FakeSpace, monkeypatch: pytest.MonkeyPatch
) -> None:
    # The build waits on the documents let in while the feeder lets in more; one counted as let
    # in before its reading was made was looked up and failed the whole build.
    files = []
    for n in range(3):
        path = demo.root / "drive" / f"note{n}.pdf"
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_bytes(f"%PDF-1.4 invented {n}".encode())
        files.append(path)
    monkeypatch.setattr(state, "online_only", lambda path: False)
    monkeypatch.setattr(state, "embedded_in", lambda path: [])

    def read(session: Any) -> None:
        session.extracted = named_document(f"{int(session.source.stem[4:]) + 1:x}",
                                           session.source.name)
        session.state = "done"

    demo._run = read  # type: ignore[method-assign]
    demo.readers = ThreadPoolExecutor(max_workers=2)
    starting = demo.start

    def slow_start(doc: str, stop: Any = None) -> Any:
        time.sleep(0.5)  # the build looks at what was let in meanwhile
        return starting(doc, stop)

    demo.start = slow_start  # type: ignore[method-assign]
    build = demo.build_corpus([demo.open_path(str(f)) for f in files], "test")

    assert until(lambda: build.state in ("done", "error"), 10), build
    assert build.state == "done", build.error


def _opening_held(demo: Demo, space: FakeSpace, monkeypatch: pytest.MonkeyPatch,
                  fails: bool = False) -> tuple[threading.Event, list[str], list[str]]:
    """The graph space opening until the event is set; each document drawn (no model) and
    read (one vision call) said in the lists returned."""
    opens = threading.Event()
    drawn: list[str] = []
    asked: list[str] = []

    def graph_space() -> Any:
        opens.wait()
        if fails:
            raise RuntimeError("Neo4j did not start")
        demo.graph._space = space  # type: ignore[assignment]
        return space

    demo.graph._space = None
    monkeypatch.setattr(demo.graph, "graph_space", graph_space)
    monkeypatch.setattr(state, "online_only", lambda path: False)
    monkeypatch.setattr(state, "embedded_in", lambda path: [])

    def prepare(session: Any) -> None:
        session.extracted = named_document(session.source.stem, session.source.name)
        drawn.append(session.source.stem)

    demo._prepare = prepare  # type: ignore[method-assign]
    demo._read = lambda session: asked.append(session.source.stem)  # type: ignore[method-assign]
    demo._enrich = lambda session: None  # type: ignore[method-assign]
    demo._drawn = lambda session: None  # type: ignore[method-assign]
    demo.readers = ThreadPoolExecutor(max_workers=2)
    return opens, drawn, asked


def _two_files(demo: Demo) -> list[Path]:
    files = []
    for name in ("a", "b"):
        path = demo.root / "drive" / f"{name}.pdf"
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_bytes(f"%PDF-1.4 invented {name}".encode())
        files.append(path)
    return files


def test_documents_are_drawn_while_the_graph_opens_and_read_once_it_says(
    demo: Demo, space: FakeSpace, monkeypatch: pytest.MonkeyPatch
) -> None:
    opens, drawn, asked = _opening_held(demo, space, monkeypatch)
    files = _two_files(demo)
    held = state.content_hash(files[1])
    assert held is not None
    space.hashes.add(held)  # b is in the graph already

    build = demo.build_corpus([demo.open_path(str(f)) for f in files], "test")

    assert until(lambda: sorted(drawn) == ["a", "b"])
    time.sleep(0.3)
    assert asked == []  # no model call before the graph says what it holds
    opens.set()
    assert until(lambda: build.state == "done", 10), build
    assert asked == ["a"] and build.known == 1 and len(space.put) == 1


def test_a_cancel_while_the_graph_opens_lets_every_held_reading_go(
    demo: Demo, space: FakeSpace, monkeypatch: pytest.MonkeyPatch
) -> None:
    opens, drawn, asked = _opening_held(demo, space, monkeypatch)
    docs = [demo.open_path(str(f)) for f in _two_files(demo)]
    build = demo.build_corpus(docs, "test")
    assert until(lambda: len(drawn) == 2)

    demo.cancel_build()

    assert until(lambda: all(demo.sessions[d].state == "cancelled" for d in docs))
    opens.set()
    assert until(lambda: build.state == "cancelled", 10), build
    assert asked == []


def test_a_graph_that_fails_to_open_fails_the_build_without_a_hang(
    demo: Demo, space: FakeSpace, monkeypatch: pytest.MonkeyPatch
) -> None:
    opens, drawn, _ = _opening_held(demo, space, monkeypatch, fails=True)
    build = demo.build_corpus([demo.open_path(str(f)) for f in _two_files(demo)], "test")
    assert until(lambda: len(drawn) == 2)
    opens.set()
    assert until(lambda: build.state == "error", 10), build
