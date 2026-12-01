"""What the server keeps of each reading, build and export, the states they pass through, and
what it says when one fails. `state.Demo` runs them."""
from __future__ import annotations

import sys
import threading
import time
import traceback
from collections.abc import Iterable
from concurrent.futures import Future
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

from graphme.adapters.rendering.browser_office import RenderedPage
from graphme.adapters.storage.assets import LocalAssetStore
from graphme.application.corpus_build import (
    BuildStep,
)
from graphme.application.progress import Progress
from graphme.domain.enums import DocumentFormat
from graphme.domain.models import ExtractedDocument

Placed = dict[str, tuple[int, tuple[int, int, int, int]]]
"""Where each node is drawn: its page and its pixel box there (`placed_units`)."""


@dataclass(frozen=True)
class Kept:
    """A document as the graph space holds it, with where its build drew each node."""

    records: dict[str, Any]
    page_of: dict[str, int]
    boxes: dict[str, tuple[int, list[int]]]
    crops: dict[str, str]


class GraphStarting(RuntimeError):
    """The graph DB is being fetched or started and is not up yet: ask again shortly."""


class Busy(Exception):
    """Refused because the work it would disturb is under way: a build, an export, a
    reading. Said as 409."""


class Undrawn(Exception):
    """A document's pages could not be drawn again. Said as 503: the file is there, the
    renderer is what failed."""


IN_LOG = "(details in the server log)"
GONE = "this document's source file cannot be found"
STARTING = "the graph DB is starting -- this carries on by itself once it is ready."
UNREAD = f"could not be read -- the file may be damaged or hold nothing readable {IN_LOG}"
PAGE_UNREAD = f"this page could not be read {IN_LOG}"
ENDPOINT_REFUSED = ("the model server turned the request down ({status}) -- check the key and "
                    "the model in Manage › Keys and model")
ENDPOINT_REFUSING = frozenset({401, 403, 404})
"""A refused key, a key without access, a model not there: every file would fail the same."""
UNDRAWN = f"the pages could not be drawn {IN_LOG}"
PROTECTED = ("the file is locked by a password or rights protection -- open it in Office, remove "
             "the protection, and add it again")


def _mark_failed(session: Session, pages: Iterable[RenderedPage], error: Exception) -> None:
    traceback.print_exc(file=sys.stderr)
    for page in pages:
        session.errors[page.index] = PAGE_UNREAD


@dataclass
class Session:
    """One document through the pipeline, and what the page needs to show it."""

    source: Path
    workspace: Path
    format: DocumentFormat
    state: str = "idle"
    """idle | rendering | grouping | reading | captioning | referencing | done | error"""
    error: str | None = None
    extracted: ExtractedDocument | None = None
    store: LocalAssetStore | None = None
    pages: tuple[RenderedPage, ...] = ()
    page_of: dict[str, int] = field(default_factory=dict)
    """The page each node is drawn on (the first, for one crossing a break). Measured once
    after binding; a DOCX page has to be laid out again to say it."""
    derived: dict[int, list[dict[str, str]]] = field(default_factory=dict)
    seconds: dict[int, float] = field(default_factory=dict)
    pending: set[int] = field(default_factory=set)
    progress: Progress = field(default_factory=Progress)
    """The questions its reading plans and has answered: how far along it is."""
    errors: dict[int, str] = field(default_factory=dict)
    waiting: Future[None] | None = None
    """Its reading, queued for a reader: cancelled outright while it has not started."""
    let_in: int = 0
    """When its reading started, among every reading: its model calls' turn for a slot."""
    stop: threading.Event | None = None
    """The build reading it, stopped: checked between its steps, so a cancel spends no more
    model calls on it than the step under way. None when no build is reading it."""
    held: Future[bool] | None = None
    """The graph space's say on it, while the space opens: drawn meanwhile, it makes no model
    call until told -- True, read it; False, the space holds it already. None: not held."""
    placed: tuple[ExtractedDocument, Placed] | None = None
    """Where each node is drawn (`placed_units`), with the graph it was measured on: measured
    again only once the graph has changed."""
    # Every replacement of the graph goes through it: pages are read at once and each
    # answer is applied to whatever the others left.
    lock: threading.Lock = field(default_factory=threading.Lock)
    preparing: threading.Lock = field(default_factory=threading.Lock)
    """Its pages are drawn by one request; another asking meanwhile waits for those pages
    instead of drawing its own. Another document's pages are not held up by them."""
    kept: Kept | None = None
    """What the graph space holds of a document built earlier -- where each node is drawn,
    its pages, its graph -- when it was opened from there: shown with no extraction, no
    binding and no drawing but of the page looked at."""
    origin: str = ""
    """Where the original is, as the graph space records it (`SourceStore`): a path on this
    machine, or a cloud drive's address."""
    stamp: tuple[int, int] | None = None
    """The file's size and time when this reading began: another means the file changed."""
    started_at: float | None = None
    ended_at: float | None = None
    """When its reading began and ended (`time.monotonic`): from a reader taking it up, not
    from its wait in the queue."""

    @property
    def being_read(self) -> bool:
        """Its reading under way: neither waiting to start nor finished."""
        return self.state not in (*STARTABLE, *FINISHED)

    def read(self) -> ExtractedDocument:
        """The graph as it stands; a step that needs one runs only after `_prepare` made it."""
        if self.extracted is None:
            raise RuntimeError(f"{self.source.name} has not been extracted")
        return self.extracted


@dataclass
class ExportJob:
    """Where the space's export to Neo4j stands: a `.dump` being made, then -- for an upload
    -- that dump being pushed to Aura. Never holds the Aura password."""

    id: str = ""
    """Its job id; none for the empty slot a start begins with."""
    kind: str = ""  # dump | aura-upload
    state: str = "idle"  # dumping -> uploading -> done | error
    message: str = ""
    documents: int | None = None
    """How many documents it carries, once known."""
    finished_at: float | None = None
    """When it was done, in seconds since 1970."""


EXPORTING = ("dumping", "uploading")


@dataclass
class CorpusBuild:
    """Where a folder's build stands: each document read, then all put in the graph space,
    then the documents they name joined -- one step after another, never interleaved."""

    id: str = ""
    """Its job id; none for the empty slot a start begins with."""
    kind: str = "build"
    """build (read and put in the space) | read (read only) | embed (passages embedded only)"""
    state: str = "idle"  # reading -> linking -> embedding -> done | cancelled | error
    done: int = 0
    total: int = 0
    """How far the step in progress is."""
    source: str = ""
    failed: list[str] = field(default_factory=list)
    documents: int = 0
    """Documents put in the graph DB -- for a reading, documents read."""
    known: int = 0
    """Documents passed over: their content was in the graph DB already."""
    carried: int = 0
    """Files found inside the documents given, read as documents of their own and counted in
    `total`: said apart, so a total that takes them in does not look like a jump."""
    links: int = 0
    skipped: int = 0
    """Documents a cancel passed over."""
    embedded: int = 0
    """Passages embedded for questions."""
    pages_read: int = 0
    """Pages the model read for this build's documents."""
    pages_reused: int = 0
    """Pages that had not changed since an earlier reading, taken as they were read."""
    percent: int | None = None
    """How far the reading is, over every document's questions; None for a job that reads
    nothing (embedding alone)."""
    looked: int = 0
    """Documents found so far while the folders picked are looked through."""
    remaining: float | None = None
    """Seconds the reading is expected to take still (`time_left`); None until it can be told."""
    error: str | None = None
    started_at: float = field(default_factory=time.monotonic)
    ended_at: float | None = None


def time_left(began: tuple[float, float] | None, now: float, read: float,
              found: int) -> float | None:
    """Seconds the reading still takes at the pace it has kept since `began` (when, and how
    many documents had been read then): documents read a second -- one being read counts as far
    as it has come -- over the `found` so far not read yet. A walk still finding more adds to
    what is left, never to the pace. None before it has moved."""
    if began is None or read <= began[1]:
        return None
    return round((now - began[0]) * (found - read) / (read - began[1]))


def elapsed(started_at: float | None, ended_at: float | None) -> float | None:
    """Seconds from `started_at` to `ended_at`, or to now while it runs; None never begun."""
    if started_at is None:
        return None
    return round((time.monotonic() if ended_at is None else ended_at) - started_at, 1)


# A document is put in the graph DB as soon as it is read: one step to the reader.
STEP_STATES = {BuildStep.READ: "reading", BuildStep.PUT: "reading", BuildStep.LINK: "linking"}
BUILDING = ("reading", "linking", "embedding")
"""A build's states before it is done; embedding follows the three steps when a key is set."""
STARTABLE = ("idle", "error", "cancelled", "rendered")
"""States a document's reading can begin from: never started, failed, cancelled, or only
drawn."""
FINISHED = ("done", "error", "cancelled")
"""States a document's reading ends in."""
CANCELLED = "not read: the build was cancelled"
"""Why a document a stopped build passed over was not read -- the end of its reason."""


class Cancelled(Exception):
    """A document's reading stopped between steps because its build was cancelled."""
