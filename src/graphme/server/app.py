"""The HTTP API over the server's state (`state.py`) and the graph space: `/v1`, `/health`,
the contract at `/docs`, and the web app for every other path."""
from __future__ import annotations

import asyncio
import contextlib
import contextvars
import hmac
import html
import json
import logging
import math
import shutil
import sys
import threading
import time
import traceback
from collections.abc import AsyncIterator, Callable, Iterator
from concurrent.futures import ThreadPoolExecutor
from contextlib import contextmanager
from dataclasses import asdict
from datetime import date, datetime, timedelta
from datetime import time as day_time
from pathlib import Path
from typing import Annotated, Any, Literal, TypeVar, cast
from urllib.parse import quote

import httpx
from fastapi import (
    APIRouter,
    Depends,
    FastAPI,
    Form,
    HTTPException,
    Query,
    Request,
    Response,
    UploadFile,
)
from fastapi.exceptions import RequestValidationError
from fastapi.responses import (
    FileResponse,
    HTMLResponse,
    JSONResponse,
    RedirectResponse,
    StreamingResponse,
)
from fastapi.staticfiles import StaticFiles
from neo4j.exceptions import Neo4jError, ServiceUnavailable, SessionExpired
from pydantic import BaseModel
from starlette.background import BackgroundTask
from starlette.concurrency import run_in_threadpool

from graphme import __version__, context_menu, processes, runtime
from graphme.adapters.chat import picture_type
from graphme.adapters.export.neo4j import graph_records, records_cypher, to_cypher
from graphme.adapters.export.neo4j_admin import AURA_URI
from graphme.adapters.rendering.browser_office import RenderedPage
from graphme.adapters.rendering.visual_binding import page_name, placed_units
from graphme.adapters.sources.box import Picked as BoxPicked
from graphme.adapters.storage.assets import LocalAssetStore
from graphme.adapters.storage.graph_rag import (
    MAX_DOCUMENTS,
    WANTED,
    GraphAnswer,
    GraphNotEmbedded,
    GraphRag,
    GraphSource,
    Turn,
    Unwanted,
    ask_across,
    find_across,
    one_search,
)
from graphme.adapters.storage.neo4j_space import Neo4jGraphSpace, modified_at
from graphme.adapters.subscription import KINDS
from graphme.api import GraphMe
from graphme.application.embedded_documents import name_part
from graphme.application.ingest import documents_at
from graphme.application.versions import Member, by_document, latest, versions_of
from graphme.application.visual_crops import (
    CROP_ASSET_KEY,
    crop_holder,
    read_crop,
    read_node_crop,
)
from graphme.config import Settings, load_settings, settings_folder
from graphme.domain.enums import DocumentFormat
from graphme.runtime import create_page_renderer
from graphme.server import models as api
from graphme.server.jobs import (
    BUILDING,
    IN_LOG,
    Busy,
    CorpusBuild,
    ExportJob,
    GraphStarting,
    Session,
    Undrawn,
    elapsed,
)
from graphme.server.settings import changed, described, from_here, home_of, preflight_behind
from graphme.server.state import SPACE_WAIT, Demo
from graphme.server.threads import ThreadStore, question_of
from graphme.server.watch import MAIL_BEFORE, UNCHANGED
from graphme.server.workspaces import UNIVERSE

WEB = Path(__file__).resolve().parents[3] / "frontend" / "dist"
"""The web app as a checkout builds it (`npm run build` in `frontend/`); an installed package
has none, and serves the API alone."""



def default_web() -> Path | None:
    """The checkout's web app, else the release's in the app's home -- fetched there the first
    time (a pip install has none); with neither, None and the API alone."""
    if WEB.is_dir():
        return WEB
    from graphme import release_assets
    from graphme.config import app_home

    try:
        return release_assets.web(app_home() / "web")
    except (OSError, KeyError, RuntimeError, httpx.HTTPError) as error:
        logging.getLogger(__name__).warning("the web app did not download (%s): the API alone",
                                            error)
        return None


MAX_QUESTION_CHARS = 1000
"""The longest question asked: a page of text is not a question, and it is what is embedded."""

T = TypeVar("T")
U = TypeVar("U")

MAX_UPLOAD_BYTES = 200 * 1024 * 1024
"""An upload is read whole into memory before it is written; this keeps that bounded."""

KEY_COOKIE = "graphme_key"
"""Where the web app keeps the key: an <img> or a download link cannot send a header."""

MAP_LIMIT = 300
"""The most documents the map draws: past it, the ones with the fewest links are left off."""


UNHANDLED = f"the server could not handle this {IN_LOG}"
"""What a failure no handler names says: the whole of it is in the log."""

UNREACHABLE = f"cannot connect to the graph DB {IN_LOG}"
"""What a graph DB reached once and lost since says."""

THREAD_DELETED = "the conversation was deleted while it was asked"
"""What a turn says when its thread was deleted before the turn could be kept."""


def errors(app: FastAPI) -> None:
    """Every answer that is not a success said as `{"detail": str}`: a request that cannot be
    read (400), this project's own refusals (`Busy`, `GraphNotEmbedded` 409, `Undrawn` 503,
    `GraphStarting` 503 with Retry-After, which the page keeps asking through), and anything
    else (500, the whole of it in the log). Python's own exceptions are not turned into
    anything here: only the route that called what documents them does that (`refused`), so a
    bug's KeyError is a 500, not a 404."""

    @app.exception_handler(RequestValidationError)
    async def unreadable(_: Request, error: RequestValidationError) -> JSONResponse:
        first = error.errors()[0] if error.errors() else {}
        where = ".".join(str(part) for part in first.get("loc", ())[1:])
        return JSONResponse({"detail": f"{where}: {first.get('msg', 'invalid')}"}, 400)

    @app.exception_handler(Busy)
    @app.exception_handler(GraphNotEmbedded)
    async def busy(_: Request, error: Exception) -> JSONResponse:
        return JSONResponse({"detail": str(error)}, 409)

    @app.exception_handler(Undrawn)
    async def undrawn(_: Request, error: Exception) -> JSONResponse:
        return JSONResponse({"detail": str(error)}, 503)

    @app.exception_handler(GraphStarting)
    async def starting(_: Request, error: Exception) -> JSONResponse:
        return JSONResponse({"detail": str(error)}, 503, headers={"Retry-After": "3"})

    @app.exception_handler(ServiceUnavailable)
    @app.exception_handler(SessionExpired)
    async def unreachable(_: Request, error: Exception) -> JSONResponse:
        # Reached once and lost since: `opened()` says it only when the space is first opened.
        logging.warning("the graph DB cannot be reached: %s", error)
        return JSONResponse({"detail": UNREACHABLE}, 503)

    @app.exception_handler(Exception)
    async def failed(_: Request, error: Exception) -> JSONResponse:
        # Logged again by the server once this answer is sent, with its traceback.
        return JSONResponse({"detail": UNHANDLED}, 500)


Said = Callable[[str, BaseModel], None]
"""How a streamed question says a stage: the event's name and what it carries."""

class Stopped(BaseException):
    """The client of a streamed question is gone. Not an `Exception`: it passes every handler
    that turns a failure into an answer on its way out, as a cancel does."""


def told(error: BaseException) -> str:
    """What a failure says to a client, as the error handlers would; never this machine's
    paths."""
    if isinstance(error, HTTPException):
        return str(error.detail)
    if isinstance(error, (Busy, GraphNotEmbedded, GraphStarting, Undrawn)):
        return str(error)
    if isinstance(error, (ServiceUnavailable, SessionExpired)):
        return UNREACHABLE
    return UNHANDLED


def streamed(work: Callable[[Said], object]) -> StreamingResponse:
    """`work` run behind the response, each stage it says sent as a server-sent event, a
    failure once they began as an `error` event. A client gone stops it at its next stage:
    what runs then (a model call) finishes, and nothing after it starts."""
    gone = threading.Event()

    async def events() -> AsyncIterator[str]:
        loop = asyncio.get_running_loop()
        queue: asyncio.Queue[str | None] = asyncio.Queue()

        def put(text: str | None) -> None:
            with contextlib.suppress(RuntimeError):  # the loop closed with the server
                loop.call_soon_threadsafe(queue.put_nowait, text)

        def said(name: str, data: BaseModel) -> None:
            if gone.is_set():
                raise Stopped
            put(f"event: {name}\ndata: {data.model_dump_json()}\n\n")

        def run() -> None:
            # Gone before the answer is asked for, it is not asked (`GraphRag.written`).
            WANTED.set(lambda: not gone.is_set())
            try:
                work(said)
            except Stopped:
                pass
            except Exception as error:  # noqa: BLE001 -- said to the client, not a crash
                message = told(error)
                if message == UNHANDLED:  # none of the refusals said above: a bug's
                    logging.getLogger(__name__).exception("a streamed question failed")
                put(f"event: error\ndata: "
                    f"{api.StreamError(message=message).model_dump_json()}\n\n")
            finally:
                put(None)

        threading.Thread(target=run, name="streamed", daemon=True).start()
        try:
            while (text := await queue.get()) is not None:
                yield text
        finally:
            gone.set()

    return StreamingResponse(events(), media_type="text/event-stream",
                             headers={"Cache-Control": "no-cache"})






def threaded(items: list[dict[str, Any]]) -> list[dict[str, Any]]:
    """Each message with the first message of its conversation (`thread`), followed back
    along what each answers; a message alone is a conversation of its own only when another
    answers it. `replies_to` is the space's, not the list's: it is taken off."""
    answers = {i["document_id"]: i["replies_to"] for i in items
               if i.get("document_id") and i.get("replies_to")}
    answered = set(answers.values())

    def first(doc: str) -> str:
        seen = {doc}
        while (up := answers.get(doc)) is not None and up not in seen:
            seen.add(up)
            doc = up
        return doc

    return [{**{k: v for k, v in i.items() if k != "replies_to"},
             "thread": first(i["document_id"]) if i.get("document_id") and (
                 i["document_id"] in answers or i["document_id"] in answered) else None}
            for i in items]

@contextmanager
def refused() -> Iterator[None]:
    """What the call inside says it refuses, as HTTP: a value it does not take (400), a thing
    it does not hold (404), a folder this machine will not let it read (403). Wrapped around
    that call only."""
    try:
        yield
    except ValueError as error:
        raise HTTPException(400, str(error)) from error
    except (LookupError, FileNotFoundError) as error:
        # A KeyError's own str() puts its message in quotes.
        said = error.args[0] if isinstance(error, KeyError) and error.args else error
        raise HTTPException(404, str(said)) from error
    except PermissionError as error:
        # macOS keeps iCloud Drive and other folders from a process it was not allowed to:
        # the folder is there and reading it is refused, no prompt shown.
        raise HTTPException(403, f"{error.filename or error}: this machine does not let the app "
                            "read it. On a Mac, allow the app (or the terminal it runs from) "
                            "under System Settings > Privacy & Security > Files and Folders, "
                            "or Full Disk Access.") from error


def only_here(request: Request) -> None:
    """What only this machine's own page may ask for, whatever the key: another site open in
    the browser could otherwise ask for it (403)."""
    if not from_here(request):
        raise HTTPException(403, "only this machine's pages may do this")


HERE = Depends(only_here)


def opened_in_browser(url: str) -> dict[str, str]:
    """`url` opened in this machine's browser, and handed back: the page opens it when the
    server cannot."""
    with contextlib.suppress(Exception):
        processes.open_in_browser(url)
    return {"url": url}


def _closing_page(said: str) -> str:
    return ("<!doctype html><meta charset=utf-8><title>Graph-Me-Maybe</title>"
            f"<p style='font:16px system-ui;margin:3em'>{html.escape(said)}</p>")


def create_app(
    demo: Demo,
    web: Path | None = None,
    *,
    load: Callable[[dict[str, str]], Settings] = load_settings,
    extra: APIRouter | None = None,
) -> FastAPI:
    """The server over `demo`, with the web app built in `web` -- or, without one, the API
    alone and `/` sent to its contract. `load` reads the settings a save in `PUT /v1/settings`
    is taken up with, as the server was started with them; `extra` is routes of the caller's
    own (the demo's samples), put under `/v1` behind the same key."""
    @contextlib.asynccontextmanager
    async def lifespan(_: FastAPI) -> AsyncIterator[None]:
        demo.start_mail_sync()
        demo.start_watching()
        yield
        demo.stop_watching()
        demo.stop_mail_sync()
        # uvicorn raises the signal it was stopped by again once it has shut down, so no exit
        # handler runs: the search model servers started here are stopped now.
        runtime.stop_local_models()

    app = FastAPI(title="graphme", version=__version__, lifespan=lifespan)
    errors(app)

    def keyed(request: Request) -> None:
        """GRAPHME_API_KEY, when the server has one: as a bearer token or in the cookie."""
        key = demo.settings.server_key
        if key is None:
            # Keyless is this machine's only: not a name rebound to it, nor another site's page.
            if not from_here(request):
                raise HTTPException(403, "only this machine's pages may use it -- to use it"
                                         " from elsewhere, set GRAPHME_API_KEY")
            return
        scheme, _, token = request.headers.get("authorization", "").partition(" ")
        sent = (token if scheme.lower() == "bearer" else "",  # schemes ignore case (RFC 7235)
                request.cookies.get(KEY_COOKIE, ""))
        # The agent's token too: what `graphme mcp` read in `server.json` (agent_file.py).
        keys = [k for k in (key, demo.agent_token) if k]
        if not any(given and hmac.compare_digest(given.encode(), k.encode())
                   for given in sent for k in keys):
            raise HTTPException(401, "an API key is required (GRAPHME_API_KEY)",
                                headers={"WWW-Authenticate": "Bearer"})

    v1 = APIRouter(prefix="/v1", dependencies=[Depends(keyed)])

    @app.get("/v1/cloud/box/callback", response_class=HTMLResponse, include_in_schema=False,
             dependencies=[HERE])
    def box_callback(state: str = "", code: str | None = None,
                     error: str | None = None) -> str:
        """Where Box sends the browser back -- outside the key: the sign-in's
        state, started by this process, is what proves it."""
        try:
            demo.box().finish(state=state, code=code, error=error)
        except (LookupError, ValueError) as refusal:
            return _closing_page(f"Box was not connected: {refusal}")
        return _closing_page("Box is connected. You can close this tab, go back to "
                             "Graph-Me-Maybe and pick the folders to read.")

    @app.get("/health", response_model=api.Health)
    def health() -> dict[str, str]:
        """That the server answers, and from which folder: another install on this machine
        (WSL's, seen from Windows) answers on the same port. Asks nothing of Neo4j or a model,
        and needs no key."""
        return {"status": "ok", "version": __version__, "home": str(Path.cwd())}

    # Settings -------------------------------------------------------------------------------

    def has_samples() -> bool:
        # An included router is kept whole in `app.routes`: its own paths are asked.
        return extra is not None and any(
            getattr(route, "path", None) == "/samples" for route in extra.routes)

    @v1.get("/settings", response_model=api.ServerSettings)
    def settings_now() -> dict[str, Any]:
        """What the server runs with -- a secret only as set or not -- and what keeps it from
        running."""
        return {**described(demo.settings), "samples": has_samples()}

    @v1.put("/settings", response_model=api.ServerSettings, dependencies=[HERE])
    def change_settings(change: api.SettingsChange) -> dict[str, Any]:
        """Settings written to `.env` and taken up at once, each key tried first (no model is
        called). Only from this machine's own page (`only_here`)."""
        values = dict(change.values)
        menu = values.pop(context_menu.SETTING, "").strip()
        with refused():
            # The menu switched once the rest of the save holds, for the home this server
            # runs on.
            new = changed(demo, values, settings_folder() / ".env", load) if values \
                else demo.settings
            if menu:
                context_menu.switch(menu, home_of(new))
        if not new.subscription_accepted:
            demo.subscription.gateway.stop()  # the program and accounts stay
        elif new.provider == "subscription":
            demo.subscription.start_behind()  # what it offers fills the page's model list
        return {**described(new), "samples": has_samples()}

    # Subscription accounts ----------------------------------------------------------------

    @v1.get("/subscription", response_model=api.Subscription)
    def subscription() -> dict[str, Any]:
        """What the settings page shows: never starts the program."""
        return demo.subscription.listed()

    @v1.post("/subscription/install", status_code=202, response_model=api.Subscription,
             dependencies=[HERE])
    def install_subscription() -> dict[str, Any]:
        """The program fetched behind; refused (409) until accepted."""
        demo.subscription.install()
        return demo.subscription.listed()

    @v1.post("/subscription/sign-in/{kind}", response_model=api.SubscriptionSignIn,
             dependencies=[HERE])
    def sign_in_subscription(kind: str) -> dict[str, str]:
        """An account kind's sign-in begun and its page opened. A plain `def`: it waits up to
        ~15 s for the address, on the threadpool."""
        if kind not in KINDS:
            raise HTTPException(404, f"no account kind {kind}")
        try:
            url = demo.subscription.sign_in(kind)
        except RuntimeError as error:
            raise HTTPException(409, str(error)) from error
        return opened_in_browser(url)

    @v1.delete("/subscription/accounts/{name}", response_model=api.Subscription,
               dependencies=[HERE])
    def sign_out_subscription(name: str) -> dict[str, Any]:
        with refused():
            demo.subscription.gateway.sign_out(name)
        return demo.subscription.listed()

    @v1.delete("/subscription", response_model=api.Subscription, dependencies=[HERE])
    def remove_subscription() -> dict[str, Any]:
        """The program and every account deleted -- refused (409) while it is the provider."""
        demo.subscription.remove()
        return demo.subscription.listed()

    # Search models run on this machine ---------------------------------------------------

    def search_model(name: str) -> str:
        try:
            demo.search_models.row(name)
        except LookupError as error:
            raise HTTPException(404, str(error)) from error
        return name

    @v1.get("/search-models", response_model=list[api.SearchModel])
    def search_models() -> list[dict[str, Any]]:
        """The search models this machine can run, each with whether it is installed."""
        return demo.search_models.listed()

    @v1.post("/search-models/{name}/install", status_code=202,
             response_model=list[api.SearchModel])
    def install_search_model(name: str) -> list[dict[str, Any]]:
        """`name`'s model fetched behind; the list says how far."""
        demo.search_models.install(search_model(name))
        return demo.search_models.listed()

    @v1.delete("/search-models/{name}", response_model=list[api.SearchModel])
    def remove_search_model(name: str) -> list[dict[str, Any]]:
        """`name`'s model deleted -- refused (409) for the one searched with."""
        demo.search_models.remove(search_model(name))
        return demo.search_models.listed()

    # Box ----------------------------------------------------------------------------------

    @v1.get("/cloud/box", response_model=api.Box)
    def box_state() -> dict[str, Any]:
        with refused():
            return demo.box_state()

    @v1.post("/cloud/box/connect", response_model=api.BoxConnect, dependencies=[HERE])
    def box_connect(request: Request) -> dict[str, str]:
        """Sign in to Box in the browser; read-only."""
        with refused():
            url = demo.box().start(f"{request.base_url}v1/cloud/box/callback")
        return opened_in_browser(url)

    @v1.delete("/cloud/box", response_model=api.Box, dependencies=[HERE])
    def box_disconnect() -> dict[str, Any]:
        """The sign-in revoked at Box and forgotten here, with what was picked."""
        with refused():
            demo.box_disconnect()
            return demo.box_state()

    @v1.get("/cloud/box/folders/{folder_id}", response_model=api.BoxFolder)
    def box_folder(folder_id: str) -> dict[str, Any]:
        """A Box folder a level at a time: its folders, then its documents."""
        with refused():
            return demo.box_folder(folder_id)

    @v1.put("/cloud/box/picked", response_model=api.Box, dependencies=[HERE])
    def box_pick(change: api.BoxPick) -> dict[str, Any]:
        """What is picked now, in place of what was."""
        with refused():
            return demo.box_pick([BoxPicked(i.type, i.id, i.name) for i in change.items])

    # Workspaces ---------------------------------------------------------------------------

    def listedworkspace_registry() -> dict[str, Any]:
        if demo.workspaces is None:
            return {"available": False}
        return {"available": True, **demo.workspaces.listed(), "unmoved": dict(demo.unmoved)}

    @v1.get("/workspaces", response_model=api.Workspaces)
    def workspaces() -> dict[str, Any]:
        """The graphs kept apart, and the one open."""
        return listedworkspace_registry()

    @v1.post("/workspaces", response_model=api.Workspace, dependencies=[HERE])
    def workspace_create(body: api.WorkspaceName) -> dict[str, str]:
        """A workspace made, its graph empty; not opened."""
        with refused():
            return demo.workspace_registry().create(body.name)

    @v1.patch("/workspaces/{workspace}", response_model=api.Workspace, dependencies=[HERE])
    def workspace_change(workspace: str, body: api.WorkspaceChange) -> dict[str, Any]:
        """A workspace renamed, or opened to MCP clients or closed to them."""
        spaces = demo.workspace_registry()
        with refused():
            if body.name is not None:
                spaces.rename(workspace, body.name)
            if body.mcp is not None:
                spaces.set_mcp(workspace, body.mcp)
            return spaces.item(workspace)

    @v1.put("/mcp", response_model=api.Workspaces, dependencies=[HERE])
    def mcp_switch(body: api.McpSwitch) -> dict[str, Any]:
        """The switches for every MCP client: `enabled` off, `graphme mcp` reads nothing;
        `changes` on, it may delete, reset and change settings as well."""
        with refused():
            spaces = demo.workspace_registry()
            if body.enabled is not None:
                spaces.set_mcp_enabled(body.enabled)
            if body.changes is not None:
                spaces.set_mcp_changes(body.changes)
        return listedworkspace_registry()

    @v1.post("/workspaces/{workspace}/open", response_model=api.Workspaces, dependencies=[HERE])
    def workspace_open(workspace: str) -> dict[str, Any]:
        """`workspace`'s graph opened in place of the one open -- refused (409) while a build,
        a reading or an export runs. "universe": every workspace asked at once, the graph
        open kept for what is managed."""
        with refused():
            if workspace == UNIVERSE:
                demo.workspace_registry().open_universe()
            else:
                demo.switch_workspace(workspace)
                demo.workspace_registry().activate(workspace)  # the universe left
        return listedworkspace_registry()

    @v1.put("/workspaces/default", response_model=api.Workspaces, dependencies=[HERE])
    def workspace_default(body: api.DefaultWorkspace) -> dict[str, Any]:
        """What the app opens at its start: "universe" or a workspace."""
        with refused():
            demo.workspace_registry().set_default(body.workspace)
        return listedworkspace_registry()

    @v1.delete("/workspaces/{workspace}", response_model=api.Workspaces, dependencies=[HERE])
    def workspace_delete(workspace: str) -> dict[str, Any]:
        """`workspace` and its graph deleted for good -- refused (409) for the one open."""
        with refused():
            demo.delete_workspace(workspace)
        return listedworkspace_registry()

    # Mail accounts, each read into a workspace of its own ------------------------------------

    def shown_accounts() -> list[dict[str, Any]]:
        # An account kept with no mode fetches as mail comes (`watch.MAIL_BEFORE`).
        return [{**a, "waiting": len(a.get("pending") or []), "mode": a.get("mode") or MAIL_BEFORE}
                for a in demo.mail_accounts().listed()]

    @v1.get("/mail/accounts", response_model=list[api.MailAccount])
    def mail_accounts() -> list[dict[str, Any]]:
        """Every account connected."""
        return shown_accounts() if demo.workspaces is not None else []

    @v1.get("/mail/thunderbird", response_model=list[api.ThunderbirdAccount])
    def mail_thunderbird() -> list[dict[str, Any]]:
        """The accounts the Thunderbird on this machine keeps mail for: connected with no
        sign-in of the app's own, Thunderbird having signed in. None when it is not here."""
        return demo.mail_accounts().thunderbird() if demo.workspaces is not None else []

    @v1.get("/login-item", response_model=api.LoginItem)
    def login_item_state() -> dict[str, Any]:
        """Whether Graph-Me-Maybe starts when the user logs in."""
        from graphme import login_item
        supported = sys.platform in ("darwin", "win32")
        return {"enabled": supported and login_item.enabled(), "supported": supported}

    @v1.put("/login-item", response_model=api.LoginItem, dependencies=[HERE])
    def login_item_change(body: api.LoginItemChange) -> dict[str, Any]:
        """Start at login switched on or off, as the icon's menu switches it."""
        from graphme import login_item
        from graphme.agent import agent_command
        from graphme.config import app_home
        with refused():
            try:
                if body.enabled:
                    login_item.enable(agent_command(app_home()))
                else:
                    login_item.disable()
            except OSError as error:
                raise ValueError(str(error)) from error
        return login_item_state()

    @v1.post("/mini", status_code=204, dependencies=[HERE])
    def mini_window(body: api.MiniWindowOpen, request: Request) -> None:
        """The small window, above the others, on a conversation or a new one begun here in the
        open workspace: a process of its own, as the right-click and the menu bar icon open it,
        told this server's address -- one run with no agent beside it too."""
        from graphme import ask_window
        from graphme.config import app_home
        thread = body.thread or threads_of(demo.settings.workspace).create(
            None, demo.settings.workspace).id
        processes.popen(ask_window.command(demo.settings.local_models or app_home(), thread,
                                           str(request.base_url).rstrip("/")))

    @v1.get("/mail/thunderbird/app", response_model=api.ThunderbirdAppState)
    def mail_thunderbird_app() -> dict[str, Any]:
        """Whether Thunderbird is on this machine, or being installed."""
        return demo.thunderbird_app().state()

    @v1.post("/mail/thunderbird/install", response_model=api.ThunderbirdAppState,
             dependencies=[HERE])
    def mail_thunderbird_install(body: api.ThunderbirdInstall) -> dict[str, Any]:
        """Mozilla's Thunderbird downloaded, checked to be signed by Mozilla and installed,
        behind; the page follows `installing`. Only when the user asks."""
        demo.thunderbird_app().install(body.language)
        return demo.thunderbird_app().state()

    @v1.post("/mail/thunderbird/open", response_model=api.ThunderbirdAppState,
             dependencies=[HERE])
    def mail_thunderbird_open() -> dict[str, Any]:
        """Thunderbird started: with no account, its first run asks for one and signs in to
        it; `GET /v1/mail/thunderbird` then lists it. 404 when it is not installed."""
        with refused():
            demo.thunderbird_app().open()
        return demo.thunderbird_app().state()

    @v1.post("/mail/thunderbird", response_model=api.MailAccount, dependencies=[HERE])
    def mail_thunderbird_connect(body: api.ThunderbirdConnect) -> dict[str, Any]:
        """One of those accounts read into a workspace of its own, counted first as any mail
        account is (`Demo.connected`). 400 for a folder that is not one, or one connected."""
        with refused():
            return demo.connected(demo.mail_accounts().add_thunderbird(body.directory))

    @v1.post("/mail/accounts/{account}/read", status_code=202, response_model=api.BuildState,
             dependencies=[HERE])
    def mail_read(account: str, body: api.MailRead, response: Response) -> dict[str, Any]:
        """The mail from `since` on (all, when null) read into the account's workspace,
        opened first: a job, newest first, followed and cancelled like any build."""
        with refused():
            return started(demo.build_mail(account, body.since), response)

    @v1.post("/mail/accounts/{account}/earlier", status_code=202,
             response_model=api.BuildState, dependencies=[HERE])
    def mail_earlier(account: str, response: Response) -> dict[str, Any]:
        """What `since` left out read too."""
        with refused():
            return started(demo.build_mail(account, None), response)

    @v1.delete("/mail/accounts/{account}", response_model=list[api.MailAccount],
                dependencies=[HERE])
    def mail_disconnect(account: str,
                        workspace: Literal["delete", "keep"] = "keep") -> list[dict[str, Any]]:
        """The account and the messages kept forgotten. The account's workspace is deleted
        when asked (409 while it is open, and nothing is forgotten then), else it stays as an
        ordinary one."""
        with refused():
            demo.disconnect_mail(account, workspace)
            return shown_accounts()

    # Automatic builds ----------------------------------------------------------------------

    @v1.get("/watch", response_model=list[api.WatchTarget])
    def watch_targets() -> list[dict[str, Any]]:
        """The targets chosen to build by themselves -- folders, drive folders -- and every
        mail account, each with what changed, what went missing and when it builds next.
        Nothing else is looked at."""
        return demo.watcher.targets() if demo.workspaces is not None else []

    @v1.get("/watch/folders", response_model=list[api.WatchFolder])
    def watch_folders(workspace: str | None = None) -> list[dict[str, str]]:
        """The folders a workspace (the open one) was built from: the only folders a target
        can be."""
        with refused():
            return demo.watcher.folders(workspace)

    @v1.put("/watch/{kind}/{target}", response_model=api.WatchTarget, dependencies=[HERE])
    def watch_choose(kind: api.WatchKind, target: str,
                     body: api.WatchChoice) -> dict[str, Any]:
        """A target chosen, or its mode changed. A new folder or drive target names its
        `path`; what it holds now is where its changes are counted from."""
        with refused():
            return demo.watcher.choose(kind, target, body.mode, body.at, body.path,
                                       body.workspace)

    @v1.delete("/watch/{kind}/{target}", response_model=list[api.WatchTarget],
               dependencies=[HERE])
    def watch_forget(kind: Literal["folder", "drive"], target: str) -> list[dict[str, Any]]:
        """A folder target no longer chosen: never looked at again. A mail account is set to
        `manual` instead."""
        with refused():
            demo.watcher.forget(kind, target)
            return demo.watcher.targets()

    @v1.post("/watch/{kind}/{target}/build", status_code=202, response_model=api.BuildState,
             dependencies=[HERE], responses={204: {"description": "Nothing changed to build"}})
    def watch_build(kind: api.WatchKind, target: str,
                    response: Response) -> dict[str, Any] | Response:
        """A target built now, whatever its mode: what changed in its folder, or a mail
        account's new mail. 204 when nothing changed -- no failure, nothing to do; 409, saying
        why, when a build runs or its workspace is not open."""
        with refused():
            try:
                build = demo.watcher.build_now(kind, target)
            except Busy as why:
                if str(why) != UNCHANGED:
                    raise
                return Response(status_code=204)
            return started(build, response)

    # A cloud drive's desktop client --------------------------------------------------------

    @v1.get("/drives/{kind}", response_model=api.DesktopDrive)
    def desktop_drive(kind: api.DriveKind) -> dict[str, Any]:
        """Whether the drive's desktop client shows it on this machine, where, and whether the
        user said to read it."""
        return demo.drive_state(kind)

    @v1.post("/drives/{kind}/connect", response_model=api.DesktopDrive, dependencies=[HERE])
    def desktop_drive_connect(kind: api.DriveKind) -> dict[str, Any]:
        """The drive read from now on, and on every start."""
        if demo.desktop_drive(kind) is None:
            raise HTTPException(404, f"{kind} drive is not on this machine")
        demo.drive_connect(kind, True)
        return demo.drive_state(kind)

    @v1.delete("/drives/{kind}", response_model=api.DesktopDrive, dependencies=[HERE])
    def desktop_drive_disconnect(kind: api.DriveKind) -> dict[str, Any]:
        """The drive no longer read; asked again next time."""
        demo.drive_connect(kind, False)
        return demo.drive_state(kind)

    @v1.get("/drives/{kind}/usage", response_model=api.DriveUsage)
    def desktop_drive_usage(kind: api.DriveKind) -> dict[str, int]:
        """What the drive keeps on this machine -- files downloaded, by a build or by hand --
        in bytes and files. A file kept online only takes nothing."""
        with refused():
            return demo.drive_usage(kind)

    @v1.get("/drives/{kind}/folders", response_model=api.BoxFolder)
    def desktop_drive_folder(kind: api.DriveKind, path: str = "") -> dict[str, Any]:
        """A folder of the drive's a level at a time, `path` relative to its top: every file as
        a folder shows it, each said whether it can be read here."""
        with refused():
            return demo.drive_folder(kind, path)

    @v1.post("/cloud/box/build", status_code=202, response_model=api.BuildState,
             dependencies=[HERE])
    def box_build(response: Response) -> dict[str, Any]:
        """The documents in what was picked into the space: a version read before is passed
        over without being fetched."""
        opened()
        with refused():
            return started(demo.build_box(), response)

    # Documents in the graph space ----------------------------------------------------------

    def opened() -> Neo4jGraphSpace:
        """The graph space; one that cannot be reached is said (503), not a crash."""
        try:
            return demo.space(wait=SPACE_WAIT)
        except GraphStarting:
            raise  # the handler says it (503, Retry-After)
        except Exception as error:  # noqa: BLE001 -- said to the caller
            raise HTTPException(503, f"cannot connect to the graph DB: {error}") from error

    def beside(workspace: str | None) -> GraphMe | None:
        """The graph a workspace other than the open one is read from (`Demo.reader`); None
        for the open one. 404 for a workspace there is none of."""
        graph = demo.reader(None)
        try:
            found = demo.reader(workspace)
        except LookupError as error:
            raise HTTPException(404, f"no workspace {workspace!r}") from error
        except Exception as error:  # noqa: BLE001 -- said to the caller
            raise HTTPException(503, f"cannot open the workspace's graph DB: {error}") from error
        return None if found is graph else found

    def space_of(workspace: str | None) -> Neo4jGraphSpace:
        side = beside(workspace)
        return opened() if side is None else side.graph_space()

    def graph_changed() -> None:
        """What the watched folders' graphs hold asked again at the next poll."""
        if demo.workspaces is not None:
            demo.watcher.graph_changed()

    def unbuilt() -> None:
        if demo.build.state in BUILDING:
            raise HTTPException(409, "not while a graph is being built")

    def chosen(docs: list[str] | None) -> list[str] | None:
        """Which documents leave: all when none are named, never when an empty list is -- an
        export says what it carries."""
        if docs is None:
            return None
        if not docs:
            raise HTTPException(400, "choose at least one document to export")
        return docs

    @v1.get("/documents", response_model=api.Library)
    def library(workspace: str | None = None, every: bool = False) -> dict[str, Any]:
        """`listed`; `every`: each workspace's, one after another, each item naming its
        workspace -- the universe's library."""
        if not every or demo.workspaces is None:
            return listed(workspace)
        items: list[dict[str, Any]] = []
        space_ok = True
        for ws in each_workspace():
            got = listed(ws)
            items += [{**item, "workspace": ws} for item in got["items"]]
            space_ok = space_ok and got["space_ok"]
        return {"items": items, "space_ok": space_ok}

    def each_workspace() -> list[str]:
        """Every workspace listed, the open one first."""
        assert demo.workspaces is not None
        said = demo.workspaces.listed()
        return [said["active"], *(i["id"] for i in said["items"] if i["id"] != said["active"])]

    def listed(workspace: str | None) -> dict[str, Any]:
        """Every document a reader can open, in one list: those in the graph space first --
        each matched, by its file, to the server's own reading of it when there is one -- then
        the files held here that are not in the space (yet, or that failed). `space_ok` is
        false when the graph DB cannot be reached; the rest is still listed. Another
        workspace than the open one (`workspace`): the documents in its space alone."""
        if (side := beside(workspace)) is not None:
            held = side.graph_space()
            documents, _ = held.document_map()
            return {"space_ok": True, "items": by_family([
                {"name": d["label"], "format": Path(d["label"]).suffix.lower().lstrip("."),
                 "in_space": True, "document_id": d["id"], "file_id": None, "state": "idle",
                 "modified": d.get("modified_at"), "web_url": d.get("web_url"),
                 **mail_of(d)}
                for d in documents], held.version_pairs())}
        catalog = list(demo.catalog.items())  # other threads add to it while this reads
        reading = {str(Path(path).resolve()): doc for doc, path in catalog}
        # The same file reached by two paths -- uploaded here, built from its own folder --
        # is one content: matched by it as well, by a hash already worked out -- asked every
        # poll, it never reads a file (an online-only one would be downloaded whole).
        by_content: dict[str | None, list[str]] = {}
        for doc, _ in catalog:
            if (known := demo.hashes.get(doc)) is not None:
                by_content.setdefault(known[1], []).append(doc)

        def state(doc: str | None) -> str:
            session = demo.sessions.get(doc) if doc else None
            if session and session.state == "done" and doc in demo.putting:
                return "queued"  # read, and put once the space takes it
            return session.state if session else "idle"

        try:
            space = demo.space(wait=SPACE_WAIT)
            documents, _ = space.document_map()
            pairs, space_ok = space.version_pairs(), True
        except GraphStarting:
            raise  # asked again, like the map, until it is up
        except Exception:  # noqa: BLE001 -- the list still shows what the server holds
            documents, pairs, space_ok = [], [], False
        items: list[dict[str, Any]] = []
        matched: set[str] = set()
        for d in documents:
            path = d.get("source_path")
            same = by_content.get(d.get("content_hash"), []) if d.get("content_hash") else []
            file_id = (reading.get(str(Path(path).resolve())) if path else None) \
                or next((x for x in same if x in demo.sessions), same[0] if same else None)
            # Every reading of this content is this document, however the server reached it.
            matched.update([*same, *([file_id] if file_id else [])])
            items.append({"name": d["label"], "format": Path(d["label"]).suffix.lower().lstrip("."),
                          "in_space": True, "document_id": d["id"], "file_id": file_id,
                          "state": state(file_id), "modified": d.get("modified_at"),
                          "web_url": d.get("web_url"), **mail_of(d)})
        items += [
            {"name": Path(path).name, "format": Path(path).suffix.lower().lstrip("."),
             "in_space": False, "document_id": None, "file_id": doc, "state": state(doc),
             "modified": modified_at(path)}
            for doc, path in catalog if doc not in matched and doc in demo.sessions
        ]
        return {"items": by_family(items, pairs), "space_ok": space_ok}

    def mail_of(document: dict[str, Any]) -> dict[str, Any]:
        """A document's place among mail: the message it answers, the mail that carried it."""
        return {"replies_to": document.get("replies_to"),
                "attached_to": document.get("attached_to")}

    def by_family(items: list[dict[str, Any]],
                  pairs: list[tuple[Member, Member]]) -> list[dict[str, Any]]:
        """`items` with each family (`versions.by_document`) one row, its latest file's, the
        others folded under it (`versions`); each message with its conversation (`thread`)."""
        items = threaded(items)
        family = by_document(pairs)
        listed = {item["document_id"] for item in items if item["document_id"]}
        rows: list[dict[str, Any]] = []
        for item in items:
            members = [m for m in family.get(item["document_id"] or "", ())
                       if m.document_id in listed]
            if len(members) < 2:
                rows.append(item)
            elif latest(members).document_id == item["document_id"]:
                rows.append({**item, "versions": [
                    asdict(v) for v in versions_of(members, {item["document_id"]})]})
        return rows

    @v1.post("/documents/{document_id}/ungroup", response_model=api.Ungrouped)
    def ungroup(document_id: str, workspace: str | None = None) -> dict[str, Any]:
        """The document taken out of the family it was grouped in, as its own row and its own
        search result from now on; a later build never pairs it with them directly again (it
        can still join a family through another document it is a version of)."""
        split = space_of(workspace).ungroup(document_id)
        if not split:
            raise HTTPException(404, "the document is not grouped with another")
        return {"ungrouped": document_id, "pairs": split}

    @v1.delete("/documents/{document_id}", response_model=api.Deleted)
    def delete_document(document_id: str) -> dict[str, str]:
        """A document gone from the graph space, with every node, passage and link of its. Not
        while a build is putting documents in and linking them, nor in a mail workspace (its
        mailbox says what it holds)."""
        demo.not_in_mail_workspace()
        unbuilt()
        opened()
        with refused():
            demo.delete_documents([document_id])
        graph_changed()
        return {"deleted": document_id}

    @v1.get("/documents/{document_id}/graph", response_model=api.DocumentGraph)
    def document_graph(document_id: str, workspace: str | None = None) -> dict[str, Any]:
        """One document of the space, with the passages it is cut into -- the outline draws
        each one's span."""
        space = space_of(workspace)
        found = space.document_graph(document_id)
        if not found["nodes"]:
            raise HTTPException(404, "the document is not in the graph")
        return {**found, "chunks": space.chunk_spans(document_id)}

    @v1.post("/documents/{document_id}/open", response_model=api.Opened, dependencies=[HERE])
    def open_original(document_id: str, workspace: str | None = None) -> dict[str, str]:
        """The file a document was read from, opened on this machine in the app that opens it
        -- what an MCP client asks for when the user wants the file itself. From this machine
        only: it opens a window on it."""
        path = space_of(workspace).source_path(document_id)
        if not path:
            raise HTTPException(404, "the document is not in the graph")
        try:
            return {"opened": demo.open_original(path)}
        except (FileNotFoundError, LookupError) as error:
            raise HTTPException(404, f"its file is not where it was read from: {path}") from error

    @v1.post("/documents/{document_id}/file", response_model=api.PagesOf)
    def document_file(document_id: str, workspace: str | None = None) -> dict[str, str]:
        """The file that draws a document's pages, drawn again if this start has not: no
        model is called -- its outline is the one in the space (`workspace`'s, when named)."""
        opened()
        with refused():
            return {"file_id": demo.pages_of_document(
                document_id, space_of(workspace) if workspace else None)}

    # The graph space as a whole -------------------------------------------------------------

    def space_records(docs: list[str] | None = None) -> dict[str, Any]:
        """The graph alone -- the chosen documents', or all -- without the passages and their
        vectors, which only the bundle and the dump carry."""
        records = opened().corpus(docs, passages=False)
        return {key: value for key, value in records.items() if key not in ("chunks", "covers")}

    @v1.get("/graph/map", response_model=api.CorpusMap)
    def graph_map(workspace: str | None = None, every: bool = False) -> dict[str, Any]:
        """The documents in the space and how they are tied -- what the map draws. `every`:
        every workspace's together, each document naming its workspace -- the universe's map."""
        documents: list[dict[str, Any]] = []
        links: list[dict[str, Any]] = []
        similar: list[dict[str, Any]] = []
        spaces = each_workspace() if every and demo.workspaces is not None else [workspace]
        seen: set[str] = set()
        for ws in spaces:
            space = space_of(ws)
            got, tied = space.document_map()
            # ponytail: ids are content-derived, so a file in two workspaces is drawn once,
            # under the first; told apart by workspace if anyone needs both.
            documents += [{**d, "workspace": ws} for d in got if d["id"] not in seen]
            seen.update(d["id"] for d in got)
            links += tied
            similar += space.similar_links()
        # A map of thousands is drawn by nobody: the best-linked documents, and their lines.
        ties: dict[str, int] = {}
        for link in links:
            for end in (link["from"], link["to"]):
                ties[end] = ties.get(end, 0) + link["count"]
        for link in similar:
            for end in (link["from"], link["to"]):
                ties[end] = ties.get(end, 0) + 1
        ranked = sorted(documents, key=lambda d: (-ties.get(d["id"], 0), d["label"] or ""))
        # Every workspace's map takes each one's best in turn: a mailbox, tied by every reply,
        # would otherwise fill the whole map. One workspace's is its ranking as it is.
        nth: dict[str | None, int] = {}
        turns = []
        for d in ranked:
            nth[d.get("workspace")] = nth.get(d.get("workspace"), 0) + 1
            turns.append((nth[d.get("workspace")], d))
        kept = [d for _, d in sorted(turns, key=lambda turn: turn[0])][:MAP_LIMIT]
        on = {d["id"] for d in kept}
        # The file paths are this machine's; only the library matches on them.
        shown = [{k: v for k, v in d.items() if k != "source_path"}
                 for d in documents if d["id"] in on]
        # A reply is a line to the message it answers, as a document is to one it names.
        links = [*links, *({"from": d["id"], "to": d["replies_to"], "count": 1,
                            "matched_by": ["reply"]} for d in documents if d.get("replies_to"))]
        return {"documents": shown, "total": len(documents),
                "links": [x for x in links if x["from"] in on and x["to"] in on],
                "similar": [x for x in similar if x["from"] in on and x["to"] in on]}

    @v1.get("/graph")
    def graph(docs: Annotated[list[str] | None, Query()] = None) -> dict[str, Any]:
        """The graph space, or the documents `docs` names, read back from it."""
        records = space_records(chosen(docs))
        documents = sum(1 for node in records["nodes"] if "Document" in node["labels"])
        return {**records, "pages": {}, "crops": [], "documents": documents}

    @v1.get("/graph.cypher")
    def graph_cypher(docs: Annotated[list[str] | None, Query()] = None) -> Response:
        return Response(
            records_cypher(space_records(chosen(docs)), "// graph space"),
            media_type="text/plain; charset=utf-8",
            headers={"Content-Disposition": "attachment; filename=corpus.cypher"},
        )

    @v1.post("/graph/reset", response_model=api.Reset)
    def reset(request: api.Confirm) -> dict[str, int]:
        """The graph space emptied, and what the server read let go with it: a folder put in
        afterwards is read afresh. Only when confirmed, not while a build runs, and not in a mail
        workspace."""
        demo.not_in_mail_workspace()
        if not request.confirm:
            raise HTTPException(400, "confirm that the whole graph is to be deleted")
        unbuilt()
        opened()
        deleted = demo.graph.reset()
        graph_changed()
        demo.drop(list(demo.catalog))
        demo.forget_previews()
        demo.sweep_behind()
        return {"deleted": deleted}

    @v1.get("/export/bundle")
    def export_bundle(docs: Annotated[list[str] | None, Query()] = None) -> FileResponse:
        """For a Neo4j of one's own: unzip, `./import.sh` with it stopped, then
        `schema.cypher` once it runs."""
        picked = chosen(docs)
        opened()
        archive = demo.bundle_zip(picked)
        return FileResponse(archive, filename="graphme-neo4j-import.zip",
                            background=BackgroundTask(shutil.rmtree, archive.parent, True))

    @v1.get("/documents/files.zip")
    def documents_zip(
        doc: Annotated[list[str], Query()],
        folder: Annotated[list[str], Query()],
        name: str = "documents",
    ) -> FileResponse:
        """The files the documents `doc` were read from, in one zip, each in the `folder` beside
        it (the page's folders of what a question found). A link, not a fetch: the app's own
        window saves it as it saves any download."""
        if len(doc) != len(folder):
            raise HTTPException(400, "each document needs one folder name")
        opened()
        archive = demo.files_zip(list(zip(doc, folder, strict=True)))
        shown = name_part(name[:80], "documents")
        return FileResponse(archive, filename=f"{shown}.zip", media_type="application/zip",
                            background=BackgroundTask(shutil.rmtree, archive.parent, True))

    # Files the server holds -----------------------------------------------------------------

    def ready(file_id: str) -> Session:
        with refused():
            session = demo.session(file_id)
        if not session.pages or (session.extracted is None and session.kept is None):
            raise HTTPException(409, "the file is not ready yet")
        return session

    def page_of(session: Session, index: int) -> RenderedPage:
        page = next((p for p in session.pages if p.index == index), None)
        if page is None:
            raise HTTPException(404, "this page cannot be found")
        return page

    @v1.post("/files", response_model=api.Uploaded)
    async def upload(
        file: UploadFile, modified: Annotated[float | None, Form()] = None
    ) -> dict[str, str]:
        """A file kept on the server -- nothing is read until a job asks. `modified` is the
        file's last change as the browser reads it, in milliseconds."""
        demo.not_in_mail_workspace()
        if modified is not None and not (math.isfinite(modified) and 0 <= modified < 2**53):
            raise HTTPException(400, "the modified time is not valid")
        # ponytail: Starlette spools the whole part to a temp file before this runs, so the
        # limit bounds memory, not disk; a Content-Length check before parsing if that matters.
        content = await file.read(MAX_UPLOAD_BYTES + 1)
        if len(content) > MAX_UPLOAD_BYTES:
            raise HTTPException(413, "the file is too large")
        return await run_in_threadpool(
            kept, file.filename or "document", content,
            modified / 1000 if modified is not None else None)

    def kept(name: str, content: bytes, modified: float | None) -> dict[str, str]:
        with refused():
            doc = demo.add(name, content, modified)
        if demo.already_in([doc]):
            return {"id": doc, "state": "in_space"}  # a build passes it over
        session = demo.sessions.get(doc)
        return {"id": doc, "state": session.state if session else "idle"}

    @v1.delete("/files/{file_id}", response_model=api.Deleted)
    def forget_file(file_id: str) -> dict[str, str]:
        """A file the server holds but the graph does not -- failed, or passed over -- taken
        off the list. Not while it is being read."""
        unbuilt()
        if file_id not in demo.catalog:
            raise HTTPException(404, "this file cannot be found")
        session = demo.sessions.get(file_id)
        if session is not None:
            with session.lock:
                if session.being_read:
                    raise HTTPException(409, "a file being read cannot be removed")
        demo.drop([file_id])
        return {"deleted": file_id}

    @v1.get("/files/{file_id}/pages", response_model=api.Pages)
    def pages(file_id: str) -> dict[str, Any]:
        with refused():
            session = demo.session(file_id)
        prepared = bool(session.pages) and (
            session.extracted is not None or session.kept is not None)
        return {
            "source": session.source.name,
            "format": session.format.value,
            "state": session.state,
            "error": session.error,
            "pending": bool(session.pending) or session.being_read,
            "progress": session.progress.snapshot(),
            "elapsed": elapsed(session.started_at, session.ended_at),
            "sheets": [
                {
                    "index": page.index,
                    "name": page_name(page, session.format),
                    "width": page.width,
                    "height": page.height,
                    "derived": session.derived.get(page.index),
                    "seconds": session.seconds.get(page.index),
                    "pending": page.index in session.pending,
                    "error": session.errors.get(page.index),
                }
                for page in (session.pages if prepared else ())
            ],
        }

    @v1.get("/files/{file_id}/pages/{index}/image")
    def image(file_id: str, index: int) -> Response:
        """The page while its document is read; drawn for the reader, now, after that."""
        with refused():
            if demo.session(file_id).format is DocumentFormat.EML:
                raise LookupError("a message has no pages")
        session = ready(file_id)
        path = session.workspace / f"page-{page_of(session, index).index:02d}.png"
        if path.is_file():
            return FileResponse(path, media_type="image/png")
        with refused():
            return Response(demo.preview(file_id, index), media_type="image/png")

    @v1.get("/files/{file_id}/pages/{index}/crop")
    def crop(file_id: str, index: int, node: str) -> Response:
        """The crop the binding stored for this node -- never a fresh cut of the page."""
        session = ready(file_id)
        if session.kept is not None:
            stored = session.kept.crops.get(node)
            assets = LocalAssetStore(demo.settings.asset_dir)
            picture = read_crop(stored, assets) if stored else None
        else:
            nodes = {n.id: n for n in session.read().nodes}
            found = nodes.get(node)
            if found is None:
                raise HTTPException(404, "this node cannot be found")
            picture = (read_node_crop(crop_holder(found, nodes), asset_store=session.store)
                       if session.store is not None else None)
        if picture is None:
            raise HTTPException(404, "this node has no stored image")
        return Response(picture, media_type=picture_type(picture))

    @v1.get("/files/{file_id}/graph", response_model=api.DocumentGraph)
    def file_graph(file_id: str) -> dict[str, Any]:
        """The file as it was read, as Neo4j records, with the page each node is drawn on."""
        session = ready(file_id)
        if session.kept is not None:  # as the space holds it, outline and all
            return {**session.kept.records, "pages": session.kept.page_of,
                    "crops": list(session.kept.crops)}
        extracted = session.read()
        nodes_by_id = {n.id: n for n in extracted.nodes}
        present = set(nodes_by_id)
        return {
            **graph_records(extracted),
            # Measured before any outline; a node a reading dropped is no longer drawn.
            "pages": {n: p for n, p in session.page_of.items() if n in present},
            "crops": [n.id for n in extracted.nodes if crop_holder(
                n, nodes_by_id).metadata.get(CROP_ASSET_KEY)],
        }

    @v1.get("/files/{file_id}/boxes", response_model=api.Boxes)
    def boxes(file_id: str) -> dict[str, Any]:
        """Where each node is drawn on its page -- what the page shows boxed when a passage
        or a node is pointed at."""
        session = ready(file_id)
        if session.kept is not None:
            return {"boxes": {node: {"page": page, "box": box}
                              for node, (page, box) in session.kept.boxes.items()}}
        with session.lock:
            extracted, cached = session.read(), session.placed
        if cached is not None and cached[0] is extracted:
            placed = cached[1]
        else:
            # Measured outside the lock: a page's answer landing waits for nothing.
            placed = placed_units(extracted, session.pages, session.source)
            with session.lock:
                session.placed = (extracted, placed)
        return {"boxes": {node: {"page": page, "box": box} for node, (page, box) in placed.items()}}

    @v1.get("/files/{file_id}/graph.cypher")
    def file_cypher(file_id: str) -> Response:
        session = ready(file_id)
        return Response(
            records_cypher(session.kept.records, f"// {session.source.name}")
            if session.kept is not None else to_cypher(session.read()),
            media_type="text/plain; charset=utf-8",
            # A Korean file name is not latin-1, which is all a plain header value can hold.
            headers={
                "Content-Disposition": "attachment; filename*=UTF-8''"
                + quote(f"{session.source.stem}.cypher")
            },
        )

    # Questions ------------------------------------------------------------------------------

    def asked(request: api.Question, run: Callable[[GraphRag, str, int], T],
              across: Callable[[GraphRag, str, int], U],
              fuse: Callable[[list[tuple[str, GraphRag, U]], str, int], T]
              ) -> tuple[T, bool, tuple[str, ...]]:
        """A question and how many documents it asks for checked, then `run` on the graph
        space's GraphRAG -- whether it searched by words alone (`GraphRag.text_only`), and what
        it searched for (`GraphRag.last_queries`). Several workspaces named: `across` on each
        one's GraphRAG side by side, and `fuse` of what they gave; the queries are the first
        workspace's, each split beside its own documents' languages."""
        question, documents = validated(request)
        several = list(dict.fromkeys(request.workspaces or []))
        if len(several) < 2:  # one named is asked as `workspace` is
            one = several[0] if several else request.workspace
            rag, side = rag_of(one)
            got, text_only = guarded(
                lambda: tried(rag, side, lambda: run(rag, question, documents)))
            return got, text_only, rag.last_queries(question, turns(request))
        rags = [(ws, *rag_of(ws)) for ws in several]

        def each(ws: str, rag: GraphRag, side: bool) -> tuple[U, bool]:
            try:
                return tried(rag, side, lambda: across(rag, question, documents))
            except GraphNotEmbedded:
                if not side:
                    raise
                return cast(U, []), False  # a workspace beside never embedded finds nothing

        def fused() -> tuple[T, bool]:
            with ThreadPoolExecutor(len(rags)) as pool:  # each workspace searched side by side
                # each in the caller's context: a turn's searches are kept for it (`one_search`)
                done = list(pool.map(lambda r, held: held.run(each, *r), rags,
                                     [contextvars.copy_context() for _ in rags]))
            found = [(ws, rag, got) for (ws, rag, _), (got, _) in zip(rags, done, strict=True)]
            return fuse(found, question, documents), any(text_only for _, text_only in done)
        got, text_only = guarded(fused)
        return got, text_only, rags[0][1].last_queries(question, turns(request))

    def validated(request: api.Question) -> tuple[str, int]:
        """The question as asked and how many documents it asks for; 400 for one that is
        empty, too long, or asks for too few or too many."""
        question = request.question.strip()
        if not question:
            raise HTTPException(400, "the question is empty")
        earlier = (turn.question for turn in request.history)
        if any(len(asked) > MAX_QUESTION_CHARS for asked in (question, *earlier)):
            raise HTTPException(
                400, f"the question is too long -- at most {MAX_QUESTION_CHARS:,} characters"
            )
        documents = (request.documents if request.documents is not None
                     else demo.settings.retrieval_documents)
        if not 1 <= documents <= MAX_DOCUMENTS:
            raise HTTPException(400, f"documents must be between 1 and {MAX_DOCUMENTS}")
        return question, documents

    def turns(request: api.Question) -> list[Turn]:
        """The conversation's earlier turns, as a follow-up is asked after them."""
        return [Turn(turn.question, turn.answer) for turn in request.history]

    def scoped(request: api.Question) -> tuple[frozenset[str] | None, dict[str, Any] | None]:
        """The documents a question is about -- None for all of them -- and the period it was
        kept to (`api.Period`). Each workspace is asked with the same ids: they come from
        content, so one may be in several. A period holding no document keeps to none: every
        document is asked, and the period says so (`kept`)."""
        only = None if request.only is None else frozenset(request.only)
        chosen = request.since is not None or request.until is not None
        asked_in: list[str | None] = [*dict.fromkeys(request.workspaces or [])] or [
            request.workspace]
        # Read by the split the search makes anyway (`GraphRag.question_period`): no call more.
        read = (None if chosen or request.read_period is False
                else rag_of(asked_in[0])[0].question_period(request.question, turns(request)))
        if read is not None and not (request.read_period or read[3]):
            read = None  # the days are what the documents are about, not when they were saved
        if not chosen and read is None:
            return only, None
        since, until = (read[0], read[1]) if read else (request.since, request.until)
        start = datetime.combine(since or date(1900, 1, 1), day_time()).timestamp()
        end = datetime.combine((until or date(2999, 12, 30)) + timedelta(days=1),
                               day_time()).timestamp()
        # ponytail: one id set for every workspace asked; a document dated differently in
        # two workspaces counts as in the period if either says so.
        dated = frozenset().union(*(rag_of(ws)[0].documents_between(start, end)
                                    for ws in asked_in))
        period = {"since": since, "until": until, "said": read[2] if read else None,
                  "kept": bool(dated)}
        if not dated:
            return only, period
        return (dated if only is None else only & dated), period

    def excluded(request: api.Question) -> dict[str, frozenset[str]]:
        """The documents left out of a question, as the search is handed them: nothing when
        none is, so a question without them is asked with no exclusion at all."""
        return {"exclude": frozenset(request.exclude)} if request.exclude else {}

    @v1.post("/scope", response_model=api.Scope, dependencies=[HERE])
    def scope(request: api.ScopeRequest) -> dict[str, Any]:
        """Files and folders on this machine as documents of the graph (`Demo.scope_of`).
        More than MAX_SCOPE_FILES files is a 400."""
        # Here, not at the top: space_jobs loads through state, never before it.
        from graphme.server.space_jobs import TooManyFiles

        try:
            return demo.scope_of(request.paths, space_of=space_of)
        except TooManyFiles as error:
            raise HTTPException(400, str(error)) from error

    def rag_of(workspace: str | None) -> tuple[GraphRag, bool]:
        """The GraphRAG a workspace is asked through, and whether it is one beside the open."""
        side = beside(workspace)
        if side is None:
            opened()
        try:
            if side is None:
                return demo.rag(), False
            with demo.siding:  # two first questions at once make one engine
                return side.rag(), True
        except ValueError as error:  # a key or the graph DB not configured
            raise HTTPException(503, str(error)) from error

    def tried(rag: GraphRag, side: bool, run: Callable[[], T]) -> tuple[T, bool]:
        """`run`, and whether it searched by words alone."""
        try:
            return run(), rag.text_only
        except GraphNotEmbedded:
            # A workspace beside is not embedded again here -- opening it does that -- so
            # what another search model embedded is searched by its words.
            if not side or rag.text_only:
                raise
            rag.text_only = True
            return run(), True

    def guarded(run: Callable[[], tuple[T, bool]]) -> tuple[T, bool]:
        """What a question gave, a failure that is not the graph DB's said as a 502."""
        try:
            return run()
        except (GraphNotEmbedded, Neo4jError, ServiceUnavailable, SessionExpired):
            raise  # the graph DB's, not the model's: the handlers say them (409, 500)
        except Exception as error:  # noqa: BLE001 -- said to the caller, not a crash
            traceback.print_exc(file=sys.stderr)
            # What kind of failure it was; the whole of it, paths and all, is in the log.
            said = f"the question could not be answered ({type(error).__name__}) {IN_LOG}"
            raise HTTPException(502, said) from error

    @v1.post("/search", response_model=api.Found)
    def search(request: api.Question) -> dict[str, Any]:
        """What a question finds -- the passages and the documents linked to theirs, hop by
        hop -- with no answer written."""
        return found_of(request)

    def found_of(request: api.Question) -> dict[str, Any]:
        (only, period), history, exclude = scoped(request), turns(request), excluded(request)
        found, text_only, queries = asked(
            request,
            lambda rag, question, n: rag.find(question, documents=n, history=history, only=only,
                                              **exclude),
            lambda rag, question, n: rag.find(question, documents=n, history=history, only=only,
                                              **exclude),
            lambda each, _, n: find_across([(ws, got) for ws, _, got in each], n,
                                           rrf_k=demo.settings.rrf_k))
        return {"sources": named(request, found), "text_only": text_only,
                "queries": list(queries), "period": period}

    @v1.post("/ask", response_model=api.Answer)
    def ask(request: api.Question, http: Request) -> dict[str, Any] | Response:
        """A question answered from the graph space, with the passages it was answered from.
        With `Accept: text/event-stream`, its stages as they finish (`staged`): `searched`
        (Found), `answered` (Answer, its claims not checked yet), `checked` (Checked), or
        `error` (StreamError) once they began."""
        if "text/event-stream" not in http.headers.get("accept", ""):
            return answer_of(request)
        validated(request)  # turned away as a plain 400 before anything is streamed
        return streamed(lambda said: staged(request, said))

    def answer_of(request: api.Question,
                  shown: Callable[[GraphAnswer], None] | None = None) -> dict[str, Any]:
        """`request` answered; `shown` is handed the answer before its claims are checked."""
        (only, period), history, exclude = scoped(request), turns(request), excluded(request)
        answer, text_only, queries = asked(
            request,
            lambda rag, question, n: rag.ask(question, documents=n, history=history, only=only,
                                             shown=shown, **exclude),
            lambda rag, question, n: rag.read(question, documents=n, history=history, only=only,
                                              **exclude),
            lambda each, question, n: ask_across(each, question, n, rrf_k=demo.settings.rrf_k,
                                                 history=history, shown=shown))
        return {"answer": answer.text, "sources": named(request, answer.sources),
                "queries": list(queries),
                "text_only": text_only, "claims": [asdict(c) for c in answer.claims],
                "checked": answer.checked, "period": period}

    def named(request: api.Question, sources: list[GraphSource]) -> list[dict[str, Any]]:
        """The sources, each naming its workspace: one searched alone is the one asked."""
        alone = (request.workspaces[0] if request.workspaces else request.workspace) or (
            demo.workspaces.active if demo.workspaces is not None else None)
        return [{**asdict(source), "workspace": source.workspace or alone} for source in sources]

    def staged(request: api.Question, said: Said,
               got: dict[str, Any] | None = None) -> tuple[dict[str, Any], dict[str, Any]]:
        """`request` searched and answered side by side, as the page asks `/search` and `/ask`,
        inside one turn (`one_search`): the search runs once and the answer reads the passages
        the search shows. Each stage is said as it finishes -- `searched`, `answered` before
        the claim check, `checked` -- always in that order. `got` is handed what is done as
        it is done (`found`, then `answer`), so a turn whose client left keeps it."""
        got = {} if got is None else got
        pool = ThreadPoolExecutor(2, thread_name_prefix="turn")

        def searched() -> dict[str, Any]:
            got["found"] = found = found_of(request)
            said("searched", api.Found.model_validate(found))
            return found

        def shown(answer: GraphAnswer) -> None:
            written = {"answer": answer.text, "sources": named(request, answer.sources)}
            found = finding.result()  # `searched` said first; its failure stops the answer
            said("answered", api.Answer(**written, queries=found["queries"],
                                        text_only=found["text_only"]))
            got["answer"] = written  # kept once its reader has seen it, never before

        with one_search():  # each stage in a context of its own, the turn's search shared
            finding = pool.submit(contextvars.copy_context().run, searched)
            answering = pool.submit(contextvars.copy_context().run, answer_of, request, shown)
        try:
            found = finding.result()
            got["answer"] = answer = answering.result()
        except Stopped:
            raise  # an answer still being written is not waited for, nor kept
        except Unwanted:
            raise Stopped from None  # the reader left before the answer was asked for
        finally:
            pool.shutdown(wait=False)  # a failed search leaves the answer to stop on its own
        said("checked", api.Checked(claims=answer["claims"], checked=answer["checked"]))
        return found, answer

    # Threads: conversations kept on this computer ----------------------------------------

    def threads_of(workspace: str | None) -> ThreadStore:
        try:
            return demo.threads(workspace)
        except LookupError as error:
            raise HTTPException(404, f"no workspace {workspace!r}") from error

    def thread_of(thread_id: str) -> tuple[ThreadStore, api.Thread]:
        try:
            store = demo.thread_store(thread_id)
            return store, store.get(thread_id)
        except KeyError as error:
            raise HTTPException(404, "this conversation cannot be found") from error

    @v1.get("/threads", response_model=list[api.ThreadSummary])
    def threads(workspace: str | None = None, every: bool = False) -> list[api.ThreadSummary]:
        """The conversations kept for `workspace` (the open one when not given, with those asking
        every workspace), the latest changed first; a file that cannot be read is left out.
        `every`: each workspace's and the universe's, each naming its workspace."""
        if every and demo.workspaces is not None:
            return [t.model_copy(update={"workspace": ws})
                    for ws in [UNIVERSE, *(i["id"] for i in demo.workspaces.listed()["items"])]
                    for t in threads_of(ws).list()]
        listed = threads_of(workspace).list()
        if workspace is None and demo.workspaces is not None:
            listed = sorted([*listed, *threads_of(UNIVERSE).list()],
                            key=lambda t: t.updated_at, reverse=True)
        return listed

    @v1.post("/threads", response_model=api.Thread, dependencies=[HERE])
    def thread_create(body: api.NewThread) -> api.Thread:
        """A conversation begun, with no turns: every turn asks `workspace` (the open one when
        not given) about the documents `scope` names (every one when None)."""
        workspace = body.workspace or (
            UNIVERSE if demo.workspaces is not None and demo.workspaces.listed()["universe"]
            else demo.settings.workspace)
        return threads_of(workspace).create(body.scope, workspace)

    @v1.get("/threads/{thread_id}", response_model=api.Thread)
    def thread(thread_id: str) -> api.Thread:
        return thread_of(thread_id)[1]

    @v1.patch("/threads/{thread_id}", response_model=api.Thread, dependencies=[HERE])
    def thread_change(thread_id: str, body: api.ThreadPatch) -> api.Thread:
        """A conversation renamed, or its scope replaced for the turns after."""
        store, _ = thread_of(thread_id)
        return store.patch(thread_id, title=body.title, scope=body.scope,
                           scope_given="scope" in body.model_fields_set)

    @v1.delete("/threads/{thread_id}", response_model=api.Deleted, dependencies=[HERE])
    def thread_delete(thread_id: str) -> dict[str, str]:
        store, _ = thread_of(thread_id)
        store.delete(thread_id)
        return {"deleted": thread_id}

    @v1.post("/threads/{thread_id}/turns", response_model=api.ThreadTurn,
             dependencies=[HERE])
    def thread_turn(thread_id: str, body: api.TurnRequest,
                    http: Request) -> api.ThreadTurn | Response:
        """A question asked in a conversation: after its earlier turns, about its scope, in its
        workspace. Its stages are streamed as `/ask`'s are, then `saved` (ThreadTurn) once the
        turn is kept -- one that failed is kept too, saying why. With `Accept:
        application/json`, the finished turn alone."""
        store, kept = thread_of(thread_id)
        request = question_of(kept, body)
        if kept.workspace == UNIVERSE and demo.workspaces is not None:  # every workspace at once
            request = request.model_copy(update={"workspace": None, "workspaces": [
                item["id"] for item in demo.workspaces.listed()["items"]]})
        validated(request)  # turned away as a plain 400 before anything is streamed

        def turn(said: Said) -> api.ThreadTurn:
            made = api.ThreadTurn(question=request.question.strip(), scope=kept.scope,
                                  exclude=body.exclude or None, stamp=body.stamp,
                                  documents=body.documents, asked_at=time.time())
            got: dict[str, Any] = {}
            try:
                with one_search():  # the scope's lookup and the turn's search are one turn's
                    # Looked up as the turn's search looks it up (`GraphRag._found`): once.
                    made.scope = store.rescoped(
                        kept, body.exclude, lambda ids: rag_of(
                            None if kept.workspace == UNIVERSE else kept.workspace)[0].current(ids))
                    staged(request, said, got)
            except Stopped:
                store.keep_turn(thread_id, made, got)  # the client left: kept, not said
                raise
            except Exception as error:
                made.error = told(error)
                if store.keep_turn(thread_id, made, got):
                    said("saved", made)
                raise  # the failure said, never the deletion in its place
            if not store.keep_turn(thread_id, made, got):
                raise HTTPException(404, THREAD_DELETED)
            said("saved", made)
            return made

        accept = http.headers.get("accept", "")
        if "application/json" in accept and "text/event-stream" not in accept:
            return turn(lambda _name, _data: None)
        return streamed(turn)

    # Jobs -----------------------------------------------------------------------------------

    def job_of(job_id: str) -> CorpusBuild | ExportJob:
        job = demo.jobs.get(job_id)
        if job is None:
            raise HTTPException(404, "this job cannot be found")
        return job

    def dump_ready(job: ExportJob) -> bool:
        """A dump done, and the latest export: the next one writes over its file."""
        return (job is demo.export and job.kind == "dump" and job.state == "done"
                and demo.dump_path.is_file())

    def said(job: CorpusBuild | ExportJob) -> dict[str, Any]:
        if isinstance(job, ExportJob):
            return {**asdict(job), "dump_ready": dump_ready(job)}
        return {**asdict(job), "elapsed": elapsed(job.started_at, job.ended_at)}

    def started(job: CorpusBuild | ExportJob, response: Response) -> dict[str, Any]:
        response.headers["Location"] = f"/v1/jobs/{job.id}"
        return said(job)

    def held(files: list[str]) -> list[str]:
        known = [file for file in files if file in demo.catalog]
        if not known:
            raise HTTPException(400, "no file to read -- POST /v1/files first")
        return known

    @v1.post("/jobs/build", status_code=202, response_model=api.BuildState)
    def build(request: api.BuildRequest, response: Response) -> dict[str, Any]:
        """Files uploaded, or a folder on the server's machine, read and built into the graph
        space, then embedded. A folder is read with the server's own rights: the key is what
        grants them."""
        demo.not_in_mail_workspace()
        if request.folder or request.paths:
            given = [request.folder] if request.folder else request.paths
            wheres: list[Path] = []
            for each in given:
                try:
                    where = Path(each).expanduser().resolve()
                    if not (where.is_dir() if request.folder else where.exists()):
                        raise HTTPException(400, f"not found: {where}")
                except (ValueError, OSError) as error:  # a NUL in the name, one it may not read
                    raise HTTPException(400, f"cannot be read: {each}") from error
                wheres.append(where)

            def walk(build: CorpusBuild, arrive: Callable[[str], None],
                     stopped: Callable[[], bool]) -> None:
                # Walked once the build has started, never inside the request: Box Drive lists
                # a folder by asking Box, and a large one takes minutes. Each document is read
                # as it is found; one folder that will not list is passed over and said.
                skipped: list[Path] = []
                for where in wheres:
                    if stopped():
                        break
                    before = build.looked

                    def counted(n: int, before: int = before) -> None:
                        build.looked = before + n

                    documents_at(where, skipped=skipped, on_found=counted, stopped=stopped,
                                 on_document=lambda path: arrive(demo.open_path(str(path))))
                build.failed += [f"{p.name}: the folder did not list in time -- not read"
                                 for p in skipped]

            source = str(wheres[0]) if request.folder else ", ".join(w.name for w in wheres)
            return started(demo.build_corpus([], source, embed=request.embed, walk=walk),
                           response)
        return started(demo.build_corpus(held(request.files), "", embed=request.embed), response)

    @v1.post("/jobs/read", status_code=202, response_model=api.BuildState)
    def read(request: api.ReadRequest, response: Response) -> dict[str, Any]:
        """Files read the way a build reads them -- pages, outline, captions -- and not put in
        the graph space: what `GET /v1/files/{id}/graph` then shows."""
        return started(demo.build_corpus(held(request.files), "", put=False), response)

    @v1.post("/jobs/embed", status_code=202, response_model=api.BuildState)
    def embed(response: Response) -> dict[str, Any]:
        """The passages of every document not embedded yet, cut and embedded."""
        return started(demo.start_embed(), response)

    @v1.post("/jobs/dump", status_code=202, response_model=api.ExportJob)
    def dump(response: Response, request: api.ExportRequest | None = None) -> dict[str, Any]:
        """A `.dump` for Aura's Import Database or Neo4j Desktop (`GET /v1/jobs/{id}/file`)."""
        docs = chosen(request.docs if request else None)
        return started(demo.start_export("dump", docs), response)

    @v1.post("/jobs/aura-upload", status_code=202, response_model=api.ExportJob)
    def aura_upload(request: api.AuraUpload, response: Response) -> dict[str, Any]:
        """The space pushed to an Aura instance with `neo4j-admin database upload`, replacing
        what it held. It leaves this machine, so only when confirmed."""
        uri = request.uri.strip()
        user = request.user.strip() or "neo4j"
        if not AURA_URI.match(uri):
            raise HTTPException(400, "an Aura address looks like neo4j+s://<id>.databases.neo4j.io")
        if not request.password:
            raise HTTPException(400, "the Aura password is required")
        if not request.confirm:
            raise HTTPException(400, "confirm that the data leaves for Neo4j's cloud")
        aura = {"uri": uri, "user": user, "password": request.password}
        return started(demo.start_export("aura-upload", chosen(request.docs), aura), response)

    @v1.get("/jobs", response_model=list[api.Job])
    def jobs() -> list[dict[str, Any]]:
        """Every job since this start, newest first."""
        return [said(job) for job in reversed(list(demo.jobs.values()))]

    @v1.get("/jobs/{job_id}", response_model=api.Job)
    def job(job_id: str) -> dict[str, Any]:
        return said(job_of(job_id))

    @v1.post("/jobs/{job_id}/cancel", response_model=api.Job)
    def cancel(job_id: str) -> dict[str, Any]:
        """A build or a reading stopped: what is already in the graph stays and is made
        searchable, the rest is passed over. A model call already sent finishes on its own;
        its answer is not used. Any other job: 409."""
        return said(demo.cancel(job_of(job_id)))

    @v1.get("/jobs/{job_id}/file")
    def job_file(job_id: str) -> FileResponse:
        found = job_of(job_id)
        if not isinstance(found, ExportJob) or not dump_ready(found):
            raise HTTPException(404, "this job has no dump -- not made yet, or an older one")
        return FileResponse(demo.dump_path, filename="neo4j.dump")

    if extra is not None:
        v1.include_router(extra)
    app.include_router(v1)

    # The web app: its built files, and its page for any other path -- the app routes itself.
    if web is not None and (web / "assets").is_dir():
        app.mount("/assets", StaticFiles(directory=web / "assets"), name="assets")

    @app.get("/{path:path}", include_in_schema=False)
    def page(path: str) -> Response:
        if path == "v1" or path.startswith("v1/"):
            raise HTTPException(404, "no such API path")
        if web is None:
            if path:
                raise HTTPException(404, "running without the web app -- the API is at /docs")
            return RedirectResponse("/docs")
        if path and "\x00" not in path:  # a NUL byte is no file name; the page answers it
            served = (web / path).resolve()
            if served.is_file() and served.is_relative_to(web.resolve()):
                return FileResponse(served)
        if not (web / "index.html").is_file():
            return HTMLResponse(NOT_BUILT, status_code=503)
        # Asked again each time, so a page never runs with files older than itself.
        return FileResponse(web / "index.html", headers={"Cache-Control": "no-cache"})

    return app


NOT_BUILT = """<!doctype html><meta charset="utf-8"><title>Not built</title>
<body style="font:15px/1.6 system-ui;padding:40px;max-width:560px">
<h2>The web app is not built</h2>
<p><code>cd frontend &amp;&amp; npm ci &amp;&amp; npm run build</code>, then reload this
page.</p>"""


def make_demo(settings: Settings, *, scratch: bool = False) -> Demo:
    """The server's state, drawing pages through the browser; its files under `data_dir`, or
    with `scratch` in a temporary folder of its own."""
    # ponytail: one folder for every server on this data_dir, no lock -- two running at once
    # share (and can overwrite) its uploads; a folder per process if that is wanted.
    root = None if scratch else settings.data_dir.resolve() / "server"
    return Demo(settings, create_page_renderer(settings), root=root)


def openapi() -> str:
    """The API's contract as JSON: what `npm run api` makes the web app's types from."""
    demo = make_demo(Settings(profile="test", embedding_provider="hash"), scratch=True)
    # ASCII: printed into whatever a shell writes (Windows' console code page), it still parses
    # to the same contract.
    return json.dumps(create_app(demo).openapi(), indent=1)


def serve(settings: Settings, *, host: str, port: int, web: Path | None) -> None:
    """The server on `host`:`port` until it is stopped, its files under `data_dir`, with the
    web app built in `web` -- by default the checkout's, when there is one."""
    import uvicorn

    logging.basicConfig(level=logging.INFO, format="%(message)s")
    preflight_behind(settings)
    demo = make_demo(settings)
    demo.search_models.ensure_chosen()
    if web is None:
        web = default_web()
    uvicorn.run(create_app(demo, web=web), host=host, port=port, log_level="info")
