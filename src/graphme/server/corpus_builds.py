"""A build into the graph space (`CorpusBuild`): documents let in a few at a time, read,
put, linked and embedded; cancelled; and documents taken out again."""
from __future__ import annotations

import contextlib
import logging
import queue
import shutil
import sys
import threading
import time
import traceback
import uuid
from collections import deque
from collections.abc import Callable, Iterable, Iterator, Sequence
from concurrent.futures import Future
from pathlib import Path

from graphme.adapters.rendering.hwp_print import HWP_SUFFIXES, as_original
from graphme.adapters.storage.neo4j_space import modified_at
from graphme.application.corpus_build import (
    BuildReport,
    BuildStep,
    build_graph,
    pages_said,
    relocated,
    with_origin,
)
from graphme.domain.models import ExtractedDocument
from graphme.runtime import page_readings
from graphme.server import state
from graphme.server.jobs import (
    BUILDING,
    CANCELLED,
    FINISHED,
    IN_LOG,
    STARTABLE,
    STEP_STATES,
    Busy,
    CorpusBuild,
    ExportJob,
    time_left,
)
from graphme.server.previews import Previews

_log = logging.getLogger(__name__)


class _Waiting:
    """Documents waiting their turn: those already on this machine first, those a cloud drive
    keeps online only after -- read while the drive downloads the rest, the readers are not all
    left waiting on its downloads."""

    def __init__(self, away: Callable[[str], bool], docs: Iterable[str] = ()) -> None:
        self.away = away
        self.here: deque[str] = deque()
        self.fetched: deque[str] = deque()
        for doc in docs:
            self.add(doc)

    def add(self, doc: str, *, first: bool = False) -> None:
        line = self.fetched if self.away(doc) else self.here
        if first:
            line.appendleft(doc)
        else:
            line.append(doc)

    def take(self) -> str:
        return self.here.popleft() if self.here else self.fetched.popleft()

    def __len__(self) -> int:
        return len(self.here) + len(self.fetched)


Walk = Callable[[CorpusBuild, Callable[[str], None], Callable[[], bool]], None]
"""A walk of the folders picked: hands each document on (by its reading's id) as it finds it,
and stops looking once asked to."""
NO_DOCUMENT = "no readable document (xlsx, pptx, docx, pdf, hwp, hwpx, eml)"


class CorpusBuilds(Previews):
    """Builds into the graph space, embeddings, and documents deleted from it."""

    def build_corpus(
        self, docs: list[str], source: str, *, put: bool = True, embed: bool = True,
        find: Callable[[CorpusBuild], list[str]] | None = None, empty_done: bool = False,
        into: str | None = None, walk: Walk | None = None,
    ) -> CorpusBuild:
        """Read every document, put them all in the graph space, then join what they name and
        -- when `embed` and an embedding key is set -- embed their passages. Not `put`, the
        build stops before the space: the files are read, and nothing else. `find` gives the
        documents instead, looked for once the build has started: a folder Box Drive lists by
        asking Box takes minutes to walk, and a request that walked it answered nothing.
        `walk` hands each document on as it finds it instead, and they are read meanwhile.
        `into` is the workspace the caller decided on: Busy when another is open by the time
        the build takes its slot, or when it is a mail workspace."""
        with self.building:
            if self.build.state in BUILDING:
                raise Busy("a graph build is already running")
            if into is not None:  # checked under the lock a switch holds: no switch between
                spaces = self.workspace_registry()
                if spaces.active != into:
                    raise Busy("its workspace is not open -- open it to build")
                if spaces.item(into)["kind"] == "mail":
                    raise Busy("a mail workspace reads its own mailbox only")
            # No total until the documents are looked through for the files they carry.
            # The documents given are counted at once; those a walk or a search finds, as found.
            self.build = CorpusBuild(id=uuid.uuid4().hex, kind="build" if put else "read",
                                     state="reading", source=source,
                                     total=len(dict.fromkeys(docs)))
            self.jobs[self.build.id] = self.build
            self.build_stop = threading.Event()
            # One already being read -- an upload starts at once -- is this build's to stop
            # from now, not only once the build gets round to it.
            for doc in docs:
                session = self.sessions.get(doc)
                if session is not None:
                    with session.lock:
                        if session.state not in STARTABLE:
                            session.stop = self.build_stop
        threading.Thread(target=self._build_then_let_go,
                         args=(docs, put, embed, find, empty_done, walk), daemon=True).start()
        return self.build

    def _build_then_let_go(self, docs: list[str], put: bool, embed: bool,
                           find: Callable[[CorpusBuild], list[str]] | None = None,
                           empty_done: bool = False, walk: Walk | None = None) -> None:
        """The build, then the copies fetched from a cloud drive for it removed: the space
        records where each one is, and a reader is shown it from there."""
        build = self.build
        try:
            if find is not None:
                try:
                    docs = find(build)
                except (ValueError, OSError) as error:
                    build.state, build.error = "error", f"cannot be read: {error}"
                    return
                except Exception:  # noqa: BLE001 -- a job left reading for ever helps nobody
                    traceback.print_exc(file=sys.stderr)
                    build.state, build.error = "error", f"cannot be read {IN_LOG}"
                    return
                if not docs and empty_done:  # a mailbox with no mail yet: nothing to do
                    build.state = "done"
                    return
                if not docs:
                    build.state = "error"
                    build.error = NO_DOCUMENT
                    return
            if walk is None:
                self._build_corpus(docs, put, embed)
            else:
                self._build_corpus(docs, put, embed, walk)
        finally:
            build.ended_at = time.monotonic()
            build.remaining = None
            for doc in docs:
                if doc in self.origins and (copy := self.catalog.get(doc)):
                    shutil.rmtree(Path(copy).parent, ignore_errors=True)
            if put and build.state not in BUILDING:
                try:
                    self._let_go_of_put(docs)
                except Exception:  # noqa: BLE001 -- held a while longer, not lost
                    traceback.print_exc(file=sys.stderr)
                self.sweep_behind()

    def start_embed(self) -> CorpusBuild:
        """Passages cut and embedded for every document not embedded yet, in the build's slot:
        never while a build is putting documents in."""
        with self.building:
            if self.build.state in BUILDING:
                raise Busy("a graph build is already running")
            job = self.build = CorpusBuild(id=uuid.uuid4().hex, kind="embed", state="embedding")
            self.jobs[job.id] = job
        threading.Thread(target=self._embed_alone, args=(job,), daemon=True).start()
        return job

    def cancel(self, job: CorpusBuild | ExportJob) -> CorpusBuild:
        """Stop a build or a reading. An embedding or an export is not stopped half way."""
        if not isinstance(job, CorpusBuild) or job.kind == "embed":
            raise Busy("only a build or a reading can be cancelled")
        return self.cancel_build() if job is self.build else job

    def cancel_build(self) -> CorpusBuild:
        """Stop the build under way, if one is: a document still waiting its turn is passed over
        now, one being read stops before its next step."""
        with self.building:
            if self.build.state in BUILDING:
                self.build_stop.set()
                for session in list(self.sessions.values()):
                    with session.lock:
                        if session.stop is self.build_stop and session.waiting is not None \
                                and session.waiting.cancel():
                            session.state, session.error = "cancelled", CANCELLED
        return self.build

    def _build_corpus(self, docs: list[str], put: bool, embed: bool,
                      walk: Walk | None = None) -> None:
        """`walk`, when given, finds the documents while the first are already read: each it
        hands on joins `docs` and the queue."""
        build, stop = self.build, self.build_stop
        # Documents are let in a few at a time: as many as are read at once, and as many again
        # waiting their turn. Letting one in reads its content (is it in the graph already? what
        # files does it carry?), and a cloud drive downloads a file read and keeps it: a whole
        # folder let in at once filled the disk faster than it was read.
        waiting = _Waiting(lambda doc: bool((path := self.catalog.get(doc))
                                            and state.online_only(Path(path))),
                           dict.fromkeys(docs))
        given = set(docs)
        admitted: list[str] = []
        carried: set[str] = set()
        clouded: set[str] = set()
        """Online only before this build read them: given back to the cloud once read."""
        given_back: set[str] = set()
        fed = threading.Event()
        window = 2 * self.reading_at_once
        build.total = len(waiting)
        # A file the space holds, read from the same path and changed at the same time since, is
        # known without opening it: opening one kept online only downloads it.
        held_files: dict[str, float | None] = {}
        # A document let in while the space still opens is drawn meanwhile, and held before its
        # first model call (`Session.held`) until the space is asked.
        opened = threading.Event()
        """Set once the space is asked what it holds: from then on, a document is asked as it
        is let in."""
        gates: dict[str, Future[bool]] = {}
        holding = threading.Lock()
        """Held while a document is let in, and while `opened` is set: none held is missed."""

        def settle() -> None:
            if put:
                with contextlib.suppress(Exception):  # known by content instead
                    held_files.update(self.space().source_stamps())
            with holding:
                opened.set()
            try:
                if gates and not stop.is_set():
                    by_stamp = [doc for doc in gates if unchanged(doc)]
                    for doc in by_stamp + self.already_in(
                            [doc for doc in gates if doc not in by_stamp]):
                        with tally:  # the walk counts known files too
                            build.known += 1
                        if doc in carried:
                            build.carried -= 1
                        admitted.remove(doc)  # never waited for: not read
                        self.putting.discard(doc)
                        gates.pop(doc).set_result(False)
                        if path := self.catalog.get(doc):
                            relocated(self.space(), {path: self.content_hash(doc)})
                        give_back([doc])
            except Exception:  # noqa: BLE001 -- the rest are read, as when it cannot be asked
                traceback.print_exc(file=sys.stderr)
            finally:
                for gate in gates.values():
                    gate.set_result(True)

        def unchanged(doc: str) -> bool:
            path = self.catalog.get(doc)
            return bool(put and path and path in held_files
                        and held_files[path] == modified_at(path) is not None)
        tally = threading.Lock()
        """Held for `build.total`, counted up by the walk and down by the feed."""
        walked = threading.Event()
        walk_failed: list[str] = []

        def arrive(doc: str) -> None:
            with tally:
                if doc in given:
                    return
                given.add(doc)
                docs.append(doc)
                build.total += 1
                if unchanged(doc):  # known as found: done, never waiting its turn
                    build.known += 1
                    return
            waiting.add(doc)

        def walking() -> None:
            assert walk is not None
            try:
                walk(build, arrive, stop.is_set)
            except (ValueError, OSError) as error:
                walk_failed.append(f"cannot be read: {error}")
            except Exception:  # noqa: BLE001 -- what was found is still read
                traceback.print_exc(file=sys.stderr)
                walk_failed.append(f"cannot be read {IN_LOG}")
            finally:
                walked.set()

        if not put or self.graph.opened_space is not None:
            settle()  # open already: asked before any is let in, nothing held
        if walk is None:
            walked.set()
        else:
            threading.Thread(target=walking, daemon=True).start()

        giving = threading.Lock()

        def give_back(chosen: Iterable[str]) -> None:
            with giving:  # the feeder and the putting both give back: each file once
                chosen = [doc for doc in chosen if doc in clouded and doc not in given_back]
                given_back.update(chosen)
            paths = [Path(self.catalog[doc]) for doc in chosen if doc in self.catalog]
            if paths and (freed := state.evict(paths)):
                state._log.info("gave %s files read back to their cloud drive", freed)

        def give_back_again() -> None:
            """What was given back and downloaded again since (an indexer read it) given back."""
            with giving:
                again = [Path(self.catalog[doc]) for doc in given_back
                         if doc in self.catalog and not state.online_only(Path(self.catalog[doc]))]
            if again:
                state.evict(again)

        def feed() -> None:
            copies = 0  # copies sent to the back in a row: a whole turn of them waits once
            try:
                while (waiting or not walked.is_set()) and not stop.is_set():
                    # A document read is given back before another is let in in its place.
                    give_back(d for d in admitted if self.sessions[d].state in FINISHED)
                    give_back_again()
                    if not waiting:  # the walk has not found the next one yet
                        walked.wait(0.2)
                        continue
                    reading = [self.sessions[d] for d in admitted
                               if self.sessions[d].state not in FINISHED]
                    # Pages held in memory bound it too, a document not drawn yet one page;
                    # with nothing held, one bigger than that is still let in.
                    if len(reading) >= window or (reading and sum(
                            max(1, len(s.pages)) for s in reading) >= state.PAGES_HELD):
                        time.sleep(0.2)
                        continue
                    doc = waiting.take()
                    path = self.catalog.get(doc)
                    if unchanged(doc):
                        with tally:  # the walk counts known files too
                            build.known += 1
                        if doc in carried:
                            build.carried -= 1
                        continue
                    if path and state.online_only(Path(path)):
                        clouded.add(doc)
                    # A copy of a file being read waits for it: read after, its pages are
                    # the readings the first kept (`page_readings`), not a model call each.
                    if put and path and (held := self.content_hash(doc)) and any(
                            self.sessions[d].state not in FINISHED
                            and self.content_hash(d) == held for d in admitted):
                        waiting.add(doc)
                        copies += 1
                        if copies >= len(waiting):
                            copies = 0
                            stop.wait(0.2)
                        continue
                    copies = 0
                    # A file whose content the space already holds is not read again: reading
                    # costs a model call a page. A reading alone never asks the space.
                    if put and opened.is_set() and self.already_in([doc]):
                        with tally:  # the walk counts known files too
                            build.known += 1
                        if doc in carried:
                            build.carried -= 1
                        if path:
                            relocated(self.space(), {path: self.content_hash(doc)})
                        give_back([doc])
                        continue
                    # A file a document carries -- a Word file on a slide -- is read as a
                    # document of its own, kept the way an upload is; one level, not what it
                    # carries in turn.
                    if doc in given and path:
                        # Dated as what carries it: a mail's attachment as the mail was sent.
                        dated = Path(path).stat().st_mtime
                        found = [self.add(each.name, each.content, dated)
                                 for each in state.embedded_in(Path(path)) if each.content]
                        fresh = [c for c in dict.fromkeys(found) if c not in given
                                 and c not in carried and c not in admitted]
                        carried.update(fresh)
                        for each in reversed(fresh):
                            waiting.add(each, first=True)
                        build.carried += len(fresh)
                        with tally:
                            build.total += len(fresh)
                    if put:
                        self.putting.add(doc)
                    with holding:
                        if opened.is_set():
                            self.start(doc, stop)  # read side by side, under the shared slots
                        else:
                            self.start(doc, stop, gates.setdefault(doc, Future()))
                        # Counted as let in once its reading exists: the build looks it up.
                        admitted.append(doc)
            except Exception:  # noqa: BLE001 -- the documents let in are still read and put
                traceback.print_exc(file=sys.stderr)
            finally:
                fed.set()

        def finished() -> int:
            # The documents are read side by side and finish in any order, and are put in the
            # order they finish, so how far it is is how many are read.
            return sum(self.sessions[doc].state in FINISHED for doc in list(admitted))

        def share() -> tuple[float, int]:
            """How far the reading is: documents read -- each being read as far as its
            questions answered, each waiting for a reader not begun -- of those found so far."""
            def one(doc: str) -> float:
                session = self.sessions[doc]
                if session.state in FINISHED:
                    return 1.0
                done, planned = session.progress.counts()
                return done / planned if planned else 0.0
            let_in = list(admitted)
            return sum(one(doc) for doc in let_in), len(let_in) + len(waiting)

        began: list[tuple[float, float]] = []
        """When the reading's pace is taken from, and how many documents were read by then."""

        def counted() -> int:
            now, (read, found) = time.monotonic(), share()
            if not began and read > 0:
                began.append((now, read))
            # A walk still finding more says the time left so far, never a share: the whole is
            # not known yet.
            build.remaining = time_left(began[0] if began else None, now, read, found)
            # A document the graph holds already counts as done, of every one found.
            whole = found + build.known
            build.percent = (max(build.percent or 0,
                                 int(100 * (read + build.known) / whole) if whole else 100)
                             if walked.is_set() else None)  # no step back
            return finished() + build.known

        def in_turn(_: Sequence[Path]) -> Iterator[Path]:
            """Each document let in, once it is read -- its file given back to the cloud then;
            when a cancel or a reading that never ends stops the wait, the rest, which
            `process` then says were not read."""
            yielded: set[str] = set()
            deadline = time.monotonic() + state.READ_TIMEOUT_SECONDS
            while True:
                done_feeding = fed.is_set()
                left = [doc for doc in admitted if doc not in yielded]
                if not left and done_feeding:
                    return
                read = [doc for doc in left if self.sessions[doc].state in FINISHED]
                if not read and left and (stop.is_set() or time.monotonic() > deadline):
                    read = left
                if not read:
                    build.done = counted()
                    time.sleep(0.2)
                    continue
                yielded.update(read)
                deadline = time.monotonic() + state.READ_TIMEOUT_SECONDS
                give_back(doc for doc in read if self.sessions[doc].state in FINISHED)
                yield from (Path(doc) for doc in read)

        def process(handle: Path) -> ExtractedDocument:
            session = self.sessions[handle.name]
            if session.state not in FINISHED:
                if stop.is_set():
                    raise RuntimeError(f"{session.source.name}: {CANCELLED}")
                raise RuntimeError(f"{session.source.name}: not read in time")
            if session.state != "done" or session.extracted is None:
                raise RuntimeError(f"{Path(session.source).name}: {session.error}")
            self.putting.discard(handle.name)  # taken by the space now, not waiting for it
            read = session.extracted
            original = Path(self.catalog[handle.name])
            if original.suffix.lower() in HWP_SUFFIXES and original.is_file():
                read = as_original(read, original)  # the file given, not the print read
            if handle.name in self.origins:
                return with_origin(read, *self.origins[handle.name])
            return read

        def step(name: BuildStep, done: int, total: int) -> None:
            build.state = STEP_STATES[name]
            if name == BuildStep.LINK:  # the reading's total is the build's, as it grows
                build.total, build.done = total, done
                build.remaining = None
            else:
                build.done = counted()

        def read_only() -> BuildReport:
            failed = []
            pages = [0, 0]
            for path in in_turn([]):
                try:
                    read = process(path)
                except RuntimeError as error:
                    failed.append((path, str(error)))
                    continue
                pages = [pages[0] + pages_said(read, "pages_read"),
                         pages[1] + pages_said(read, "pages_reused")]
            build.done = counted()
            return BuildReport(processed=len(admitted) - len(failed), failed=tuple(failed),
                               links=0, pages_read=pages[0], pages_reused=pages[1])

        # Each document's passages are cut and embedded as it is put, behind the reading of the
        # rest, by one worker: the embedding server is one. What spans the corpus -- rating,
        # likeness, versions -- waits for the end (`_embed`), which also embeds whatever the
        # worker did not reach or could not embed, and says its error on the build.
        embedding = put and embed and self.settings.embeds
        to_embed: queue.SimpleQueue[str | None] = queue.SimpleQueue()
        finishing = threading.Event()
        """Set once the documents are all put: the worker finishes the one under way, and
        leaves the rest to the end, which says how far it is."""
        embedded_behind = [0]

        def embed_behind() -> None:
            for document_id in iter(to_embed.get, None):
                if finishing.is_set():
                    continue
                try:
                    embedded_behind[0] += self.rag().embed_passages([document_id])
                except Exception:  # noqa: BLE001 -- the end embeds it again, and says why not
                    _log.exception("%s: not embedded behind the build -- left for its end",
                                   document_id)
                    finishing.set()

        behind = threading.Thread(target=embed_behind, daemon=True)
        if embedding:
            behind.start()
        self.putting = set()
        threading.Thread(target=feed, daemon=True).start()
        if not opened.is_set():
            settle()  # the documents let in meanwhile drawn while it opens
        try:
            # The documents arrive as they are let in and read (`in_turn`), not as a list.
            report = build_graph(
                [], process=process, space=self.space(), on_step=step, in_turn=in_turn,
                readings=page_readings(self.settings),
                on_put=to_embed.put if embedding else None,
            ) if put else read_only()
        except Exception:  # noqa: BLE001 -- the build's state says what happened
            traceback.print_exc(file=sys.stderr)
            build.state, build.error = "error", f"the graph could not be built {IN_LOG}"
            return
        finally:
            finishing.set()
            to_embed.put(None)
            if embedding:
                behind.join()
            self.putting = set()
            fed.wait()
            # Whatever was read and not given back yet -- one passed over, one that failed.
            give_back(doc for doc in list(clouded) if doc not in self.sessions
                      or self.sessions[doc].state in FINISHED or doc not in admitted)
            build.skipped += len(waiting)  # a cancel left them waiting: never let in
            if given_back:
                threading.Thread(target=state._settle, args=(give_back_again,), daemon=True).start()
        walked.wait()
        if walk is not None and not given and not stop.is_set():
            build.state, build.error = "error", walk_failed[0] if walk_failed else NO_DOCUMENT
            return
        build.failed += walk_failed
        # What failed, said by file name -- the server's folders are this machine's, not the
        # reader's; what a cancel passed over is not a failure.
        # Kept beside what was said before the reading: a folder passed over while looking.
        build.failed += [reason.replace(str(path), path.name).replace(f"{self.root}/", "")
                         for path, reason in report.failed if not reason.endswith(CANCELLED)]
        build.skipped = sum(1 for _, reason in report.failed if reason.endswith(CANCELLED))
        build.links, build.documents = report.links, report.processed
        build.pages_read, build.pages_reused = report.pages_read, report.pages_reused
        # What the question panel searches: the passages of every document just put in.
        if embedding:
            settling = time.monotonic()
            settled = self._embed(build)
            _log.info("the build's last embedding and settling took %.1f s",
                      time.monotonic() - settling)
            if not settled:
                return
            build.embedded += embedded_behind[0]
        build.state = "cancelled" if stop.is_set() else "done"

    def _embed(self, build: CorpusBuild) -> bool:
        """The passages not embedded yet embedded, said on `build` as it goes; False, with the
        error said there, when they could not be."""

        began = time.monotonic()

        def embedded(done: int, total: int) -> None:
            # At the pace kept since the embedding began, as a reading's time left is.
            build.remaining = time_left((began, 0), time.monotonic(), done, total)
            build.done, build.total = done, total

        build.state, build.done, build.total, build.remaining = "embedding", 0, 0, None
        try:
            build.embedded = self.rag().embed(on_progress=embedded)
        except Exception:  # noqa: BLE001 -- the build's state says what happened
            traceback.print_exc(file=sys.stderr)
            build.state = "error"
            build.error = f"the passages could not be embedded for search {IN_LOG}"
            return False
        return True

    def _embed_alone(self, build: CorpusBuild) -> None:
        try:
            if self._embed(build):
                build.state = "done"
        finally:
            build.ended_at = time.monotonic()

    def delete_documents(self, ids: list[str]) -> None:
        """Documents gone from the graph space, and the server's own reading of each, the pages
        kept for readers and the crops nothing names any more with them. KeyError: one is not
        in the space (nothing is deleted)."""
        space = self.space()
        paths = {i: space.source_path(i) for i in ids}
        self.graph.delete(ids)
        for path in filter(None, paths.values()):
            # Its readings, found by the file they read -- one built this run is held as the
            # graph keeps it, no longer as read: a document deleted is not left behind.
            self.drop([doc for doc, p in list(self.catalog.items())
                       if path in (p, self.origins.get(doc, ("",))[0])])
            self.forget_previews(path)  # its pages kept for readers
        self.sweep_behind()  # their crops

    def already_in(self, docs: list[str]) -> list[str]:
        """The documents among `docs` whose content the graph space already holds; none when
        it cannot be asked."""
        hashes = {doc: self.content_hash(doc) for doc in docs}
        try:
            held = self.space().contents([h for h in hashes.values() if h])
        except Exception:  # noqa: BLE001 -- read them, rather than fail on the asking
            return []
        return [doc for doc, h in hashes.items() if h in held]

    def content_hash(self, doc: str) -> str | None:
        """The SHA-256 of a document's file -- what the graph space knows it by -- read again
        only when the file's size or time says it changed."""
        stamp = state._stamp(self.catalog[doc])
        kept = self.hashes.get(doc)
        if kept is None or kept[0] != stamp:
            digest = state.content_hash(Path(self.catalog[doc]))
            if digest is None:
                return None
            kept = self.hashes[doc] = (stamp, digest)
        return kept[1]
