"""The small window the right-click "Ask" opens (`graphme ask-window`): a conversation about the
files picked, kept above other windows. It is a process of its own, as the app's window is
(`agent.py`), on the agent -- started first when none runs.

The window's address names the conversation only (`/mini/<id>`); the picked paths reach its page
through the window itself (`MiniApi.paths`), so a path is never put in an address. The page
builds the files no graph holds, showing how far, and offers those another workspace holds to
be asked there (`useScopeDrop`)."""
from __future__ import annotations

import json
import os
import re
import sys
import time
import uuid
from collections.abc import Callable
from pathlib import Path
from typing import Any

import httpx

from graphme import agent, agent_file, processes, window_chrome
from graphme.agent_file import pid_alive, read_server_file
from graphme.files import read_text, write_atomic

PLACE = "mini-window.json"
"""Where the window was last left and how see-through, in the app home: the page's storage is no
place for it."""
SIZE = {"width": 420, "height": 560}
MIN_SIZE = (320, 400)
OPACITY = (0.4, 1.0)
"""How see-through the window may be: never so far it cannot be found again."""
_THREAD_ID = re.compile(r"[0-9A-Za-z_-]+")


STARTING_WAIT = 180.0
"""How long a graph still starting (503 with Retry-After) is waited for: the app opened by the
right-click starts its Neo4j first."""


def _posted(client: httpx.Client, path: str, body: dict[str, Any]) -> Any:
    until = time.monotonic() + STARTING_WAIT
    while True:
        answer = client.post(path, json=body)
        again = answer.headers.get("Retry-After")
        if answer.status_code != 503 or again is None or time.monotonic() > until:
            return answer.raise_for_status().json()
        time.sleep(float(again))


def asked(client: httpx.Client, paths: list[str]) -> str:
    """The conversation begun about `paths`; its id. It asks the workspace holding most of the
    files -- a mail workspace too, which is only read -- else the one a missing file may be
    built into (never a mail workspace), else the open one; about the documents found, or
    about none until the page has built the rest."""
    scope = _posted(client, "/v1/scope", {"paths": paths})
    body: dict[str, Any] = {"scope": scope["document_ids"]}
    if where := scope.get("workspace") or scope.get("build_into"):
        body["workspace"] = where
    return str(_posted(client, "/v1/threads", body)["id"])


def _kept(home: Path) -> dict[str, Any]:
    try:
        kept = json.loads(read_text(home / PLACE))
    except (OSError, ValueError):
        return {}
    return kept if isinstance(kept, dict) else {}


def _keep(home: Path, **changed: Any) -> None:
    write_atomic(home / PLACE, json.dumps({**_kept(home), **changed}))


PENDING = "ask-pending"
LOCK = "ask-collector.lock"
_STALE = 30.0
"""Seconds after which a collector's lock is taken to be left by a process that died."""
_GATHERING = 10.0
"""The longest a collector waits for picked files still arriving."""


def collect(home: Path, path: str, *, window: float = 0.7) -> list[str] | None:
    """Windows starts the right-click verb once per picked file. Each process leaves its path in
    `ask-pending/`, and the first to take the lock waits until `window` seconds pass with no new
    path and returns every path left (its own too); the others return None -- theirs is handed
    over. A path is claimed by deleting its file, so none is opened twice or lost."""
    pending = home / PENDING
    pending.mkdir(parents=True, exist_ok=True)
    mine = pending / f"{os.getpid()}-{uuid.uuid4().hex}"
    mine.write_text(path, encoding="utf-8")
    lock = home / LOCK
    for _ in range(2):
        try:
            os.close(os.open(lock, os.O_CREAT | os.O_EXCL | os.O_WRONLY))
            break
        except FileExistsError:
            try:
                if time.time() - lock.stat().st_mtime < _STALE:
                    return None
                lock.unlink()
            except FileNotFoundError:
                pass
    else:
        return None
    # Many files, or a slow machine, start their processes over more than one window: wait
    # until a window passes with no new path, never past `_GATHERING` (well under `_STALE`).
    seen, until = -1, time.monotonic() + _GATHERING
    while (count := len(os.listdir(pending))) != seen and time.monotonic() < until:
        seen = count
        time.sleep(window)
    lock.unlink(missing_ok=True)  # before reading: a late file is seen, or its owner leads
    claimed: list[str] = []
    for file in sorted(pending.iterdir()):
        try:
            text = file.read_text(encoding="utf-8")
            file.unlink()
        except OSError:  # claimed by another collector
            continue
        claimed.append(text)
    return claimed or None


def clamped(value: float) -> float:
    return min(max(float(value), OPACITY[0]), OPACITY[1])


def kept_opacity(home: Path) -> float:
    try:
        return clamped(_kept(home).get("opacity", OPACITY[1]))
    except (TypeError, ValueError):
        return OPACITY[1]


def _on_main(native: Any, work: Callable[[], None]) -> None:
    """`work` on the window's own thread, where its backend lets it be changed."""
    if sys.platform == "darwin":
        from PyObjCTools import AppHelper  # type: ignore[import-not-found,unused-ignore]

        AppHelper.callAfter(work)
    elif sys.platform == "win32":  # pragma: no cover -- Windows only
        from System import Action  # type: ignore[import-not-found,unused-ignore]

        native.Invoke(Action(work))
    else:
        work()


def apply_opacity(native: Any, value: float, *,
                  on_main: Callable[[Any, Callable[[], None]], None] = _on_main) -> None:
    """The whole window `value` opaque: the NSWindow's alpha on macOS, the form's opacity on
    Windows; any other backend has none, and is left as it is."""
    if hasattr(native, "setAlphaValue_"):
        on_main(native, lambda: native.setAlphaValue_(value))
    elif hasattr(native, "Opacity"):
        on_main(native, lambda: setattr(native, "Opacity", value))


def restore_opacity(home: Path, native: Any, *,
                    on_main: Callable[[Any, Callable[[], None]], None] = _on_main) -> None:
    if (value := kept_opacity(home)) < OPACITY[1]:
        apply_opacity(native, value, on_main=on_main)


def place(home: Path) -> dict[str, int]:
    """Where the window opens: where it was left, else its size alone (the system places it)."""
    kept = _kept(home)
    try:
        return {name: int(kept[name]) for name in ("x", "y", "width", "height")}
    except (KeyError, TypeError, ValueError):
        return dict(SIZE)


def placed(home: Path, screens: list[Any]) -> dict[str, int]:
    """`place`, its position dropped when it is on none of `screens` (a screen since
    unplugged) or the screens are not known: the system places the window then."""
    at = place(home)
    if "x" in at and not any(s.x <= at["x"] < s.x + s.width and s.y <= at["y"] < s.y + s.height
                             for s in screens):
        return {"width": at["width"], "height": at["height"]}
    return at


def keep_place(home: Path, window: Any) -> None:
    _keep(home, **{name: int(getattr(window, name)) for name in ("x", "y", "width", "height")})


def open_main(home: Path, thread_id: str, *,
              front: Callable[[int], bool] = agent.front,
              start: Callable[[Path], None] = agent._open_app) -> None:
    """Conversation `thread_id` in the app's window: the open one sent there and brought
    forward, else one opened at it."""
    if not _THREAD_ID.fullmatch(thread_id):
        return
    agent.ask_goto(home, f"/c/{thread_id}")
    said = read_server_file(home)
    if said and said.window_pid and pid_alive(said.window_pid) and front(said.window_pid):
        return
    start(home)


class MiniApi(window_chrome.ChromeApi):
    """What the window lets its own page ask of it (pywebview's `js_api`): its title bar's
    buttons, as the app window's page has them, and its own. The pin is the window's own: no
    other process, nor the server, knows of this window."""

    def __init__(self, home: Path, paths: list[str], *,
                 on_main: Callable[[Any, Callable[[], None]], None] = _on_main) -> None:
        super().__init__()
        self._home, self._paths, self._on_main = home, paths, on_main

    def paths(self) -> list[str]:
        """The files and folders picked."""
        return list(self._paths)

    def pin(self, on: bool) -> None:
        """The window kept above the others, or not -- on the window's own thread: set from the
        page's, a frameless window's procedure (`window_chrome`) waits on the GIL this thread
        holds, and the window stops."""
        window = self._window
        self._on_main(window.native, lambda: setattr(window, "on_top", bool(on)))

    def set_opacity(self, value: float) -> None:
        """The whole window this opaque, within `OPACITY`; kept for the next time it opens."""
        value = clamped(value)
        apply_opacity(self._window.native, value, on_main=self._on_main)
        _keep(self._home, opacity=value)

    def opacity(self) -> float:
        """How opaque the window is now, for the page's slider."""
        return kept_opacity(self._home)

    def open_main(self, thread_id: str) -> None:
        open_main(self._home, thread_id)


def show_mini(url: str, home: Path, paths: list[str]) -> bool:
    """`url` in the small window until it is closed; False when there is no webview here."""
    try:
        import webview  # type: ignore[import-not-found,unused-ignore]  # not on Linux
    except ImportError:
        return False
    page = MiniApi(home, paths)
    try:
        screens = list(webview.screens)
    except Exception:  # noqa: BLE001 -- not known: the system places the window
        screens = []
    at = placed(home, screens)
    # As the app window: on Windows the page's header is the title bar (`window_chrome`).
    frameless = window_chrome.wanted()
    if frameless:
        window_chrome.install(page)
    window = webview.create_window("Graph-Me-Maybe", url, width=at["width"], height=at["height"],
                                   x=at.get("x"), y=at.get("y"), min_size=MIN_SIZE,
                                   resizable=True, on_top=True, text_select=True, js_api=page,
                                   frameless=frameless, easy_drag=False)
    if window is None:
        return False
    page.attach(window)
    window.events.shown += lambda: restore_opacity(home, window.native)
    window.events.closing += lambda: keep_place(home, window)
    # The app window's storage: the same theme and language.
    webview.start(private_mode=False, storage_path=str(home / "webview"))
    return True


def command(home: Path, thread: str | None = None, server: str | None = None) -> list[str]:
    """What opens the small window from another process (the menu bar icon, the app's page): a
    new conversation in the open workspace, or `thread`; on `server` when the server itself
    asks, which may run with no agent beside it."""
    return [agent._python(), "-m", "graphme.cli", "ask-window", "--home", str(home),
            *(["--thread", thread] if thread else []), *(["--server", server] if server else [])]


def main(paths: list[str], home: Path, *, thread: str | None = None, server: str | None = None,
         connect: Callable[[Path], httpx.Client] = agent_file.connect,
         show: Callable[[str, Path, list[str]], bool] = show_mini,
         browse: Callable[[str], None] = processes.open_in_browser) -> None:
    """The small window on a conversation about `paths`; on `thread` when one is named; on a new
    conversation in the open workspace when neither is."""
    if thread is not None and not _THREAD_ID.fullmatch(thread):
        raise ValueError(f"not a conversation: {thread!r}")
    whole = [str(Path(p).expanduser().resolve()) for p in paths]
    if server and thread:  # the server named the conversation and itself: nothing to ask
        url = f"{server.rstrip('/')}/mini/{thread}"
        if not show(url, home, whole):
            browse(url)
        return
    with connect(home) as client:
        if thread is None:
            thread = (asked(client, whole) if whole
                      else str(_posted(client, "/v1/threads", {"scope": None})["id"]))
        url = f"{str(client.base_url).rstrip('/')}/mini/{thread}"
    if not show(url, home, whole):
        browse(url)  # no webview here (Linux): the browser

