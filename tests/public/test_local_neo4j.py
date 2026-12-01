"""The app's own Neo4j, without Docker: fetched and checked, started on loopback asking for
the password kept beside its graph, known by its data folder, stopped with its server.
Nothing is downloaded or started: the archives are invented and every process is a fake."""
from __future__ import annotations

import io
import json
import os
import subprocess
import sys
import tarfile
import zipfile
from hashlib import sha256
from pathlib import Path
from typing import Any

import pytest

from graphme.adapters.storage import local_neo4j
from graphme.adapters.storage.local_neo4j import NEO4J_VERSION, Neo4jHome


@pytest.fixture(autouse=True)
def _no_real_signals(monkeypatch: pytest.MonkeyPatch) -> None:
    """Every child here is a fake with an invented pid: stopping one must signal nothing real,
    and nothing a test started is left for the interpreter's exit to stop."""
    monkeypatch.setattr(local_neo4j.os, "killpg", lambda pid, sig: None, raising=False)
    monkeypatch.setattr(local_neo4j.processes, "run",
                        lambda args, **k: subprocess.CompletedProcess(args, 0, "", ""))
    monkeypatch.setattr(local_neo4j, "_started", [])


def _tar(top: str, files: dict[str, bytes]) -> bytes:
    out = io.BytesIO()
    with tarfile.open(fileobj=out, mode="w:gz") as archive:
        for name, data in files.items():
            info = tarfile.TarInfo(f"{top}/{name}")
            info.size = len(data)
            archive.addfile(info, io.BytesIO(data))
    return out.getvalue()


def _zip(top: str, files: dict[str, bytes]) -> bytes:
    out = io.BytesIO()
    with zipfile.ZipFile(out, "w") as archive:
        for name, data in files.items():
            archive.writestr(f"{top}/{name}", data)
    return out.getvalue()


class _Publishers:
    """Neo4j's and Adoptium's servers, as invented archives and their checksums."""

    def __init__(self, platform: str, *, bad: str | None = None) -> None:
        pack = _zip if platform == "win32" else _tar
        self.neo4j = pack(f"neo4j-community-{NEO4J_VERSION}", {"bin/neo4j": b"#!/bin/sh"})
        self.jre = pack("jdk-21-jre", {"bin/java": b"java"})
        self.bad = bad
        self.fetched: list[str] = []

    def fetch(self, url: str, target: Path) -> None:
        self.fetched.append(url)
        target.write_bytes(self.neo4j if "neo4j" in url else self.jre)

    def read(self, url: str) -> bytes:
        if url.endswith(".sha256"):
            digest = sha256(b"other" if self.bad == "neo4j" else self.neo4j).hexdigest()
            return f"{digest}  neo4j.tar.gz\n".encode()
        digest = sha256(b"other" if self.bad == "jre" else self.jre).hexdigest()
        return json.dumps([{"binary": {"package": {
            "name": "jre.zip" if "windows" in url else "jre.tar.gz",
            "link": "https://example.invalid/jre", "checksum": digest}}}]).encode()


@pytest.mark.parametrize("platform", ["darwin", "win32", "linux"])
def test_neo4j_and_java_are_fetched_checked_and_unpacked_into_the_home(
    tmp_path: Path, platform: str
) -> None:
    sources = _Publishers(platform)
    home = local_neo4j.install(tmp_path, platform=platform, machine="x86_64",
                               fetch=sources.fetch, read=sources.read, say=lambda _: None)
    assert (home.neo4j / "bin" / "neo4j").read_bytes() == b"#!/bin/sh"
    assert (home.jre / "bin" / "java").is_file() and home.installed()
    assert any(f"-{'windows.zip' if platform == 'win32' else 'unix.tar.gz'}" in u
               for u in sources.fetched)
    local_neo4j.install(tmp_path, fetch=sources.fetch, read=sources.read, say=lambda _: None)
    assert len(sources.fetched) == 2  # there already: nothing fetched again


@pytest.mark.parametrize("bad", ["neo4j", "jre"])
def test_an_archive_that_does_not_match_its_checksum_installs_nothing(
    tmp_path: Path, bad: str
) -> None:
    sources = _Publishers("linux", bad=bad)
    with pytest.raises(RuntimeError, match="checksum"):
        local_neo4j.install(tmp_path, platform="linux", machine="x86_64",
                            fetch=sources.fetch, read=sources.read, say=lambda _: None)
    assert not Neo4jHome(tmp_path).installed() and not (tmp_path / "neo4j").exists()


def test_the_graph_is_kept_when_neo4j_is_replaced(tmp_path: Path) -> None:
    (tmp_path / "neo4j-data" / "db").mkdir(parents=True)
    (tmp_path / "neo4j-data" / "db" / "graph").write_text("kept")
    sources = _Publishers("linux")
    local_neo4j.install(tmp_path, platform="linux", machine="x86_64",
                        fetch=sources.fetch, read=sources.read, say=lambda _: None)
    assert (tmp_path / "neo4j-data" / "db" / "graph").read_text() == "kept"


def test_it_runs_on_loopback_with_no_password_and_nothing_else_open() -> None:
    said = local_neo4j.conf(Path(r"C:\Users\a\AppData\Local\Graph-Me-Maybe\neo4j-data"), 7688,
                            ("1g", "512m"))
    lines = dict(line.split("=", 1) for line in said.splitlines())
    assert lines["server.bolt.listen_address"] == "127.0.0.1:7688"
    assert lines["dbms.security.auth_enabled"] == "false"
    assert lines["server.http.enabled"] == "false" and lines["server.https.enabled"] == "false"
    assert lines["dbms.usage_report.enabled"] == "false"
    # Neo4j reads a backslash as an escape: Windows' folders are written with slashes.
    assert lines["server.directories.data"] == (
        "C:/Users/a/AppData/Local/Graph-Me-Maybe/neo4j-data/db")
    assert (lines["server.memory.heap.max_size"], lines["server.memory.pagecache.size"]) == (
        "1g", "512m")


class _Child:
    pid = 4242

    def __init__(self, ends: bool = False) -> None:
        self.ends = ends
        self.waited = False

    def poll(self) -> int | None:
        return 1 if self.ends else None

    def wait(self, timeout: float | None = None) -> int:
        self.waited = True
        return 0


@pytest.mark.parametrize("platform", ["darwin", "win32"])
def test_it_starts_as_a_child_with_no_window_and_its_own_settings(
    tmp_path: Path, platform: str
) -> None:
    started: list[tuple[list[str], dict[str, Any]]] = []

    def popen(args: list[str], **options: Any) -> _Child:
        started.append((args, options))
        return _Child()

    home = Neo4jHome(tmp_path)
    local_neo4j.start(home, home.data, 7688, ("1g", "512m"), popen=popen,  # type: ignore[arg-type]
                      platform=platform)
    (args, options), = started
    assert Path(args[0]).name == ("neo4j.bat" if platform == "win32" else "neo4j")
    assert args[1:] == ["console"]
    assert options["env"]["NEO4J_CONF"] == str(home.data / "conf")
    assert options["env"]["JAVA_HOME"] == str(home.java_home())
    if platform != "win32":
        assert options["start_new_session"] is True  # stopped as one group
    assert json.loads((home.data / "run" / "graphme.json").read_text()) == {
        "pid": 4242, "port": 7688}


def test_the_one_running_for_this_home_is_used_and_nothing_started(tmp_path: Path) -> None:
    home = Neo4jHome(tmp_path)
    (home.data / "run").mkdir(parents=True)
    (home.data / "run" / "graphme.json").write_text(json.dumps({"pid": 1, "port": 7690}))

    uri = local_neo4j.ensure_local_neo4j(
        tmp_path, ("1g", "512m"), is_ours=lambda data, port: port == 7690,
        starting=lambda *a, **k: pytest.fail("started though one runs"),
        secure=lambda port, secret: None)
    assert uri == "bolt://127.0.0.1:7690"


def test_one_answering_that_is_not_this_home_s_is_left_and_ours_started_elsewhere(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    # WSL's app, reached from Windows on loopback, answers too: its data folder is not ours.
    monkeypatch.setattr(local_neo4j, "_started", [])
    home = Neo4jHome(tmp_path)
    (home.data / "run").mkdir(parents=True)
    (home.data / "run" / "graphme.json").write_text(json.dumps({"pid": 1, "port": 7687}))
    began: list[int] = []

    def starting(home: Neo4jHome, data: Path, port: int, memory: Any, **_: Any) -> _Child:
        began.append(port)
        return _Child()

    uri = local_neo4j.ensure_local_neo4j(
        tmp_path, ("1g", "512m"), is_ours=lambda data, port: port == 7688,
        installing=lambda root: home, starting=starting,  # type: ignore[arg-type]
        free=lambda port: port != 7687, answers=lambda port: port == 7688,
        secure=lambda port, secret: None)
    # Started, given its password, and started again asking for it.
    assert began == [7688, 7688] and uri == "bolt://127.0.0.1:7688"


def test_not_installed_it_is_fetched_first(tmp_path: Path,
                                           monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(local_neo4j, "_started", [])
    fetched: list[Path] = []

    def installing(root: Path) -> Neo4jHome:
        fetched.append(root)
        return Neo4jHome(root)

    local_neo4j.ensure_local_neo4j(
        tmp_path, ("1g", "512m"), installing=installing, is_ours=lambda d, p: True,
        starting=lambda *a, **k: _Child(), free=lambda p: True,  # type: ignore[arg-type,return-value]
        answers=lambda p: True,
        secure=lambda port, secret: None)
    assert fetched == [tmp_path]


def test_one_that_dies_on_start_says_what_it_wrote(tmp_path: Path,
                                                   monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(local_neo4j, "_started", [])
    home = Neo4jHome(tmp_path)
    (home.data / "logs").mkdir(parents=True)
    (home.data / "logs" / "console.log").write_text("Unsupported Java version")
    with pytest.raises(RuntimeError, match="Unsupported Java version"):
        local_neo4j.ensure_local_neo4j(
            tmp_path, ("1g", "512m"), installing=lambda root: home, is_ours=lambda d, p: False,
            starting=lambda *a, **k: _Child(ends=True), free=lambda p: True,  # type: ignore[arg-type,return-value]
            answers=lambda p: False, sleep=lambda s: None,
        secure=lambda port, secret: None)


@pytest.mark.parametrize("platform", ["win32", "darwin"])
def test_stopped_it_takes_the_server_its_launcher_started(
    monkeypatch: pytest.MonkeyPatch, platform: str
) -> None:
    ran: list[list[str]] = []
    signalled: list[tuple[int, int]] = []
    monkeypatch.setattr(local_neo4j.processes, "run", lambda args, **k: ran.append(args) or
                        subprocess.CompletedProcess(args, 0, "", ""))
    monkeypatch.setattr(local_neo4j.os, "killpg", lambda pid, sig: signalled.append((pid, sig)),
                        raising=False)
    child = _Child()
    local_neo4j.stop(child, platform=platform)  # type: ignore[arg-type]
    if platform == "win32":
        assert ran == [["taskkill", "/PID", "4242", "/T", "/F"]]
    else:
        assert signalled == [(4242, local_neo4j.signal.SIGTERM)]
    assert child.waited


@pytest.mark.parametrize("platform", ["win32", "darwin"])
def test_one_ended_already_is_not_stopped_by_its_number(
    monkeypatch: pytest.MonkeyPatch, platform: str
) -> None:
    # The system gives an ended process's number to the next one: `taskkill /PID … /T` on it
    # would end whatever took the number -- another workspace's Neo4j among them.
    ran: list[list[str]] = []
    signalled: list[tuple[int, int]] = []
    monkeypatch.setattr(local_neo4j.processes, "run", lambda args, **k: ran.append(args) or
                        subprocess.CompletedProcess(args, 0, "", ""))
    monkeypatch.setattr(local_neo4j.os, "killpg", lambda pid, sig: signalled.append((pid, sig)),
                        raising=False)

    local_neo4j.stop(_Child(ends=True), platform=platform)  # type: ignore[arg-type]

    assert ran == [] and signalled == []


def test_a_graph_whose_neo4j_ended_of_itself_is_said_to_have_and_forgotten(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    home, other = Neo4jHome(tmp_path), Neo4jHome(tmp_path, tmp_path / "workspaces" / "w1")
    ended, running = _Child(ends=True), _Child()
    monkeypatch.setattr(local_neo4j, "_started", [(home, running), (other, ended)])

    assert not local_neo4j.ended(tmp_path)
    assert local_neo4j.ended(tmp_path / "workspaces" / "w1")
    assert local_neo4j._started == [(home, running)]  # never stopped by its number later


def test_what_this_process_started_is_stopped_and_forgotten(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    stopped: list[object] = []
    home = Neo4jHome(tmp_path)
    (home.data / "run").mkdir(parents=True)
    (home.data / "run" / "graphme.json").write_text("{}")
    child = _Child()
    monkeypatch.setattr(local_neo4j, "_started", [(home, child)])
    monkeypatch.setattr(local_neo4j, "stop", stopped.append)
    local_neo4j.stop_started()
    assert stopped == [child] and not (home.data / "run" / "graphme.json").exists()
    local_neo4j.stop_started()
    assert stopped == [child]


def test_the_installer_s_fetch_never_fails_over_the_console_s_code_page(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    # English Windows' console is cp1252: a Korean progress line failed the whole download.
    import io as _io
    import sys as _sys

    from graphme import neo4j_install

    console = _io.TextIOWrapper(_io.BytesIO(), encoding="cp1252")
    monkeypatch.setattr(_sys, "stdout", console)
    monkeypatch.setattr(neo4j_install, "__name__", "graphme.neo4j_install")
    said: list[str] = []
    monkeypatch.setattr(local_neo4j, "install",
                        lambda root, say: said.append("ok") or say("그래프 · 준비"))
    assert neo4j_install.main([str(tmp_path)]) == 0 and said == ["ok"]


def test_once_it_has_a_password_it_starts_asking_for_it() -> None:
    # Bolt takes WebSocket connections too: with no password, any page open in a browser on
    # this machine could read or wipe the graph through ws://127.0.0.1.
    said = local_neo4j.conf(Path("/h/neo4j-data"), 7688, ("1g", "512m"), auth=True)
    assert dict(line.split("=", 1) for line in said.splitlines())[
        "dbms.security.auth_enabled"] == "true"


def test_the_first_start_sets_a_password_kept_only_for_this_user_and_starts_again_asking(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(local_neo4j, "_started", [])
    home = Neo4jHome(tmp_path)
    began: list[bool] = []
    secured: list[tuple[int, str]] = []
    monkeypatch.setattr(local_neo4j, "stop", lambda child, **k: None)

    def starting(home: Neo4jHome, data: Path, port: int, memory: Any, *,
                 auth: bool = False) -> _Child:
        began.append(auth)
        return _Child()

    uri = local_neo4j.ensure_local_neo4j(
        tmp_path, ("1g", "512m"), installing=lambda root: home, is_ours=lambda d, p: True,
        starting=starting, free=lambda p: True, answers=lambda p: True,  # type: ignore[arg-type]
        secure=lambda port, password: secured.append((port, password)))

    assert uri == "bolt://127.0.0.1:7687"
    assert began == [False, True]  # set once, then asked for from then on
    (port, password), = secured
    assert local_neo4j.password(tmp_path) == password and len(password) >= 24
    # Windows has no mode bits for it: the folder's own rights keep it the owner's.
    assert sys.platform == "win32" or (home.data / "password").stat().st_mode & 0o077 == 0


def test_one_already_running_with_no_password_is_given_one_and_left_running(
    tmp_path: Path,
) -> None:
    home = Neo4jHome(tmp_path)
    (home.data / "run").mkdir(parents=True)
    (home.data / "run" / "graphme.json").write_text(json.dumps({"pid": 1, "port": 7690}))
    secured: list[int] = []

    local_neo4j.ensure_local_neo4j(
        tmp_path, ("1g", "512m"), is_ours=lambda data, port: True,
        starting=lambda *a, **k: pytest.fail("started though one runs"),
        secure=lambda port, password: secured.append(port))

    assert secured == [7690] and local_neo4j.password(tmp_path) is not None


def test_a_workspace_s_graph_runs_from_the_home_s_neo4j_over_its_own_folder_and_password(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(local_neo4j, "_started", [])
    monkeypatch.setattr(local_neo4j, "stop", lambda child, **k: None)
    graph = tmp_path / "workspaces" / "w1"
    over: list[Path] = []

    def starting(home: Neo4jHome, data: Path, port: int, memory: Any, *,
                 auth: bool = False) -> _Child:
        over.append(data)
        assert home.neo4j == tmp_path / "neo4j"  # one install for every workspace
        return _Child()

    local_neo4j.ensure_local_neo4j(
        tmp_path, ("1g", "512m"), graph=graph, installing=lambda root: Neo4jHome(root),
        is_ours=lambda d, p: True, starting=starting,  # type: ignore[arg-type]
        free=lambda p: True, answers=lambda p: True, secure=lambda port, password: None)

    assert set(over) == {graph / "neo4j-data"}
    assert local_neo4j.password(graph) is not None  # its own, beside its graph
    assert local_neo4j.password(tmp_path) is None  # the home's graph untouched


def test_one_workspace_s_graph_is_stopped_and_the_others_left_running(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    stopped: list[object] = []
    home, other = Neo4jHome(tmp_path), Neo4jHome(tmp_path, tmp_path / "workspaces" / "w1")
    mine, theirs = _Child(), _Child()
    monkeypatch.setattr(local_neo4j, "_started", [(home, theirs), (other, mine)])
    monkeypatch.setattr(local_neo4j, "stop", stopped.append)

    local_neo4j.stop_graph(tmp_path / "workspaces" / "w1")

    assert stopped == [mine] and local_neo4j._started == [(home, theirs)]


@pytest.mark.skipif(sys.platform == "win32", reason="process groups are POSIX's")
def test_a_neo4j_whose_starter_is_killed_is_stopped_too(tmp_path: Path) -> None:
    # A test run timed out, an app killed: atexit never ran, and its Neo4j -- in a session of its
    # own -- ran on with nobody to stop it, twenty at once under pytest's folders.
    import os
    import signal
    import time

    neo4j = subprocess.Popen(["sleep", "300"], start_new_session=True)  # stands for the server
    starter = subprocess.Popen([sys.executable, "-c", (
        "import sys, time\n"
        "from graphme.adapters.storage import local_neo4j\n"
        f"local_neo4j.watch({neo4j.pid})\n"
        "print('watching', flush=True)\n"
        "time.sleep(300)\n")], stdout=subprocess.PIPE, text=True)
    try:
        assert starter.stdout is not None and starter.stdout.readline().strip() == "watching"
        os.kill(starter.pid, signal.SIGKILL)  # no atexit, no handler
        starter.wait()

        for _ in range(100):
            if neo4j.poll() is not None:
                break
            time.sleep(0.1)
        assert neo4j.poll() is not None  # stopped by the watcher
    finally:
        for process in (neo4j, starter):
            if process.poll() is None:
                process.kill()


@pytest.mark.skipif(sys.platform == "win32", reason="signal masks are POSIX's")
def test_a_neo4j_started_by_an_app_that_blocks_its_ending_signals_still_takes_them(
    tmp_path: Path,
) -> None:
    # The app blocks SIGTERM and SIGHUP everywhere but the thread that waits for them, and a
    # child inherits its parent's mask: its Neo4j took no SIGTERM, and ran until SIGKILL.
    import signal
    import time

    script = tmp_path / "neo4j" / "bin" / "neo4j"
    script.parent.mkdir(parents=True)
    script.write_text("#!/bin/sh\nexec sleep 300\n")  # stands for the server
    script.chmod(0o755)
    home = Neo4jHome(tmp_path)
    previous = signal.pthread_sigmask(signal.SIG_BLOCK, {signal.SIGTERM, signal.SIGHUP})
    try:
        child = local_neo4j.start(home, home.data, 7699, ("1g", "512m"),
                                  popen=lambda args, **o: subprocess.Popen(args, **o))
    finally:
        signal.pthread_sigmask(signal.SIG_SETMASK, previous)
    try:
        time.sleep(0.3)
        os.kill(-child.pid, signal.SIGTERM)  # the group, as `stop` signals it
        for _ in range(50):
            if child.poll() is not None:
                break
            time.sleep(0.1)
        assert child.poll() is not None  # ended by SIGTERM, as a stop sends
    finally:
        if child.poll() is None:
            child.kill()


def test_a_port_another_home_took_in_the_same_moment_is_given_up_for_the_next(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Two homes starting at once both found 7687 free; the other's Neo4j bound it first, ours
    could not, and the other's answered on the port -- signed in to with our password, it
    refused. What answers is checked to be this home's; if it is not, the next port is tried."""
    monkeypatch.setattr(local_neo4j, "_started", [])
    home = Neo4jHome(tmp_path)
    began: list[int] = []

    def starting(home: Neo4jHome, data: Path, port: int, memory: Any, **_: Any) -> _Child:
        began.append(port)
        return _Child()

    uri = local_neo4j.ensure_local_neo4j(
        tmp_path, ("1g", "512m"), installing=lambda root: home, starting=starting,  # type: ignore[arg-type]
        is_ours=lambda data, port: port == 7688, free=lambda port: True,
        answers=lambda port: True, secure=lambda port, secret: None)

    assert began[0] == 7687 and set(began[1:]) == {7688} and uri == "bolt://127.0.0.1:7688"


def test_no_port_of_its_own_after_every_try_is_an_error_and_no_password_is_sent(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """If every port tried answers with another home's Neo4j, none of them is this home's: it
    stops and says so, and never sends a password change to a server that is not its own."""
    monkeypatch.setattr(local_neo4j, "_started", [])
    home = Neo4jHome(tmp_path)
    sent: list[int] = []

    with pytest.raises(RuntimeError, match="port"):
        local_neo4j.ensure_local_neo4j(
            tmp_path, ("1g", "512m"), installing=lambda root: home,
            starting=lambda *a, **k: _Child(),  # type: ignore[arg-type]
            is_ours=lambda data, port: False, free=lambda port: True,
            answers=lambda port: True, secure=lambda port, secret: sent.append(port))

    assert sent == [] and local_neo4j._started == []


def test_a_port_taken_while_the_first_password_is_set_is_given_up_for_the_next(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """The first start runs without a password, sets one, stops and starts again asking for
    it. Stopping takes seconds, and the port it held can be taken meanwhile: the start asking
    for the password then cannot bind it. It is started on the next free port instead."""
    monkeypatch.setattr(local_neo4j, "_started", [])
    monkeypatch.setattr(local_neo4j, "stop", lambda child, **k: None)
    home = Neo4jHome(tmp_path)
    began: list[tuple[int, bool]] = []

    class _Dead(_Child):
        def poll(self) -> int:  # type: ignore[override]
            return 1

    def starting(home: Neo4jHome, data: Path, port: int, memory: Any, *,
                 auth: bool = False) -> _Child:
        began.append((port, auth))
        return _Dead() if (port, auth) == (7687, True) else _Child()

    uri = local_neo4j.ensure_local_neo4j(
        tmp_path, ("1g", "512m"), installing=lambda root: home, is_ours=lambda d, p: True,
        starting=starting, free=lambda p: True,  # type: ignore[arg-type]
        answers=lambda p: (7687, True) not in began or p != 7687,
        secure=lambda port, password: None)

    assert began[0] == (7687, False) and began[-1][1] is True
    assert uri == f"bolt://127.0.0.1:{began[-1][0]}" and began[-1][0] != 7687
