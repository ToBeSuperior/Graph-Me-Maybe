"""The browser capture runs in a process of its own without importing the graphme package."""
from __future__ import annotations

import subprocess
import sys
from pathlib import Path
from typing import Any

import pytest

from graphme.adapters.rendering import browser_office


def test_the_capture_process_imports_no_graphme_module(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    asked: list[list[str]] = []

    def run(args: list[str], **kwargs: Any) -> subprocess.CompletedProcess[str]:
        asked.append(args)
        return subprocess.CompletedProcess(args, 1, "", "invented failure")

    monkeypatch.setattr("graphme.release_assets.ready_to_draw", lambda *a, **k: None)
    monkeypatch.setattr(browser_office.processes, "run", run)
    capture = browser_office._run_capture(tmp_path / "viewer", None, 800, 1.0, 30.0)
    with pytest.raises(RuntimeError, match="invented failure"):
        capture(tmp_path / "missing.docx", "docx", tmp_path)

    command = asked[0]
    assert command[0] == sys.executable
    started = subprocess.run(
        [command[0], "-X", "importtime", *command[1:]],
        capture_output=True, text=True, cwd=tmp_path, timeout=60, check=False)
    imported = [line.rsplit("|", 1)[-1].strip() for line in started.stderr.splitlines()
                if line.startswith("import time:")]
    assert imported, started.stderr
    assert [name for name in imported if name.split(".")[0] == "graphme"] == []
    assert started.returncode == 1
