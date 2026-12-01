"""Thunderbird through the server: the accounts it keeps on this machine are listed, one is
connected with no password -- Thunderbird signed in already -- counted before anything is
read, and read into a workspace of its own like any mail account. An invented profile."""
# ruff: noqa: F811 -- the workspace fixtures are test_workspaces's, used by name
from __future__ import annotations

from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from graphme.adapters.sources.sign_in import FileVault
from graphme.server import create_app
from graphme.server.mail_accounts import MailAccounts
from graphme.server.state import Demo
from tests.public.server.conftest import read_as, until
from tests.public.server.test_workspaces import BASE, home, workspace_demo  # noqa: F401
from tests.public.test_thunderbird_mail import profile


@pytest.fixture
def thunderbird(workspace_demo: Demo, home: Path, tmp_path: Path) -> TestClient:
    profile(tmp_path / "Thunderbird")
    workspace_demo._mail = MailAccounts(  # type: ignore[attr-defined]
        home, workspace_demo.workspace_registry(), lambda fallback, account: FileVault(fallback),
        thunderbird=tmp_path / "Thunderbird")
    workspace_demo._run = read_as("a", "m.eml")  # type: ignore[method-assign]
    return TestClient(create_app(workspace_demo), base_url=BASE)


def test_the_accounts_thunderbird_keeps_are_listed(thunderbird: TestClient,
                                                   tmp_path: Path) -> None:
    [found] = thunderbird.get("/v1/mail/thunderbird").json()

    assert found["address"] == "kim@invented.test" and found["connected"] is False
    assert found["directory"].endswith("imap.invented.test")


def test_connecting_counts_then_reads_into_a_mail_workspace(
    thunderbird: TestClient, home: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    from graphme.server import mail_accounts
    monkeypatch.setattr(mail_accounts, "ASK_ABOVE_MESSAGES", 3)  # small: read at once
    [found] = thunderbird.get("/v1/mail/thunderbird").json()

    account = thunderbird.post("/v1/mail/thunderbird",
                               json={"directory": found["directory"]}).json()

    assert account["kind"] == "thunderbird" and account["address"] == "kim@invented.test"
    assert until(lambda: thunderbird.get("/v1/mail/accounts").json()[0]["state"] == "current")
    [listed] = thunderbird.get("/v1/mail/accounts").json()
    assert listed["count"]["messages"] == 3
    assert thunderbird.get("/v1/mail/thunderbird").json()[0]["connected"] is True
    assert not list((home / ".graphme" / "mail").glob("*"))  # no secret kept


def test_a_folder_thunderbird_does_not_keep_is_refused(thunderbird: TestClient,
                                                       tmp_path: Path) -> None:
    (tmp_path / "elsewhere").mkdir()

    answer = thunderbird.post("/v1/mail/thunderbird",
                              json={"directory": str(tmp_path / "elsewhere")})

    assert answer.status_code == 400
    assert thunderbird.get("/v1/mail/accounts").json() == []


def test_the_same_account_twice_is_refused(thunderbird: TestClient) -> None:
    [found] = thunderbird.get("/v1/mail/thunderbird").json()
    thunderbird.post("/v1/mail/thunderbird", json={"directory": found["directory"]})

    again = thunderbird.post("/v1/mail/thunderbird", json={"directory": found["directory"]})

    assert again.status_code == 400


@pytest.fixture
def installer(workspace_demo: Demo) -> list[str]:
    """Thunderbird absent until installed; what was installed and opened, in order."""
    from graphme.adapters.sources.thunderbird_install import ThunderbirdApp

    done: list[str] = []
    here: list[Path] = []

    def install(language: str) -> Path:
        done.append(f"install {language}")
        here.append(Path("/Applications/Thunderbird.app"))
        return here[0]

    workspace_demo._thunderbird_app = ThunderbirdApp(  # type: ignore[attr-defined]
        find=lambda: here[0] if here else None, install=install,
        launch=lambda app: done.append(f"open {app.name}"))
    return done


def test_thunderbird_is_installed_when_asked_then_opened(thunderbird: TestClient,
                                                          installer: list[str]) -> None:
    assert thunderbird.get("/v1/mail/thunderbird/app").json()["installed"] is False
    assert thunderbird.post("/v1/mail/thunderbird/open").status_code == 404

    thunderbird.post("/v1/mail/thunderbird/install", json={"language": "ko"})

    assert until(lambda: thunderbird.get("/v1/mail/thunderbird/app").json()["installed"])
    assert thunderbird.post("/v1/mail/thunderbird/open").status_code == 200
    assert installer == ["install ko", "open Thunderbird.app"]


def test_counting_waits_while_thunderbird_downloads(
    thunderbird: TestClient, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    import os
    import time

    from graphme.server import mail_accounts
    monkeypatch.setattr(mail_accounts, "THUNDERBIRD_QUIET_SECONDS", 3600.0)
    monkeypatch.setattr(mail_accounts, "THUNDERBIRD_LOOK_SECONDS", 0.05)
    [found] = thunderbird.get("/v1/mail/thunderbird").json()

    thunderbird.post("/v1/mail/thunderbird", json={"directory": found["directory"]})

    # The profile was written a moment ago: Thunderbird is taken to be downloading still.
    assert until(lambda: thunderbird.get("/v1/mail/accounts").json()[0]["state"] == "waiting")
    long_ago = time.time() - 7200
    for path in Path(found["directory"]).rglob("*"):
        os.utime(path, (long_ago, long_ago))
    assert until(lambda: thunderbird.get("/v1/mail/accounts").json()[0]["state"] == "counted")
    assert thunderbird.get("/v1/mail/accounts").json()[0]["count"]["messages"] == 3


def test_the_server_starting_starts_thunderbird_for_a_connected_account(
    thunderbird: TestClient, workspace_demo: Demo
) -> None:
    from graphme.adapters.sources.thunderbird_install import ThunderbirdApp

    started: list[Path] = []
    workspace_demo._thunderbird_app = ThunderbirdApp(  # type: ignore[attr-defined]
        find=lambda: Path("/Applications/Thunderbird.app"), install=lambda language: Path(),
        launch=lambda app: None, running=lambda: False, launch_hidden=started.append)
    workspace_demo.start_mail_sync()
    assert started == []  # no Thunderbird account: nothing to keep running
    workspace_demo.stop_mail_sync()
    [found] = thunderbird.get("/v1/mail/thunderbird").json()
    thunderbird.post("/v1/mail/thunderbird", json={"directory": found["directory"]})

    workspace_demo.start_mail_sync()
    workspace_demo.stop_mail_sync()

    assert started == [Path("/Applications/Thunderbird.app")]


def test_start_at_login_is_asked_and_set_from_the_page(
    thunderbird: TestClient, monkeypatch: pytest.MonkeyPatch
) -> None:
    from graphme import login_item

    kept: list[list[str]] = []
    monkeypatch.setattr(login_item, "enabled", lambda: bool(kept))
    monkeypatch.setattr(login_item, "enable", lambda command: kept.append(command))
    monkeypatch.setattr(login_item, "disable", lambda: kept.clear())

    assert thunderbird.get("/v1/login-item").json() == {"enabled": False, "supported": True}
    assert thunderbird.put("/v1/login-item", json={"enabled": True}).json()["enabled"] is True
    assert kept and "--agent" in kept[0]
    assert thunderbird.put("/v1/login-item", json={"enabled": False}).json()["enabled"] is False
    assert thunderbird.put("/v1/login-item", json={"enabled": True},
                           headers={"Origin": "https://elsewhere.invented"}).status_code == 403



def test_an_account_says_when_its_new_mail_is_read(thunderbird: TestClient) -> None:
    [found] = thunderbird.get("/v1/mail/thunderbird").json()
    thunderbird.post("/v1/mail/thunderbird", json={"directory": found["directory"]})

    [account] = thunderbird.get("/v1/mail/accounts").json()

    assert account["mode"] == "on_change"  # a Thunderbird account reads new mail as it comes
