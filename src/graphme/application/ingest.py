from __future__ import annotations

import errno
import logging
import os
import stat
import threading
import time
from collections.abc import Callable
from concurrent.futures import FIRST_COMPLETED, Future, ThreadPoolExecutor
from concurrent.futures import wait as first_answered
from pathlib import Path
from time import sleep

from graphme.domain.enums import DocumentFormat

SUFFIX_FORMATS = {
    ".xlsx": DocumentFormat.XLSX,
    ".pptx": DocumentFormat.PPTX,
    ".docx": DocumentFormat.DOCX,
    ".pdf": DocumentFormat.PDF,
    ".eml": DocumentFormat.EML,
    # Hangul documents are read as the PDF they print to (`adapters/rendering/hwp_print.py`).
    ".hwp": DocumentFormat.PDF,
    ".hwpx": DocumentFormat.PDF,
}
"""The files read here, by extension."""


def format_of(source: Path) -> DocumentFormat:
    """The format a file is read as, by its extension."""
    fmt = SUFFIX_FORMATS.get(source.suffix.lower())
    if fmt is None:
        raise ValueError(f"unsupported document format: {source.suffix!r}")
    return fmt


RETRY_DELAYS = (10.0, 30.0)
"""The waits before a folder that timed out listing is asked again. A cloud drive's folder (Box
Drive, Google Drive for desktop) is listed by asking the cloud, and Box answers "too many
requests" (429) or "unavailable" (503) for a while when thousands are asked: the drive waits
and asks again, and the system gives up on the listing (ETIMEDOUT) before it answers."""
REST_SECONDS = 60.0
"""How long the walk rests before the folders that ran out of tries are asked once more."""
PACE_SECONDS = 1.0
"""Once the source has timed out, the wait before each folder is listed: asking more slowly
is what lets a throttled drive answer. A source that answers is never waited for."""
RECOVER_AFTER = 20
"""Folders listed in a row without a time-out before a slowed walk lists side by side again."""
SAID_EVERY = 30.0
"""How often, in seconds, a walk says in the log how its listing goes."""
CACHED = 0.1
"""A listing answered faster than this, in seconds, came from what the drive already keeps."""

_log = logging.getLogger(__name__)


class _Pace:
    """How fast a source is asked, and what its listings cost, said in the log as it goes: one
    time-out slows the walk to a folder at a time, `RECOVER_AFTER` answers in a row bring the
    side-by-side listing back."""

    def __init__(self, root: Path) -> None:
        self.root = root
        self.strained = False
        self.answered_in_a_row = 0
        self.lock = threading.Lock()
        self.started = self.said = time.monotonic()
        self.listed = self.cached = self.timeouts = 0
        self.waited = 0.0
        self.slowest = (0.0, "")

    def timed_out(self, folder: Path, wait: float | None) -> None:
        with self.lock:
            self.timeouts += 1
            self.answered_in_a_row = 0
            turned = not self.strained
            self.strained = True
        _log.warning("listing %s timed out%s", self._name(folder),
                     f"; asked again in {wait:.0f} s" if wait is not None else "; passed over")
        if turned:
            _log.warning("the drive is slow to answer: one folder at a time from now on")

    def answered(self, folder: Path, seconds: float) -> None:
        with self.lock:
            self.listed += 1
            if seconds < CACHED:
                self.cached += 1
            else:
                self.waited += seconds
                if seconds > self.slowest[0]:
                    self.slowest = (seconds, self._name(folder))
            back = False
            if self.strained:
                self.answered_in_a_row += 1
                if self.answered_in_a_row >= RECOVER_AFTER:
                    self.strained, back = False, True
            due = time.monotonic() - self.said >= SAID_EVERY
            if due:
                self.said = time.monotonic()
        if back:
            _log.info("the drive answers again: folders listed side by side again")
        if due:
            self.say()

    def say(self) -> None:
        with self.lock:
            asked = self.listed - self.cached
            _log.info(
                "walk of %s: %d folders listed in %.0f s -- %d kept by the drive, %d asked of it "
                "(%.1f s each on average, slowest %.1f s: %s), %d timed out; %s",
                self.root.name, self.listed, time.monotonic() - self.started, self.cached, asked,
                self.waited / asked if asked else 0.0, self.slowest[0], self.slowest[1] or "-",
                self.timeouts, "one at a time" if self.strained else f"{LISTERS} at a time")

    def _name(self, folder: Path) -> str:
        try:
            return str(folder.relative_to(self.root.parent))
        except ValueError:
            return folder.name


LISTERS = 8
"""How many folders are listed at once. A cloud drive's listing is a wait on the cloud, not work
here, so siblings are asked side by side; once the source has timed out, one at a time."""
INSTALLED_CODE = frozenset({"node_modules", "__pycache__", "site-packages", "bower_components"})
"""Folders a package manager or an interpreter fills: installed code, never a document of the
user's, and often thousands of folders, each a listing asked of a cloud drive."""


def documents_in(
    folder: Path, *, skipped: list[Path] | None = None,
    on_found: Callable[[int], None] | None = None,
    on_document: Callable[[Path], None] | None = None,
    stopped: Callable[[], bool] | None = None,
) -> list[Path]:
    """Every document under a folder that can be read, in a stable order.

    A folder is how a corpus arrives: everything in it, subfolders too. What is not one of
    the formats read here is passed over, and so is what is not the user's -- a lock file
    Office keeps beside an open document ("~$..."), anything hidden, installed code
    (`INSTALLED_CODE`). Up to `LISTERS` folders are listed at once. A subfolder that cannot be
    listed is asked again after `RETRY_DELAYS`, and once more after the rest is listed; one
    that still cannot is passed over into `skipped` when one is given, and raised when not.
    `on_found` hears how many have been found so far and `on_document` each one, as it is
    found; once `stopped` says so, no further folder is listed.
    """
    found: list[Path] = []
    finding = threading.Lock()
    pace = _Pace(folder)
    halted = stopped or (lambda: False)

    def listed(here: Path) -> list[os.DirEntry[str]]:
        if pace.strained:
            sleep(PACE_SECONDS)
        return _listed(here, pace)

    def take(entries: list[os.DirEntry[str]], waiting: list[Path]) -> None:
        for entry in entries:
            if hidden(entry):
                continue
            try:
                if entry.is_dir(follow_symlinks=False):
                    if entry.name not in INSTALLED_CODE:
                        waiting.append(Path(entry.path))
                elif entry.is_file() and Path(entry.name).suffix.lower() in SUFFIX_FORMATS:
                    path = Path(entry.path)
                    with finding:
                        found.append(path)
                        count = len(found)
                    if on_found is not None:
                        on_found(count)
                    if on_document is not None:
                        on_document(path)
            except OSError:
                continue  # gone, or not this user's to read

    def walk(waiting: list[Path], late: list[Path] | None) -> None:
        with ThreadPoolExecutor(LISTERS) as pool:
            asked: dict[Future[list[os.DirEntry[str]]], Path] = {}
            while (waiting or asked) and not halted():
                while waiting and len(asked) < (1 if pace.strained else LISTERS):
                    here = waiting.pop()
                    asked[pool.submit(listed, here)] = here
                done, _ = first_answered(asked, return_when=FIRST_COMPLETED)
                for answer in done:
                    here = asked.pop(answer)
                    try:
                        entries = answer.result()
                    except OSError as error:
                        if late is not None and error.errno == errno.ETIMEDOUT:
                            late.append(here)  # asked again once the rest is listed
                        elif skipped is None:
                            raise
                        else:
                            skipped.append(here)
                        continue
                    take(entries, waiting)

    late: list[Path] = []
    walk([folder], late)
    if late and not halted():
        _log.warning("%d folders timed out every try: asked once more in %.0f s", len(late),
                     REST_SECONDS)
        sleep(REST_SECONDS)
        walk(late, None)
    pace.say()
    return sorted(found, key=lambda p: p.parts)  # Windows' paths compare ignoring case


NOT_THE_USERS = stat.FILE_ATTRIBUTE_HIDDEN | stat.FILE_ATTRIBUTE_SYSTEM


def hidden(entry: os.DirEntry[str] | Path) -> bool:
    """Not the user's to read: a dot file, an Office lock file ("~$..."), Finder's folder icon
    ("Icon\\r"), what Windows marks hidden or system ($RECYCLE.BIN, System Volume Information)
    or what a Mac flags hidden."""
    if entry.name.startswith((".", "~$")) or entry.name == "Icon\r":
        return True
    try:
        found = entry.stat(follow_symlinks=False)
    except OSError:
        return False
    return bool(getattr(found, "st_file_attributes", 0) & NOT_THE_USERS
                or getattr(found, "st_flags", 0) & stat.UF_HIDDEN)


def _listed(folder: Path, pace: _Pace) -> list[os.DirEntry[str]]:
    for wait in (*RETRY_DELAYS, None):
        began = time.monotonic()
        try:
            with os.scandir(folder) as entries:
                listing = list(entries)
        except OSError as error:
            if error.errno != errno.ETIMEDOUT:
                raise
            pace.timed_out(folder, wait)
            if wait is None:
                raise
            sleep(wait)
            continue
        pace.answered(folder, time.monotonic() - began)
        return listing
    return []


def documents_at(
    path: Path, *, skipped: list[Path] | None = None,
    on_found: Callable[[int], None] | None = None,
    on_document: Callable[[Path], None] | None = None,
    stopped: Callable[[], bool] | None = None,
) -> list[Path]:
    """What a path holds to be read: a folder's documents (`documents_in`), or one file --
    refused here, before anything is read, if it is not a format read here."""
    if path.is_dir():
        return documents_in(path, skipped=skipped, on_found=on_found, on_document=on_document,
                            stopped=stopped)
    if not path.is_file():
        raise FileNotFoundError(path)
    format_of(path)
    if on_found is not None:
        on_found(1)
    if on_document is not None:
        on_document(path)
    return [path]
