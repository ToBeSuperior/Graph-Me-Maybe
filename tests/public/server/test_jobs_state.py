"""Jobs: every build, reading, embedding and export is kept by its id; two slots, one job in
each at a time."""
from __future__ import annotations

import threading
from pathlib import Path
from typing import Any

import pytest

from graphme.server import state
from graphme.server.state import Demo
from tests.public.server.conftest import FakeSpace, read_as, until


class FakeRag:
    """Embeds when let: `release` holds it, so a test sees it under way."""
    def question_period(self, question: str, history: Any = ()) -> Any:
        return None  # the split names no period

    def __init__(self) -> None:
        self.release = threading.Event()
        self.embedded = 0

    def embed(self, *, on_progress: Any = None) -> int:
        self.release.wait(5)
        self.embedded += 1
        return 3

    def embed_passages(self, document_ids: Any, on_progress: Any = None) -> int:
        return 0


def _file(demo: Demo, tmp_path: Path, name: str = "a.docx") -> str:
    (tmp_path / name).write_bytes(name.encode())
    return demo.open_path(str(tmp_path / name))


def test_every_job_is_kept_by_its_id_with_what_it_is(demo: Demo, tmp_path: Path) -> None:
    demo._run = read_as("a", "a.docx")  # type: ignore[method-assign]
    doc = _file(demo, tmp_path)

    first = demo.build_corpus([doc], "")
    assert until(lambda: first.state == "done")
    second = demo.build_corpus([doc], "", put=False)
    exported = demo.start_export("dump", None)

    assert first.id and second.id and exported.id and len({first.id, second.id, exported.id}) == 3
    assert list(demo.jobs.values()) == [first, second, exported]
    assert (first.kind, second.kind, exported.kind) == ("build", "read", "dump")


def test_a_read_job_reads_and_puts_nothing_in_the_space(
    demo: Demo, space: FakeSpace, tmp_path: Path
) -> None:
    """A file read on its own, the way a build reads it, stopped before the graph space."""
    ran: list[str] = []

    def run(session: Any) -> None:
        ran.append(session.source.name)
        read_as("a", "a.docx")(session)

    demo._run = run  # type: ignore[method-assign]
    job = demo.build_corpus([_file(demo, tmp_path)], "", put=False)

    assert until(lambda: job.state == "done"), job
    assert ran == ["a.docx"] and job.documents == 1
    assert space.put == []


def test_an_embedding_takes_the_builds_slot(demo: Demo, tmp_path: Path) -> None:
    rag = FakeRag()
    demo.graph._rag = rag  # type: ignore[assignment]

    job = demo.start_embed()
    assert job.kind == "embed" and job.state == "embedding"
    with pytest.raises(state.Busy):
        demo.build_corpus([_file(demo, tmp_path)], "")
    with pytest.raises(state.Busy):
        demo.start_embed()
    rag.release.set()

    assert until(lambda: job.state == "done"), job
    assert job.embedded == 3 and rag.embedded == 1


def test_an_embedding_says_the_time_left_at_its_pace(
    demo: Demo, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Ten of forty passages in ten seconds: thirty seconds left; nothing said before any."""
    import types

    from graphme.server import corpus_builds

    clock = [100.0]
    monkeypatch.setattr(corpus_builds, "time", types.SimpleNamespace(
        monotonic=lambda: clock[0], sleep=corpus_builds.time.sleep))
    said: list[float | None] = []
    release = threading.Event()

    class PacedRag:
        def embed(self, *, on_progress: Any = None) -> int:
            on_progress(0, 40)
            said.append(demo.build.remaining)
            clock[0] = 110.0
            on_progress(10, 40)
            said.append(demo.build.remaining)
            release.wait(5)
            return 40

    demo.graph._rag = PacedRag()  # type: ignore[assignment]
    job = demo.start_embed()
    assert until(lambda: len(said) == 2)
    release.set()
    assert until(lambda: job.state == "done")
    assert said == [None, 30]


def test_a_build_embeds_only_when_asked_and_a_key_is_set(demo: Demo, tmp_path: Path) -> None:
    rag = FakeRag()
    rag.release.set()
    demo.graph._rag = rag  # type: ignore[assignment]
    demo.settings = demo.settings.model_copy(update={"embedding_key": "invented-key"})
    demo._run = read_as("a", "a.docx")  # type: ignore[method-assign]
    doc = _file(demo, tmp_path)

    plain = demo.build_corpus([doc], "", embed=False)
    assert until(lambda: plain.state == "done") and rag.embedded == 0
    demo.drop([doc])
    doc = _file(demo, tmp_path, "b.docx")
    embedded = demo.build_corpus([doc], "")
    assert until(lambda: embedded.state == "done") and rag.embedded == 1


def test_only_a_build_or_a_reading_is_cancelled(demo: Demo, tmp_path: Path) -> None:
    rag = FakeRag()
    demo.graph._rag = rag  # type: ignore[assignment]
    embedding = demo.start_embed()
    with pytest.raises(state.Busy):
        demo.cancel(embedding)
    rag.release.set()
    assert until(lambda: embedding.state == "done")
    with pytest.raises(state.Busy):
        demo.cancel(demo.start_export("dump", None))

    release = threading.Event()
    demo._run = lambda session: release.wait(5)  # type: ignore[method-assign]
    build = demo.build_corpus([_file(demo, tmp_path)], "")
    assert demo.cancel(build) is build
    release.set()
    assert until(lambda: build.state == "cancelled"), build


def test_documents_are_embedded_as_they_are_put(demo: Demo, space: FakeSpace,
                                                tmp_path: Path) -> None:
    """Each document's passages are embedded behind the build once it is put, the last one
    still being read; what spans the corpus (rating, likeness, versions) runs once at the end,
    with nothing left to embed."""
    said: list[tuple[str, Any]] = []
    """("put", id), ("embed", ids) behind the build, ("settle", ids it still embedded)"""
    first_embedded = threading.Event()
    put = space.put_document

    def put_document(extracted: Any) -> None:
        put(extracted)
        said.append(("put", extracted.document.id))
    space.put_document = put_document  # type: ignore[method-assign]

    class BehindRag:
        def embed_passages(self, document_ids: Any, on_progress: Any = None) -> int:
            said.append(("embed", list(document_ids)))
            first_embedded.set()
            return 2

        def embed(self, *, on_progress: Any = None) -> int:
            embedded = {i for kind, ids in said if kind == "embed" for i in ids}
            left = [i for kind, i in said if kind == "put" and i not in embedded]
            said.append(("settle", left))
            return 2 * len(left)

    demo.graph._rag = BehindRag()  # type: ignore[assignment]
    demo.settings = demo.settings.model_copy(update={"embedding_key": "invented-key"})

    def run(session: Any) -> None:
        name = session.source.name
        if name == "c.docx":  # read last: until the first is embedded, or two seconds
            first_embedded.wait(2)
        read_as(name[0], name)(session)

    demo._run = run  # type: ignore[method-assign]
    docs = [_file(demo, tmp_path, name) for name in ("a.docx", "b.docx", "c.docx")]
    job = demo.build_corpus(docs, "")

    assert until(lambda: job.state == "done"), job
    embeds = [i for i, (kind, _) in enumerate(said) if kind == "embed"]
    assert embeds and said[embeds[0]][1] == [said[0][1]], said  # the first put, first
    assert embeds[0] < said.index(("put", "c")), said
    settles = [ids for kind, ids in said if kind == "settle"]
    assert len(settles) == 1 and said[-1][0] == "settle"
    behind = {i for kind, ids in said if kind == "embed" for i in ids}
    assert behind | set(settles[0]) == {"a", "b", "c"}  # every passage embedded, once
    assert not behind & set(settles[0]) and job.embedded == 6
