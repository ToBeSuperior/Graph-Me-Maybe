"""Jobs over HTTP: started with 202 and an id, polled, cancelled, and their files fetched."""
from __future__ import annotations

import hashlib
import threading
import time
from pathlib import Path
from typing import Any

import pytest
from fastapi.testclient import TestClient

from graphme.server.state import Demo
from tests.public.server.conftest import FakeAdmin, FakeSpace, read_as, until


def _upload(client: TestClient, name: str = "a.docx") -> str:
    said: str = client.post("/v1/files", files={"file": (name, name.encode())}).json()["id"]
    return said


def _settled(client: TestClient, job_id: str) -> dict[str, Any]:
    said: dict[str, Any] = {}

    def done() -> bool:
        said.update(client.get(f"/v1/jobs/{job_id}").json())
        return said["state"] in ("done", "error", "cancelled")

    until(done)
    return said


def test_a_build_is_a_job_polled_by_its_id(
    demo: Demo, space: FakeSpace, client: TestClient
) -> None:
    demo._run = read_as("a", "a.docx")  # type: ignore[method-assign]
    file_id = _upload(client)

    started = client.post("/v1/jobs/build", json={"files": [file_id]})

    assert started.status_code == 202
    job = started.json()
    assert job["kind"] == "build" and started.headers["location"] == f"/v1/jobs/{job['id']}"
    assert _settled(client, job["id"])["state"] == "done"
    assert space.put == ["a"]
    assert [j["id"] for j in client.get("/v1/jobs").json()] == [job["id"]]


def test_a_folder_on_the_servers_machine_is_built(
    demo: Demo, space: FakeSpace, client: TestClient, tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """Named as the server's working directory sees it, and kept by its absolute path."""
    folder = tmp_path / "docs"
    folder.mkdir()
    (folder / "a.docx").write_bytes(b"a")
    (folder / "notes.txt").write_text("not a document")
    demo._run = read_as("a", "a.docx")  # type: ignore[method-assign]
    monkeypatch.chdir(tmp_path)

    job = client.post("/v1/jobs/build", json={"folder": "docs"}).json()

    assert _settled(client, job["id"])["state"] == "done" and space.put == ["a"]
    assert job["source"] == str(folder)
    assert all(Path(path).is_absolute() for path in demo.catalog.values())
    assert client.post("/v1/jobs/build", json={"folder": str(tmp_path / "x")}).status_code == 400
    assert client.post("/v1/jobs/build", json={"folder": "a\x00b"}).status_code == 400
    assert not any(path.endswith(".txt") for path in demo.catalog.values())
    assert client.post("/v1/jobs/build", json={"files": ["unknown"]}).status_code == 400
    assert client.post("/v1/jobs/build", json={"files": "not a list"}).status_code == 400


def test_a_read_job_puts_nothing_in_the_space(
    demo: Demo, space: FakeSpace, client: TestClient
) -> None:
    demo._run = read_as("a", "a.docx")  # type: ignore[method-assign]
    file_id = _upload(client)

    job = client.post("/v1/jobs/read", json={"files": [file_id]}).json()

    assert job["kind"] == "read" and _settled(client, job["id"])["state"] == "done"
    assert space.put == []
    assert client.post("/v1/jobs/read", json={"files": []}).status_code == 400


def test_one_job_at_a_time_in_each_slot_and_the_slots_side_by_side(
    demo: Demo, client: TestClient
) -> None:
    release = threading.Event()

    def run(session: Any) -> None:
        release.wait(5)
        read_as("a", "a.docx")(session)

    demo._run = run  # type: ignore[method-assign]
    file_id = _upload(client)

    building = client.post("/v1/jobs/build", json={"files": [file_id]}).json()
    for second in ("/v1/jobs/build", "/v1/jobs/read"):
        told = client.post(second, json={"files": [file_id]})
        assert told.status_code == 409 and told.json()["detail"], second
    assert client.post("/v1/jobs/embed").status_code == 409
    dumping = client.post("/v1/jobs/dump", json={"docs": ["a"]})
    assert dumping.status_code == 202, "an export reads the graph; it runs beside a build"
    release.set()
    assert _settled(client, building["id"])["state"] == "done"
    assert _settled(client, dumping.json()["id"])["state"] == "done"


def test_a_build_is_cancelled_and_an_embedding_is_not(
    demo: Demo, client: TestClient
) -> None:
    release = threading.Event()
    demo._run = lambda session: release.wait(5)  # type: ignore[method-assign]
    job = client.post("/v1/jobs/build", json={"files": [_upload(client)]}).json()

    said = client.post(f"/v1/jobs/{job['id']}/cancel")
    release.set()

    assert said.status_code == 200 and said.json()["id"] == job["id"]
    assert _settled(client, job["id"])["state"] == "cancelled"
    assert client.post("/v1/jobs/nothing/cancel").status_code == 404

    class Rag:
        def embed(self, *, on_progress: Any = None) -> int:
            release.wait(5)
            return 0

    release.clear()
    demo.graph._rag = Rag()  # type: ignore[assignment]
    embedding = client.post("/v1/jobs/embed").json()
    assert embedding["kind"] == "embed"
    assert client.post(f"/v1/jobs/{embedding['id']}/cancel").status_code == 409
    release.set()
    assert _settled(client, embedding["id"])["state"] == "done"


def test_a_dump_is_made_in_the_background_and_then_fetched(
    space: FakeSpace, client: TestClient
) -> None:
    job = client.post("/v1/jobs/dump", json={"docs": ["a"]}).json()

    assert job["kind"] == "dump"
    settled = _settled(client, job["id"])
    assert settled["state"] == "done" and settled["dump_ready"] is True
    assert space.asked == [["a"]]
    got = client.get(f"/v1/jobs/{job['id']}/file")
    assert got.status_code == 200 and got.content == b"DUMP"

    later = client.post("/v1/jobs/dump").json()
    assert _settled(client, later["id"])["state"] == "done"
    assert client.get(f"/v1/jobs/{job['id']}/file").status_code == 404, "written over since"
    assert client.get(f"/v1/jobs/{later['id']}/file").status_code == 200
    assert client.post("/v1/jobs/dump", json={"docs": []}).status_code == 400


def test_an_upload_goes_only_to_an_aura_address_and_only_when_confirmed(
    space: FakeSpace, admin: FakeAdmin, client: TestClient
) -> None:
    good = {"uri": "neo4j+s://abcd1234.databases.neo4j.io", "user": "neo4j",
            "password": "s3cret-pw", "confirm": True, "docs": ["a"]}

    for bad in ({"uri": "bolt://x"}, {"confirm": False}, {"password": ""}, {"docs": []}):
        assert client.post("/v1/jobs/aura-upload", json={**good, **bad}).status_code == 400
    assert admin.uploads == []

    job = client.post("/v1/jobs/aura-upload", json=good).json()
    settled = _settled(client, job["id"])

    assert settled["kind"] == "aura-upload" and settled["state"] == "done"
    assert admin.uploads == [{"dump": b"DUMP", "uri": good["uri"], "user": "neo4j",
                              "password": "s3cret-pw"}]
    assert "s3cret-pw" not in str(settled) and "s3cret-pw" not in client.get("/v1/jobs").text
    assert space.asked == [["a"]]
    assert client.get(f"/v1/jobs/{job['id']}/file").status_code == 404, "not a dump job"


def test_jobs_are_listed_newest_first_and_an_unknown_one_is_a_404(
    demo: Demo, client: TestClient
) -> None:
    first = client.post("/v1/jobs/dump").json()
    _settled(client, first["id"])
    second = client.post("/v1/jobs/dump").json()
    _settled(client, second["id"])

    assert [j["id"] for j in client.get("/v1/jobs").json()] == [second["id"], first["id"]]
    assert client.get("/v1/jobs/nothing").status_code == 404
    assert client.get("/v1/jobs/nothing/file").status_code == 404


def test_a_build_stopped_passes_over_what_is_not_read_yet(
    demo: Demo, client: TestClient
) -> None:
    """Cancelled, the files still waiting are passed over -- not counted as failures."""
    release = threading.Event()
    demo._run = lambda session: release.wait(5)  # type: ignore[method-assign]
    files = [_upload(client, "a.docx"), _upload(client, "b.docx")]
    job = client.post("/v1/jobs/build", json={"files": files}).json()

    client.post(f"/v1/jobs/{job['id']}/cancel")
    release.set()
    said = _settled(client, job["id"])

    assert said["state"] == "cancelled" and said["failed"] == [] and said["skipped"] == 2


def test_a_failed_export_says_why_and_never_the_password(demo, monkeypatch) -> None:
    # The page said only "could not export (see the server log)", twice over.
    def fails(*args, **kwargs):
        raise RuntimeError("docker start failed: /bin/sh: set: illegal option -\n"
                           "uploading with s3cret")

    monkeypatch.setattr(demo.graph, "export", fails)
    job = demo.start_export("upload", None, {"uri": "neo4j+s://x.databases.neo4j.io",
                                             "user": "neo4j", "password": "s3cret"})
    import time
    for _ in range(50):
        if job.state == "error":
            break
        time.sleep(0.05)
    assert job.state == "error"
    assert "illegal option" in job.message
    assert "s3cret" not in job.message


def test_a_build_says_how_long_it_took_and_stops_counting_when_done(
    demo: Demo, client: TestClient
) -> None:
    demo._run = read_as("a", "a.docx")  # type: ignore[method-assign]
    job = client.post("/v1/jobs/build", json={"files": [_upload(client)]}).json()
    assert job["elapsed"] is not None and job["elapsed"] >= 0

    took = _settled(client, job["id"])["elapsed"]
    time.sleep(0.05)
    assert client.get(f"/v1/jobs/{job['id']}").json()["elapsed"] == took
    assert client.get("/v1/jobs").json()[0]["elapsed"] == took


def test_a_folder_is_read_while_it_is_still_being_walked(
    demo: Demo, space: FakeSpace, client: TestClient, tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """A cloud drive lists a large folder for minutes: what is found is read meanwhile, and a
    cancel stops the walk itself."""
    from graphme.application import ingest

    folder = tmp_path / "Box"
    (folder / "early").mkdir(parents=True)
    (folder / "late").mkdir()
    (folder / "early" / "a.docx").write_bytes(b"a")
    (folder / "late" / "b.docx").write_bytes(b"b")
    held = threading.Event()
    real = ingest.os.scandir

    def scandir(path: Any) -> Any:
        if Path(path).name == "late":
            held.wait(5)
        return real(path)

    monkeypatch.setattr(ingest.os, "scandir", scandir)
    read: list[str] = []

    def run(session: Any) -> None:
        name = Path(session.source).name
        read.append(name)
        read_as(hashlib.sha256(name.encode()).hexdigest()[:8], name)(session)

    demo._run = run  # type: ignore[method-assign]

    job = client.post("/v1/jobs/build", json={"folder": str(folder)}).json()

    assert until(lambda: read == ["a.docx"]), read  # read before "late" has listed
    client.post(f"/v1/jobs/{job['id']}/cancel")
    held.set()
    assert _settled(client, job["id"])["state"] == "cancelled"
    assert read == ["a.docx"]


def test_a_file_the_graph_holds_unchanged_at_its_path_is_not_opened(
    demo: Demo, space: FakeSpace, client: TestClient, tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """Opening a file a cloud drive keeps online only downloads it: one the graph already holds
    at that path, changed at the same time, is known by that alone."""
    from graphme.adapters.storage.neo4j_space import modified_at
    from graphme.server import state

    folder = tmp_path / "Box"
    folder.mkdir()
    (folder / "held.docx").write_bytes(b"held")
    (folder / "new.docx").write_bytes(b"new")
    space.stamps[str(folder / "held.docx")] = modified_at(folder / "held.docx")
    hashed: list[str] = []
    real = state.content_hash

    def content_hash(path: Path) -> str | None:
        hashed.append(Path(path).name)
        return real(path)

    monkeypatch.setattr(state, "content_hash", content_hash)
    read: list[str] = []

    def run(session: Any) -> None:
        name = Path(session.source).name
        read.append(name)
        read_as(hashlib.sha256(name.encode()).hexdigest()[:8], name)(session)

    demo._run = run  # type: ignore[method-assign]

    job = client.post("/v1/jobs/build", json={"folder": str(folder)}).json()

    said = _settled(client, job["id"])
    assert said["state"] == "done" and said["known"] == 1
    assert read == ["new.docx"] and "held.docx" not in hashed


def test_files_already_on_this_machine_are_read_before_those_a_drive_must_fetch(
    demo: Demo, space: FakeSpace, client: TestClient, tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    from graphme.server import state

    folder = tmp_path / "Box"
    folder.mkdir()
    for name in ("a-cloud.docx", "b-cloud.docx", "c-here.docx"):
        (folder / name).write_bytes(name.encode())
    monkeypatch.setattr(state, "online_only", lambda path: "cloud" in Path(path).name)
    demo.reading_at_once = 1
    read: list[str] = []

    def run(session: Any) -> None:
        name = Path(session.source).name
        read.append(name)
        read_as(hashlib.sha256(name.encode()).hexdigest()[:8], name)(session)

    demo._run = run  # type: ignore[method-assign]
    names = ("a-cloud.docx", "b-cloud.docx", "c-here.docx")
    docs = [demo.open_path(str(folder / n)) for n in names]

    job = demo.build_corpus(docs, "Box")

    assert _settled(client, job.id)["state"] == "done"
    assert read[0] == "c-here.docx"


def test_a_held_file_is_counted_as_known_and_done_once_the_walk_finds_it(
    demo: Demo, space: FakeSpace, client: TestClient, tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """What is left to read is said right from the walk: a file the graph holds unchanged is not
    counted as waiting until its turn comes."""
    from graphme.adapters.storage.neo4j_space import modified_at

    folder = tmp_path / "Box"
    (folder / "later").mkdir(parents=True)
    for name in ("a-new.docx", "b-new.docx", "c-new.docx", "d-new.docx"):
        (folder / name).write_bytes(name.encode())
    held_file = folder / "later" / "e-held.docx"  # found after the four, behind them in turn
    held_file.write_bytes(b"held")
    space.stamps[str(held_file)] = modified_at(held_file)
    demo.reading_at_once = 1
    held = threading.Event()

    def run(session: Any) -> None:
        held.wait(5)
        name = Path(session.source).name
        read_as(hashlib.sha256(name.encode()).hexdigest()[:8], name)(session)

    demo._run = run  # type: ignore[method-assign]

    job = client.post("/v1/jobs/build", json={"folder": str(folder)}).json()

    def said() -> dict[str, Any]:
        return dict(client.get(f"/v1/jobs/{job['id']}").json())

    assert until(lambda: said()["looked"] == 5)
    assert until(lambda: said()["known"] == 1), said()  # while the first is still being read
    # The graph holding it is as good as having read it: counted among the done, of all found.
    assert until(lambda: said()["total"] == 5 and said()["done"] == 1), said()
    held.set()
    assert _settled(client, job["id"])["state"] == "done"
