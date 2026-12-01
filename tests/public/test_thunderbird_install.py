"""Thunderbird installed for the user when it is not here -- Mozilla's own installer, checked to
be signed by Mozilla before it runs -- and opened, where its first run asks for a mail account.
Nothing is downloaded: the installer and the launcher are stand-ins."""
from __future__ import annotations

import sys
import threading
from pathlib import Path

import pytest

from graphme.adapters.sources.thunderbird_install import (
    ThunderbirdApp,
    _powershell,
    download_url,
    signed_by_mozilla_mac,
    signed_by_mozilla_windows,
)
from tests.public.server.conftest import until

MOZILLA = ("Identifier=org.mozilla.thunderbird\n"
           "Authority=Developer ID Application: Mozilla Corporation (43AQ936H96)\n"
           "TeamIdentifier=43AQ936H96\n")


def test_only_mozillas_signature_is_taken() -> None:
    assert signed_by_mozilla_mac(MOZILLA)
    assert not signed_by_mozilla_mac(MOZILLA.replace("43AQ936H96", "ZZZZZZZZZZ"))
    assert not signed_by_mozilla_mac("")
    assert signed_by_mozilla_windows("Valid", "CN=Mozilla Corporation, O=Mozilla Corporation")
    assert not signed_by_mozilla_windows("NotSigned", "CN=Mozilla Corporation")
    assert not signed_by_mozilla_windows("Valid", "CN=Someone Else")


def test_the_installer_comes_from_mozilla_in_the_users_language() -> None:
    assert download_url("darwin", "ko") == (
        "https://download.mozilla.org/?product=thunderbird-latest-SSL&os=osx&lang=ko")
    assert download_url("win32", "en").endswith("os=win64&lang=en-US")
    with pytest.raises(LookupError):
        download_url("linux", "en")


class _Here:
    def __init__(self, app: Path | None = None) -> None:
        self.app = app
        self.opened: list[Path] = []
        self.installs = 0
        self.gate = threading.Event()
        self.fails = False

    def find(self) -> Path | None:
        return self.app

    def install(self, language: str) -> Path:
        self.installs += 1
        self.gate.wait(5)
        if self.fails:
            raise RuntimeError("the installer is not signed by Mozilla")
        self.app = Path("/Applications/Thunderbird.app")
        return self.app

    def launch(self, app: Path) -> None:
        self.opened.append(app)


def _app(here: _Here) -> ThunderbirdApp:
    return ThunderbirdApp(find=here.find, install=here.install, launch=here.launch,
                          running=lambda: False, launch_hidden=lambda app: None)


def test_installing_runs_once_behind_and_ends_installed() -> None:
    here = _Here()
    app = _app(here)
    assert app.state() == {"installed": False, "installing": False, "error": None,
                           "running": False}

    app.install("ko")
    app.install("ko")  # asked again while it runs: still one
    assert app.state()["installing"] is True
    here.gate.set()

    assert until(lambda: app.state()["installed"])
    assert here.installs == 1 and app.state()["installing"] is False


def test_a_failed_install_is_said() -> None:
    here = _Here()
    here.fails = True
    here.gate.set()
    app = _app(here)

    app.install("ko")

    assert until(lambda: app.state()["error"] is not None)
    assert "not signed by Mozilla" in str(app.state()["error"])
    assert app.state()["installed"] is False


def test_opening_starts_thunderbird_and_needs_it_installed() -> None:
    here = _Here()
    app = _app(here)
    with pytest.raises(LookupError):
        app.open()

    here.app = Path("/Applications/Thunderbird.app")
    app.open()

    assert here.opened == [Path("/Applications/Thunderbird.app")]


def test_a_closed_thunderbird_is_started_out_of_sight_and_an_open_one_left_alone() -> None:
    here = _Here(Path("/Applications/Thunderbird.app"))
    up: list[bool] = [False]
    hidden: list[Path] = []
    app = ThunderbirdApp(find=here.find, install=here.install, launch=here.launch,
                         running=lambda: up[0], launch_hidden=hidden.append)

    assert app.keep_running() is True and hidden == [Path("/Applications/Thunderbird.app")]
    up[0] = True
    assert app.keep_running() is False and len(hidden) == 1
    assert app.state()["running"] is True
    assert here.opened == []  # nothing brought to the front


def test_nothing_is_started_where_thunderbird_is_not_installed() -> None:
    hidden: list[Path] = []
    here = _Here()
    app = ThunderbirdApp(find=here.find, install=here.install, launch=here.launch,
                         running=lambda: False, launch_hidden=hidden.append)

    assert app.keep_running() is False and hidden == []


@pytest.mark.skipif(sys.platform != "win32", reason="Windows PowerShell")
def test_the_installer_path_reaches_powershell_as_it_is_written() -> None:
    path = r"C:\Temp\graphme-thunderbird-x\Thunderbird Setup 'beta' \"$HOME\".exe"
    assert _powershell('"[$($args[0])]"', path) == f"[{path}]"


def test_a_declined_administrator_prompt_is_said_as_such(monkeypatch: pytest.MonkeyPatch,
                                                         tmp_path: Path) -> None:
    from graphme.adapters.sources import thunderbird_install

    said = iter(["Valid|CN=Mozilla Corporation, O=Mozilla Corporation", "declined"])
    monkeypatch.setattr(thunderbird_install, "_powershell", lambda *_: next(said))
    monkeypatch.setattr(thunderbird_install, "installed_app", lambda: None)
    with pytest.raises(RuntimeError, match="administrator"):
        thunderbird_install._install_windows(tmp_path / "Thunderbird Setup.exe")
