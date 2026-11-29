"""A folder walked for its documents when some of it answers slowly: a cloud drive's folder
(Box Drive) is listed by asking the cloud, and one listing can time out. Invented folders."""
from __future__ import annotations

import errno
import os
import threading
from pathlib import Path
from typing import Any

import pytest

from graphme.application import ingest
from graphme.application.ingest import documents_at


def _tree(root: Path) -> Path:
    for folder in ("a", "b", "b/deep"):
        (root / folder).mkdir(parents=True, exist_ok=True)
    (root / "a" / "one.pdf").write_bytes(b"%PDF")
    (root / "b" / "two.docx").write_bytes(b"docx")
    (root / "b" / "deep" / "three.xlsx").write_bytes(b"xlsx")
    (root / "b" / "notes.txt").write_text("not a document")
    return root


def _slow(monkeypatch: pytest.MonkeyPatch, where: Path, times: int) -> list[str]:
    """`where` times out `times` times before it lists; every listing is recorded."""
    listed: list[str] = []
    real = os.scandir
    left = [times]

    def scandir(path: Any) -> Any:
        listed.append(str(path))
        if Path(path) == where and left[0] != 0:
            left[0] -= 1
            raise OSError(errno.ETIMEDOUT, "Operation timed out", str(path))
        return real(path)

    monkeypatch.setattr(ingest.os, "scandir", scandir)
    monkeypatch.setattr(ingest, "RETRY_DELAYS", (0.0, 0.0))
    monkeypatch.setattr(ingest, "REST_SECONDS", 0.0)
    monkeypatch.setattr(ingest, "PACE_SECONDS", 0.0)
    return listed


def test_a_folder_that_times_out_once_is_asked_again(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    root = _tree(tmp_path / "Box")
    _slow(monkeypatch, root / "b", times=1)
    skipped: list[Path] = []

    found = documents_at(root, skipped=skipped)

    assert [p.name for p in found] == ["one.pdf", "three.xlsx", "two.docx"]
    assert skipped == []


def test_a_folder_that_never_lists_is_passed_over_and_the_rest_read(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    root = _tree(tmp_path / "Box")
    _slow(monkeypatch, root / "b", times=-1)  # never
    skipped: list[Path] = []

    found = documents_at(root, skipped=skipped)

    assert [p.name for p in found] == ["one.pdf"]
    assert skipped == [root / "b"]


def test_each_document_found_is_counted_as_it_is_found(tmp_path: Path) -> None:
    root = _tree(tmp_path / "Box")
    counted: list[int] = []

    documents_at(root, on_found=counted.append)

    assert counted == [1, 2, 3]


def test_without_a_record_of_what_was_passed_over_a_timeout_is_raised(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    root = _tree(tmp_path / "Box")
    _slow(monkeypatch, root / "b", times=-1)

    with pytest.raises(OSError):
        documents_at(root)


def test_a_folder_still_timing_out_is_asked_once_more_after_the_rest(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    # Box answers "too many requests" for minutes at a time: a folder that ran out of tries
    # while it did is asked again once everything else is listed.
    root = _tree(tmp_path / "Box")
    _slow(monkeypatch, root / "b", times=3)  # every try of the first pass
    skipped: list[Path] = []

    found = documents_at(root, skipped=skipped)

    assert [p.name for p in found] == ["one.pdf", "three.xlsx", "two.docx"]
    assert skipped == []


def test_once_the_source_times_out_folders_are_listed_slower(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    root = _tree(tmp_path / "Box")
    _slow(monkeypatch, root / "b", times=1)
    monkeypatch.setattr(ingest, "PACE_SECONDS", 7.0)
    waits: list[float] = []
    monkeypatch.setattr(ingest, "sleep", waits.append)  # this walk only, not every thread

    documents_at(root, skipped=[])

    assert 7.0 in waits  # spaced out after the time-out


def test_a_folder_that_answers_is_listed_without_waiting(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    root = _tree(tmp_path / "Box")
    waits: list[float] = []
    monkeypatch.setattr(ingest, "sleep", waits.append)  # this walk only, not every thread

    documents_at(root, skipped=[])

    assert waits == []


def test_folders_of_installed_code_are_never_opened(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    # A project copied into a drive carries thousands of package folders; none holds a document
    # of the user's, and each costs a listing asked of the cloud.
    root = _tree(tmp_path / "Box")
    for code in ("node_modules/pkg/docs", "__pycache__", "venv/lib/site-packages/pkg"):
        (root / "a" / code).mkdir(parents=True)
        (root / "a" / code / "readme.pdf").write_bytes(b"%PDF")
    listed = _slow(monkeypatch, root, times=0)

    found = documents_at(root, skipped=[])

    assert [p.name for p in found] == ["one.pdf", "three.xlsx", "two.docx"]
    assert not any(part in path for path in listed
                   for part in ("node_modules", "__pycache__", "site-packages"))


def test_folders_are_listed_side_by_side(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    # A cloud drive's listing is a wait on the cloud: four sibling folders are asked at once,
    # or this barrier, which lets them through only together, times out.
    root = tmp_path / "Box"
    for name in ("p", "q", "r", "s"):
        (root / name).mkdir(parents=True)
        (root / name / f"{name}.pdf").write_bytes(b"%PDF")
    together = threading.Barrier(4, timeout=3)
    real = os.scandir

    def scandir(path: Any) -> Any:
        if Path(path).parent == root:
            together.wait()
        return real(path)

    monkeypatch.setattr(ingest.os, "scandir", scandir)

    found = documents_at(root, skipped=[])

    assert [p.name for p in found] == ["p.pdf", "q.pdf", "r.pdf", "s.pdf"]


def test_each_document_is_handed_on_as_it_is_found(tmp_path: Path) -> None:
    root = _tree(tmp_path / "Box")
    heard: list[str] = []

    documents_at(root, on_document=lambda path: heard.append(path.name))

    assert sorted(heard) == ["one.pdf", "three.xlsx", "two.docx"]


def test_a_walk_asked_to_stop_lists_no_further(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    root = _tree(tmp_path / "Box")
    listed = _slow(monkeypatch, root, times=0)

    documents_at(root, skipped=[], stopped=lambda: bool(listed))

    assert listed == [str(root)]


def test_a_source_that_answers_again_is_listed_side_by_side_again(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, caplog: pytest.LogCaptureFixture
) -> None:
    # One time-out slows the walk to a folder at a time; folders answering again bring the
    # side-by-side listing back, and both turns are said in the log.
    root = tmp_path / "Box"
    for n in range(12):
        (root / f"f{n}").mkdir(parents=True)
        (root / f"f{n}" / f"{n}.pdf").write_bytes(b"%PDF")
    real = os.scandir
    pause = threading.Event()
    active = [0]
    peak = [0]
    timed_out = [False]
    lock = threading.Lock()

    def scandir(path: Any) -> Any:
        if Path(path) == root and not timed_out[0]:
            timed_out[0] = True
            raise OSError(errno.ETIMEDOUT, "Operation timed out", str(path))
        with lock:
            active[0] += 1
            peak[0] = max(peak[0], active[0])
        pause.wait(0.05)
        with lock:
            active[0] -= 1
        return real(path)

    monkeypatch.setattr(ingest.os, "scandir", scandir)
    monkeypatch.setattr(ingest, "RETRY_DELAYS", (0.0,))
    monkeypatch.setattr(ingest, "PACE_SECONDS", 0.0)
    monkeypatch.setattr(ingest, "RECOVER_AFTER", 2)
    caplog.set_level("INFO", logger="graphme.application.ingest")

    found = documents_at(root, skipped=[])

    assert len(found) == 12
    assert peak[0] > 1
    said = caplog.text
    assert "timed out" in said and "one folder at a time" in said and "side by side again" in said
