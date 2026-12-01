"""Thunderbird put on this machine for the user, and opened: its first run, with no account,
asks for one, and the sign-in to Gmail or Outlook is Thunderbird's (`thunderbird_mail` then
reads what it keeps). Mozilla's own installer, from Mozilla's download address, is run only
once it is found signed by Mozilla. Asked for by the user only (`POST
/v1/mail/thunderbird/install`); nothing here starts by itself.

On a Mac the disk image is mounted, its app checked (`codesign`) and copied to
`/Applications`, or `~/Applications` when that cannot be written. On Windows the installer is
checked (Authenticode) and run silently, which asks for an administrator once. Elsewhere the
system's package manager installs it.
"""
from __future__ import annotations

import base64
import os
import shutil
import subprocess
import sys
import tempfile
import threading
from collections.abc import Callable
from pathlib import Path
from typing import Any
from urllib.parse import urlsplit

import httpx

from graphme import processes

MOZILLA_TEAM = "43AQ936H96"
"""Mozilla Corporation's Apple developer team, which signs Thunderbird for the Mac."""
_LANGUAGES = {"ko": "ko", "en": "en-US"}


def download_url(platform: str, language: str) -> str:
    """Mozilla's address for the newest Thunderbird installer. LookupError where Thunderbird
    is installed by the system's package manager instead."""
    system = {"darwin": "osx", "win32": "win64"}.get(platform)
    if system is None:
        raise LookupError("install Thunderbird with this system's package manager")
    return ("https://download.mozilla.org/?product=thunderbird-latest-SSL"
            f"&os={system}&lang={_LANGUAGES.get(language, 'en-US')}")


def signed_by_mozilla_mac(codesign_details: str) -> bool:
    """`codesign -dv --verbose=2`'s words name Mozilla's team."""
    return f"TeamIdentifier={MOZILLA_TEAM}" in codesign_details.splitlines()


def signed_by_mozilla_windows(status: str, subject: str) -> bool:
    """Authenticode's verdict on the installer, and whom its certificate names."""
    return status.strip() == "Valid" and "O=Mozilla Corporation" in subject


def installed_app() -> Path | None:
    """Where Thunderbird is on this machine; None when it is not."""
    if sys.platform == "darwin":
        places = [Path("/Applications/Thunderbird.app"),
                  Path.home() / "Applications" / "Thunderbird.app"]
    elif sys.platform == "win32":
        places = [Path(os.environ[name]) / "Mozilla Thunderbird" / "thunderbird.exe"
                  for name in ("ProgramFiles", "ProgramFiles(x86)", "LOCALAPPDATA")
                  if name in os.environ]
    else:
        found = shutil.which("thunderbird")
        places = [Path(found)] if found else []
    return next((p for p in places if p.exists()), None)


def _download(url: str, into: Path, http: httpx.Client) -> Path:
    with http.stream("GET", url, follow_redirects=True, timeout=120) as answer:
        answer.raise_for_status()
        host = urlsplit(str(answer.url)).hostname or ""
        if not (host.endswith(".mozilla.net") or host.endswith(".mozilla.org")):
            raise RuntimeError(f"the download was sent to {host}, not Mozilla")
        path = into / Path(urlsplit(str(answer.url)).path).name.replace("%20", " ")
        with path.open("wb") as out:
            for chunk in answer.iter_bytes():
                out.write(chunk)
    return path


def _install_mac(image: Path, work: Path) -> Path:
    mount = work / "mount"
    mount.mkdir()
    processes.run(["hdiutil", "attach", "-nobrowse", "-readonly", "-mountpoint", str(mount),
                   str(image)], check=True, capture_output=True)
    try:
        app = mount / "Thunderbird.app"
        details = processes.run(["codesign", "-dv", "--verbose=2", str(app)],
                                capture_output=True, text=True)
        verified = processes.run(["codesign", "--verify", "--deep", "--strict", str(app)],
                                 capture_output=True)
        if verified.returncode != 0 or not signed_by_mozilla_mac(details.stderr):
            raise RuntimeError("the downloaded Thunderbird is not signed by Mozilla")
        system = Path("/Applications")
        place = (system if os.access(system, os.W_OK)
                 else Path.home() / "Applications") / "Thunderbird.app"
        place.parent.mkdir(parents=True, exist_ok=True)
        processes.run(["ditto", str(app), str(place)], check=True, capture_output=True)
        return place
    finally:
        processes.run(["hdiutil", "detach", str(mount), "-quiet"], capture_output=True)


def _powershell(script: str, *args: str) -> str:
    """`script` run with `args` as `$args`. Words after `-Command` are read as more script, not
    as arguments, so the whole call goes encoded, each argument a quoted literal."""
    quoted = " ".join("'" + arg.replace("'", "''") + "'" for arg in args)
    encoded = base64.b64encode(f"& {{ {script} }} {quoted}".encode("utf-16-le")).decode()
    done = processes.run(["powershell", "-NoProfile", "-NonInteractive", "-EncodedCommand",
                          encoded], capture_output=True, text=True)
    return str(done.stdout).strip()


def _install_windows(installer: Path) -> Path:
    status, _, subject = _powershell(
        "$s = Get-AuthenticodeSignature -LiteralPath $args[0]; "
        "\"$($s.Status)|$($s.SignerCertificate.Subject)\"", str(installer)).partition("|")
    if not signed_by_mozilla_windows(status, subject):
        raise RuntimeError("the downloaded Thunderbird installer is not signed by Mozilla")
    # Elevated: the installer writes to Program Files, and Windows asks the user once; a "no"
    # there is an error of Start-Process's, said apart from an installer that failed.
    ran = _powershell("try { Start-Process -FilePath $args[0] -ArgumentList '/S' -Verb RunAs "
                      "-Wait -ErrorAction Stop; 'ran' } catch { 'declined' }", str(installer))
    if ran == "declined":
        raise RuntimeError("Windows asked for an administrator's permission, and it was not given")
    found = installed_app()
    if found is None:
        raise RuntimeError("Thunderbird's installer ended without installing it")
    return found


def install_app(language: str, *, http: httpx.Client | None = None) -> Path:
    """Mozilla's newest Thunderbird downloaded, checked and installed; where it now is."""
    url = download_url(sys.platform, language)
    with tempfile.TemporaryDirectory(prefix="graphme-thunderbird-") as folder:
        work = Path(folder)
        with http or httpx.Client() as client:
            installer = _download(url, work, client)
        if sys.platform == "darwin":
            return _install_mac(installer, work)
        return _install_windows(installer)


def thunderbird_running() -> bool:
    """Whether a Thunderbird is running for this user."""
    if sys.platform == "win32":
        listed = processes.run(["tasklist", "/FI", "IMAGENAME eq thunderbird.exe", "/NH"],
                               capture_output=True, text=True)
        return "thunderbird.exe" in str(listed.stdout).lower()
    return processes.run(["pgrep", "-x", "thunderbird"], capture_output=True).returncode == 0


def launch_hidden(app: Path) -> None:
    """Thunderbird started out of the way -- hidden on a Mac, minimized and not in front on
    Windows -- to fetch new mail while the user works on."""
    if sys.platform == "darwin":
        command = ["open", "-g", "-j", str(app)]
        processes.popen(command, stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL,
                        stderr=subprocess.DEVNULL)
        return
    if sys.platform == "win32":  # pragma: no cover -- Windows only
        shown = subprocess.STARTUPINFO()  # type: ignore[attr-defined,unused-ignore]
        shown.dwFlags |= subprocess.STARTF_USESHOWWINDOW  # type: ignore[attr-defined,unused-ignore]
        shown.wShowWindow = 7  # SW_SHOWMINNOACTIVE
        processes.popen([str(app)], startupinfo=shown, stdin=subprocess.DEVNULL,
                        stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
        return
    processes.popen([str(app)], stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL,
                    stderr=subprocess.DEVNULL)


def launch_app(app: Path) -> None:
    """Thunderbird started, as the user would start it."""
    command = ["open", str(app)] if sys.platform == "darwin" else [str(app)]
    processes.popen(command, stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL,
                    stderr=subprocess.DEVNULL)


class ThunderbirdApp:
    """Whether Thunderbird is here, installing it once when asked, and opening it."""

    def __init__(self, *, find: Callable[[], Path | None] = installed_app,
                 install: Callable[[str], Path] = install_app,
                 launch: Callable[[Path], None] = launch_app,
                 running: Callable[[], bool] = thunderbird_running,
                 launch_hidden: Callable[[Path], None] = launch_hidden) -> None:
        self._find = find
        self._install = install
        self._launch = launch
        self._running = running
        self._launch_hidden = launch_hidden
        self._lock = threading.Lock()
        self._installing = False
        self._error: str | None = None

    def state(self) -> dict[str, Any]:
        with self._lock:
            return {"installed": self._find() is not None, "installing": self._installing,
                    "error": self._error, "running": self._running()}

    def install(self, language: str) -> None:
        """Installed behind; asked again while it installs, or once it is here, nothing new
        starts."""
        with self._lock:
            if self._installing or self._find() is not None:
                return
            self._installing, self._error = True, None
        threading.Thread(target=self._run, args=(language,), daemon=True).start()

    def _run(self, language: str) -> None:
        try:
            self._install(language)
        except Exception as error:  # noqa: BLE001 -- said on the page, which asks again
            with self._lock:
                self._error = str(error) or type(error).__name__
        finally:
            with self._lock:
                self._installing = False

    def keep_running(self) -> bool:
        """Thunderbird started out of sight when it is installed and not running, so new mail
        keeps coming; whether it was started."""
        app = self._find()
        if app is None or self._running():
            return False
        self._launch_hidden(app)
        return True

    def open(self) -> None:
        """LookupError when Thunderbird is not here."""
        app = self._find()
        if app is None:
            raise LookupError("Thunderbird is not installed")
        self._launch(app)
