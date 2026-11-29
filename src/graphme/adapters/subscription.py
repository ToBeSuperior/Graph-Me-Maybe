"""CLIProxyAPI, the program that lets documents be read through subscription accounts.

It is fetched into the app's home (`subscription/bin`) from one pinned release, kept only once
its SHA-256 matches, and run as a child of this process on this machine's loopback, at a port
the OS assigns. Its config is written here and holds one client key made on first use; the
management API stays off (an empty secret) and so does the control panel. Accounts are the
credential files the program keeps in `auth/`; only their names are ever read.
"""
from __future__ import annotations

import atexit
import json
import os
import platform as platforms
import secrets
import shutil
import signal
import subprocess
import sys
import tarfile
import tempfile
import threading
import time
import urllib.request
import zipfile
from collections.abc import Callable
from pathlib import Path
from typing import Any

from graphme import processes
from graphme.adapters.local_models import Fetch, Progress, ServerBuild, _end, _free_port
from graphme.adapters.storage.local_neo4j import _digest, _fetch

CLIPROXY_VERSION = "8.0.60"
_RELEASE = f"https://github.com/router-for-me/CLIProxyAPI/releases/download/v{CLIPROXY_VERSION}"
_BUILDS = {
    ("darwin", "arm64"): ("CLIProxyAPI_8.0.60_darwin_aarch64.tar.gz",
                          "9be68e64fc614a5474b98d310bb9057d6bdecb619cedec01febbb4073fdb19df"),
    ("darwin", "x64"): ("CLIProxyAPI_8.0.60_darwin_amd64.tar.gz",
                        "8892224d75f3d29a33efd0e4b8a00bb97505266cf2b9bc80d1adb3a787d89910"),
    ("linux", "arm64"): ("CLIProxyAPI_8.0.60_linux_aarch64.tar.gz",
                         "1c45a42770b5307a52599a2668645face8fb95c0f2dc6ee610e0992592c643d8"),
    ("linux", "x64"): ("CLIProxyAPI_8.0.60_linux_amd64.tar.gz",
                       "34720cd10deef235481e80625e0c02dee934eefdd03dc8bc4f327156fa766211"),
    ("win32", "arm64"): ("CLIProxyAPI_8.0.60_windows_aarch64.zip",
                         "e265ba0088fe3f504e5e80d0aaa49d7272f9d3d1431ba03ee46df9583831504c"),
    ("win32", "x64"): ("CLIProxyAPI_8.0.60_windows_amd64.zip",
                       "c81a2c51aeab819c6e4840ad62f8d8f4143706b9fa7682f4a769683e0044fff1"),
}
"""(platform, machine) -> archive name and the SHA-256 GitHub states for it."""

KINDS = {"claude": "-claude-login", "chatgpt": "-codex-login", "gemini": "-antigravity-login"}
"""Account kind -> the program's login flag."""
_PREFIXES = {"claude-": "claude", "codex-": "chatgpt", "antigravity-": "gemini"}
"""Credential file name prefix -> account kind."""

WAIT_SECONDS = 60
SIGN_IN_SECONDS = 600
URL_SECONDS = 15
PORT_EXIT_SECONDS = 5
_PORTS = {"claude": 54545, "chatgpt": 1455, "gemini": 51121}
"""Account kind -> the port its login listens on for the browser's return."""
_INVITATION = "Visit the following URL to continue authentication:"


def cliproxy_build(platform: str = sys.platform, machine: str | None = None) -> ServerBuild:
    """The pinned build for this machine."""
    arch = "arm64" if (machine or platforms.machine()).lower() in {"arm64", "aarch64"} else "x64"
    system = platform if platform in {"darwin", "win32"} else "linux"
    found = _BUILDS.get((system, arch))
    if found is None:
        raise RuntimeError(f"no CLIProxyAPI build for {system} {arch}")
    return ServerBuild(url=f"{_RELEASE}/{found[0]}", sha256=found[1])


def _offered(url: str, key: str, timeout: float) -> list[str]:
    """The model names the program at `url` lists; `OSError` or `ValueError` when it does not
    answer."""
    request = urllib.request.Request(f"{url}/models", headers={"Authorization": f"Bearer {key}"})
    try:
        with urllib.request.urlopen(request, timeout=timeout) as answer:  # noqa: S310 -- loopback
            return [str(row["id"]) for row in json.load(answer).get("data", [])]
    except (LookupError, TypeError, AttributeError) as error:
        raise ValueError(f"not a model list: {error}") from error


def _healthy(port: int, key: str) -> bool:
    try:
        _offered(f"http://127.0.0.1:{port}/v1", key, 2)
    except (OSError, ValueError):
        return False
    return True


def _image(pid: int) -> str:
    """The program name of process `pid`, empty when there is none."""
    try:
        if sys.platform == "win32":
            out = processes.run(["tasklist", "/FI", f"PID eq {pid}", "/FO", "CSV", "/NH"],
                                capture_output=True, text=True, timeout=30).stdout.strip()
            return out.split('","')[0].lstrip('"') if out.startswith('"') else ""
        out = processes.run(["ps", "-p", str(pid), "-o", "comm="], capture_output=True,
                            text=True, timeout=30).stdout
        return str(out).strip().rsplit("/", 1)[-1]
    except (OSError, subprocess.TimeoutExpired):
        return ""


def _stop_pid(pid: int) -> None:
    """The process `pid` ended, if it is still there."""
    try:
        if sys.platform == "win32":
            processes.run(["taskkill", "/PID", str(pid), "/F"], capture_output=True, timeout=60)
        else:
            os.kill(pid, signal.SIGTERM)
    except OSError:
        pass


_gateways: list[Gateway] = []


def stop_all() -> None:
    for gateway in list(_gateways):
        gateway.stop()


class Gateway:
    """CLIProxyAPI under `root` (`<home>/subscription`) and the child running it."""

    def __init__(
        self, root: Path, *, fetch: Fetch = _fetch, popen: Callable[..., Any] = processes.popen,
        platform: str = sys.platform, build: ServerBuild | None = None,
        healthy: Callable[[int, str], bool] = _healthy,
        stop_pid: Callable[[int], None] = _stop_pid,
        image: Callable[[int], str] = _image,
    ) -> None:
        self.root = root
        self._fetch = fetch
        self._popen = popen
        self._platform = platform
        self._build = build
        self._healthy = healthy
        self._stop_pid = stop_pid
        self._image = image
        self._lock = threading.Lock()
        self._child: Any = None
        self._url = ""
        self._login: Any = None
        self._login_kind = ""
        self._login_lock = threading.Lock()

    @property
    def _exe(self) -> Path:
        name = "cli-proxy-api.exe" if self._platform == "win32" else "cli-proxy-api"
        return self.root / "bin" / name

    @property
    def _auth(self) -> Path:
        return self.root / "auth"

    def _private_auth(self) -> None:
        """The accounts folder made readable by this user alone before any account lands in
        it (on Windows the folder's own rights hold)."""
        self._auth.mkdir(mode=0o700, parents=True, exist_ok=True)

    def installed(self) -> bool:
        return self._exe.is_file()

    def install(self, on_progress: Progress | None = None) -> None:
        """The program fetched and kept once its checksum holds; refused, nothing kept, when
        it does not."""
        if self.installed():
            return
        build = self._build or cliproxy_build(self._platform)
        self.root.mkdir(parents=True, exist_ok=True)
        with tempfile.TemporaryDirectory(dir=self.root) as scratch:
            archive = Path(scratch) / build.url.rsplit("/", 1)[-1]
            self._fetch(build.url, archive, on_progress)
            if _digest(archive) != build.sha256:
                raise RuntimeError(f"{archive.name}: checksum does not match -- not installed")
            data = self._member(archive)
            partial = Path(scratch) / self._exe.name
            partial.write_bytes(data)
            partial.chmod(0o755)
            self._exe.parent.mkdir(parents=True, exist_ok=True)
            partial.replace(self._exe)

    def _member(self, archive: Path) -> bytes:
        """The program's bytes out of `archive`, found by name."""
        name = self._exe.name
        if archive.name.endswith(".zip"):
            with zipfile.ZipFile(archive) as zipped:
                for entry in zipped.namelist():
                    if entry.rsplit("/", 1)[-1] == name:
                        return zipped.read(entry)
        else:
            with tarfile.open(archive) as tarred:
                for member in tarred.getmembers():
                    extracted = tarred.extractfile(member) if member.isfile() else None
                    if extracted is not None and member.name.rsplit("/", 1)[-1] == name:
                        return extracted.read()
        raise RuntimeError(f"{archive.name}: no {name} in it")

    # Serving ----------------------------------------------------------------------------------

    def _key(self) -> str | None:
        try:
            config = json.loads((self.root / "config.yaml").read_text(encoding="utf-8"))
            return str(config["access"]["api-keys"][0])
        except (OSError, ValueError, LookupError, TypeError):
            return None

    def _config(self, port: int) -> str:
        """The config for `port`, its client key the one an earlier start made; the key."""
        key = self._key() or secrets.token_hex(16)
        # JSON is YAML, and quotes a path with spaces or Hangul safely.
        text = json.dumps({
            "config-version": 8,
            "server": {"host": "127.0.0.1", "port": port},
            "management": {"allow-remote": False, "secret-key": "", "disable-control-panel": True},
            "access": {"api-keys": [key]},
            "oauth": {"auth-dir": str(self._auth)},
        }, ensure_ascii=False, indent=2)
        # The key is for this user alone (on Windows the folder's own rights hold).
        handle = os.open(self.root / "config.yaml", os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600)
        with os.fdopen(handle, "w", encoding="utf-8") as out:
            out.write(text)
        return key

    def running_address(self) -> tuple[str, str] | None:
        """`(address, client key)` of the child when it is running now, else None -- starts
        nothing, and never waits for a start under way (that one is not running yet)."""
        child, url = self._child, self._url  # set together under `_lock` once it answers
        if child is not None and child.poll() is None:
            return url, self._key() or ""
        return None

    def models(self, timeout: float) -> list[str]:
        """The model names the running child lists; `LookupError` when none is running,
        `OSError` or `ValueError` when it does not answer. Never starts it."""
        address = self.running_address()
        if address is None:
            raise LookupError("the subscription gateway is not running")
        return _offered(*address, timeout)

    def serve(self) -> tuple[str, str]:
        """`(address ending /v1, client key)`, the child started if it is not running."""
        with self._lock:
            if self._child is not None and self._child.poll() is None:
                return self._url, self._key() or ""
            if not self.installed():
                raise LookupError("CLIProxyAPI is not installed")
            self._stop_earlier()
            self._private_auth()
            port = _free_port()
            key = self._config(port)
            log = (self.root / "gateway.log").open("ab")
            options: dict[str, Any] = {"stdout": log, "stderr": subprocess.STDOUT,
                                       "stdin": subprocess.DEVNULL, "cwd": str(self.root)}
            if self._platform != "win32":
                options["start_new_session"] = True
            try:
                child = self._popen([str(self._exe), "-config", str(self.root / "config.yaml")],
                                    **options)
            finally:
                log.close()
            (self.root / "child.pid").write_text(str(child.pid), encoding="utf-8")
            for _ in range(WAIT_SECONDS):
                if self._healthy(port, key):
                    break
                if child.poll() is not None:
                    self._forget(child)
                    raise RuntimeError(f"the subscription gateway stopped -- see {log.name}")
                time.sleep(1)
            else:
                self._forget(child)
                raise RuntimeError(f"the subscription gateway did not start -- see {log.name}")
            self._url, self._child = f"http://127.0.0.1:{port}/v1", child  # the child last
            if not _gateways:
                atexit.register(stop_all)
            if self not in _gateways:
                _gateways.append(self)
            return self._url, key

    def _forget(self, child: Any) -> None:
        """A child that did not come up ended, and its pid not kept for the next start."""
        _end(child)
        (self.root / "child.pid").unlink(missing_ok=True)

    def _stop_earlier(self) -> None:
        """A child an earlier run of the app left is ended before a new one starts."""
        marker = self.root / "child.pid"
        try:
            pid = int(marker.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            return
        # The number may be another program's now; only our own is ended.
        if self._image(pid).lower().removesuffix(".exe") == "cli-proxy-api":
            self._stop_pid(pid)
        marker.unlink(missing_ok=True)

    def stop(self) -> None:
        """The child and a sign-in under way ended."""
        with self._lock:
            child, self._child = self._child, None
        with self._login_lock:
            login, self._login = self._login, None
        for running in (child, login):
            if running is not None:
                _end(running)
        (self.root / "child.pid").unlink(missing_ok=True)

    # Signing in -------------------------------------------------------------------------------

    def signing_in(self) -> str | None:
        """The kind being signed in, None when none is under way."""
        with self._login_lock:
            if self._login is not None and self._login.poll() is None:
                return self._login_kind
            return None

    def sign_in(self, kind: str, *, timeout: float = SIGN_IN_SECONDS) -> str:
        """The address to open in a browser to sign `kind` in. The login process stays up to
        take the browser's return, and is ended after `timeout`."""
        if kind not in KINDS:
            raise LookupError(f"no account kind {kind}")
        if not self.installed():
            raise RuntimeError("CLIProxyAPI is not installed")
        with self._login_lock:
            if self._login is not None and self._login.poll() is None:
                raise RuntimeError("a sign-in is already under way")
            self._private_auth()
            config = self.root / "config.yaml"
            if not config.is_file():
                self._config(_free_port())
            options: dict[str, Any] = {"stdout": subprocess.PIPE, "stderr": subprocess.STDOUT,
                                       "stdin": subprocess.DEVNULL, "cwd": str(self.root)}
            if self._platform != "win32":
                options["start_new_session"] = True
            child = self._popen([str(self._exe), KINDS[kind], "-no-browser", "-config",
                                 str(config)], **options)
            self._login, self._login_kind = child, kind
        found: list[str] = []
        seen, ended = threading.Event(), threading.Event()

        def read() -> None:
            # The output can carry tokens later on: only the address is kept, the rest dropped.
            invited = False
            for raw in child.stdout:
                line = raw.decode("utf-8", errors="replace").strip()
                if invited and not found and line.startswith("https://"):
                    found.append(line)
                    seen.set()
                invited = invited or line == _INVITATION
            ended.set()

        threading.Thread(target=read, daemon=True).start()
        started = time.monotonic()
        while not (seen.is_set() or ended.is_set()) and time.monotonic() - started < URL_SECONDS:
            seen.wait(0.05)
        if not found:
            early = time.monotonic() - started < PORT_EXIT_SECONDS
            _end(child)
            if ended.is_set() and early:
                raise RuntimeError(f"port {_PORTS[kind]} is in use -- close what uses it and "
                                   "sign in again")
            raise RuntimeError("the sign-in could not start")
        timer = threading.Timer(timeout, _end, args=(child,))
        timer.daemon = True
        timer.start()
        return found[0]

    # Accounts ---------------------------------------------------------------------------------

    def accounts(self) -> list[dict[str, str]]:
        """Each credential file's name and kind -- never its content."""
        found = []
        for path in sorted(self._auth.glob("*.json")) if self._auth.is_dir() else []:
            for prefix, kind in _PREFIXES.items():
                if path.name.startswith(prefix):
                    found.append({"name": path.stem, "kind": kind})
        return found

    def sign_out(self, name: str) -> None:
        """The account `name` forgotten; only a name `accounts()` lists."""
        if name not in {account["name"] for account in self.accounts()}:
            raise LookupError(f"no account {name}")
        (self._auth / f"{name}.json").unlink(missing_ok=True)

    def remove(self) -> None:
        """The program, its config and every account deleted, the child and a sign-in under
        way ended first."""
        self.stop()
        shutil.rmtree(self.root, ignore_errors=True)
