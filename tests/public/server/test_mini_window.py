"""The small window opened from the app's own page: a conversation, or a new one. Invented ids."""
# ruff: noqa: F811 -- the workspace fixtures are test_workspaces's, used by name
from __future__ import annotations

from pathlib import Path
from typing import Any

import pytest
from fastapi.testclient import TestClient

from graphme import processes
from graphme.server import create_app
from graphme.server.state import Demo
from tests.public.server.test_workspaces import BASE, home, workspace_demo  # noqa: F401


@pytest.fixture
def started(monkeypatch: pytest.MonkeyPatch) -> list[list[str]]:
    runs: list[list[str]] = []
    monkeypatch.setattr(processes, "popen", lambda args, **kw: runs.append(list(args)))
    return runs


def test_the_page_opens_the_small_window_on_its_conversation(
    workspace_demo: Demo, started: list[list[str]]
) -> None:
    client = TestClient(create_app(workspace_demo), base_url=BASE)

    assert client.post("/v1/mini", json={"thread": "t9"}).status_code == 204
    assert client.post("/v1/mini", json={}).status_code == 204

    [one, other] = started
    assert one[2:4] == ["graphme.cli", "ask-window"]
    assert one[-4:] == ["--thread", "t9", "--server", BASE]
    # A new conversation is begun here, in the open workspace, and the window opened on it:
    # the window reaches this server, never an agent it would start beside it.
    made = other[other.index("--thread") + 1]
    assert client.get(f"/v1/threads/{made}").status_code == 200
    assert other[-2:] == ["--server", BASE]


def test_another_site_cannot_open_it(workspace_demo: Demo, started: list[Any]) -> None:
    client = TestClient(create_app(workspace_demo), base_url=BASE)

    refused = client.post("/v1/mini", json={}, headers={"origin": "https://invented.example"})

    assert refused.status_code == 403 and started == []


def test_a_conversation_id_that_is_not_one_is_refused(workspace_demo: Demo,
                                                       started: list[Any], home: Path) -> None:
    client = TestClient(create_app(workspace_demo), base_url=BASE)

    assert client.post("/v1/mini", json={"thread": "../x"}).status_code == 400
    assert started == []
