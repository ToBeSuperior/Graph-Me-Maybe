from __future__ import annotations

import logging
import tempfile
import threading
from collections.abc import Iterator
from contextlib import AbstractContextManager, contextmanager
from hashlib import sha1
from pathlib import Path
from typing import Any

import httpx
import neo4j

from graphme import model_endpoint
from graphme.adapters import chat, subscription
from graphme.adapters.chat import Endpoint
from graphme.adapters.embedding import KeptVectors, OpenAIBatchEmbeddings
from graphme.adapters.export.neo4j_admin import LocalNeo4jAdmin
from graphme.adapters.extractors.docx import DocxExtractor
from graphme.adapters.extractors.excel import ExcelExtractor
from graphme.adapters.extractors.mail import MailExtractor
from graphme.adapters.extractors.pdf import PDFExtractor
from graphme.adapters.extractors.powerpoint import PowerPointExtractor
from graphme.adapters.local_models import LocalModels
from graphme.adapters.rendering.browser_office import BrowserOfficeRenderer
from graphme.adapters.rendering.hwp_print import HWP_SUFFIXES, HwpPrinter, as_original
from graphme.adapters.rendering.page_renderer import PageRenderer
from graphme.adapters.rendering.visual_binding import RenderedVisualBinder
from graphme.adapters.storage.assets import LocalAssetStore
from graphme.adapters.storage.graph_rag import GraphRag
from graphme.adapters.storage.local_neo4j import USER, ensure_local_neo4j, install, stop_graph
from graphme.adapters.storage.local_neo4j import password as neo4j_password
from graphme.adapters.storage.neo4j_space import Neo4jGraphSpace
from graphme.adapters.storage.workspace_move import move_home_graph
from graphme.adapters.subscription import Gateway
from graphme.adapters.vision.chat_completions import ChatCompletionsVLMAdapter
from graphme.adapters.vision.hierarchy_scope import RenderedHierarchyScopeProvider
from graphme.adapters.vision.text_grouping import RenderedUnitGrouper
from graphme.application.corpus_build import BuildReport, StepListener, build_graph
from graphme.application.document_graph import DocumentGraphBuilder
from graphme.application.embedded_documents import unpack_embedded
from graphme.application.ingest import documents_at, format_of
from graphme.application.page_enrichment import RenderedPageEnricher
from graphme.application.page_readings import PageReadings
from graphme.application.progress import Progress
from graphme.config import Settings, app_home, load_settings
from graphme.domain.enums import DocumentFormat
from graphme.domain.ids import canonical_json
from graphme.domain.models import ExtractedDocument
from graphme.ports.vision import VisionProvider

_log = logging.getLogger(__name__)


def chat_endpoint(settings: Settings) -> Endpoint:
    """Where every chat call of these settings goes, with its key -- checked first."""
    _require_chat_key(settings)
    wire = model_endpoint.PROVIDERS[settings.provider].wire
    if settings.provider == "subscription":  # the child's own address and key, at each call
        if not settings.subscription_accepted:
            raise ValueError(SUBSCRIPTION_NOT_ACCEPTED)
        gateway = subscription_gateway(settings)
        # Started by the first model call, not here: a search makes an endpoint and may call
        # no model at all. A missing program is still said at once.
        if not gateway.installed():
            raise LookupError("the subscription gateway is not installed -- install it in Keys "
                              "and model")
        # A stand-in per home: the child's real port changes with each start.
        stand_in = f"http://127.0.0.1/gateway-{sha1(str(gateway.root).encode()).hexdigest()[:8]}/v1"
        chat.RESTARTS[stand_in] = gateway.serve
        return Endpoint(wire, stand_in, settings.model, None)
    return Endpoint(wire, settings.base_url, settings.model, settings.api_key)


def _require_chat_key(settings: Settings) -> None:
    """A hosted provider refuses every call without its key: said before the first one."""
    if (model_endpoint.KEY_REQUIRED and settings.api_key is None
            and settings.provider != "subscription"):
        key_env = model_endpoint.PROVIDERS[settings.provider].key_env
        raise ValueError(
            f"{key_env} is required (GRAPHME_PROVIDER={settings.provider}) -- "
            "put it in the app's Manage › Keys and model")


_local_models: dict[Path, LocalModels] = {}
_local_lock = threading.Lock()


def local_models(root: Path) -> LocalModels:
    """The one `LocalModels` of a home in this process: it holds the servers it started."""
    with _local_lock:
        return _local_models.setdefault(root, LocalModels(root))


def stop_local_models() -> None:
    """Every search model server this process started, stopped."""
    with _local_lock:
        homes = list(_local_models.values())
    for models in homes:
        models.stop_all()
    subscription.stop_all()


_subscriptions: dict[Path, Gateway] = {}


SUBSCRIPTION_NOT_ACCEPTED = (
    "subscription accounts need your acknowledgement first -- read and accept what they mean in "
    "the app's Manage › Keys and model (GRAPHME_SUBSCRIPTION_ACCEPTED), then try again")


def subscription_gateway(settings: Settings) -> Gateway:
    """The one `Gateway` of the home these settings run on, in `<home>/subscription`."""
    root = (settings.local_models or app_home()) / "subscription"
    with _local_lock:
        return _subscriptions.setdefault(root, Gateway(root))


def subscription_gap(settings: Settings) -> str:
    """What stops subscription accounts from answering, without starting anything: not
    accepted, not installed, or no account signed in; '' when none of these."""
    if not settings.subscription_accepted:
        return SUBSCRIPTION_NOT_ACCEPTED
    gateway = subscription_gateway(settings)
    if not gateway.installed():
        return "the subscription gateway is not installed -- install it in Keys and model"
    if not gateway.accounts():
        return "no subscription account is signed in -- sign one in in Keys and model"
    return ""


def create_embedder(settings: Settings) -> OpenAIBatchEmbeddings:
    """The provider text embedding the graph space is searched by, at the embedder's own
    address and with its own key."""
    row = model_endpoint.EMBEDDERS.get(settings.embedding_provider)
    if row is None:
        raise ValueError(
            f"GRAPHME_EMBEDDING_PROVIDER={settings.embedding_provider} has no provider "
            "embedder to embed or search with"
        )
    if row.model_file is not None:  # run on this machine: no key, its own server's address
        return OpenAIBatchEmbeddings(
            model=settings.embedding_model, api_key="local",
            base_url=local_models(settings.local_models or settings.data_dir).serve(
                row.model_file),
            query_prefix=row.query_prefix, max_retries=5,
        )
    if settings.embedding_key is None:
        hint = (
            "; Anthropic has no embeddings -- or set it to gemini with GEMINI_API_KEY"
            if settings.provider == "anthropic" and settings.embedding_provider == "openai"
            else ""
        )
        raise ValueError(
            f"{row.key_env} is required to embed or search "
            f"(GRAPHME_EMBEDDING_PROVIDER={settings.embedding_provider}{hint}) -- "
            "put it in the app's Manage › Keys and model"
        )
    return OpenAIBatchEmbeddings(
        model=settings.embedding_model,
        api_key=settings.embedding_key,
        base_url=row.base_url,
        query_prefix=row.query_prefix,
        max_retries=5,
    )


def create_vision(
    settings: Settings, client: httpx.Client, *,
    limiter: AbstractContextManager[Any] | None = None,
) -> ChatCompletionsVLMAdapter:
    """The page-reading model: one adapter shape for every pass that reads a page. `limiter`
    is held around each of its requests, for a caller reading several documents at once."""
    endpoint = chat_endpoint(settings)
    return ChatCompletionsVLMAdapter(
        base_url=endpoint.base_url, model=endpoint.model, client=client,
        api_key=endpoint.key, wire=endpoint.wire, limiter=limiter,
    )


def create_browser_renderer(settings: Settings) -> BrowserOfficeRenderer:
    """PDF rasterises directly; every OOXML format goes through the browser bundle."""
    return BrowserOfficeRenderer(
        viewer_directory=settings.viewer_directory,
        chrome_executable=settings.chrome_executable,
        timeout_seconds=settings.render_timeout_seconds,
    )


def create_page_renderer(settings: Settings) -> PageRenderer:
    """Every format's pages: PDF rastered, OOXML through the browser bundle, a Hangul document
    printed to PDF by the same bundle first."""
    return PageRenderer(
        browser=create_browser_renderer(settings),
        printer=HwpPrinter(viewer_directory=settings.viewer_directory,
                           chrome_executable=settings.chrome_executable,
                           timeout_seconds=settings.render_timeout_seconds))


def read_document(graph: DocumentGraphBuilder, renderer: PageRenderer, source: Path
                  ) -> ExtractedDocument:
    """One file into its graph; a Hangul document read from its print, recorded as itself."""
    if source.suffix.lower() not in HWP_SUFFIXES:
        return graph.build(source, format_of(source))
    with tempfile.TemporaryDirectory(prefix="graphme-print-") as folder:
        printed = renderer.printed(source, Path(folder))
        return as_original(graph.build(printed, format_of(source)), source)


def graph_parts(
    settings: Settings,
    *,
    renderer: Any,
    vision: VisionProvider,
    assets: Any,
    workers: int = 1,
    progress: Progress | None = None,
    readings: PageReadings | None = None,
) -> dict[str, Any]:
    """What turning a document into its graph needs, wired one way for every caller.

    The outline is read off the page, and with it the figures, the paragraphs before the
    outline and, after it, what visuals show and which documents the pages name.
    `workers` is how many pages are asked at once; `progress` counts every question asked;
    `readings` keeps what each page was answered, so a page that did not change is not asked
    again.
    """
    return {
        "extractors": {
            DocumentFormat.XLSX: ExcelExtractor(asset_store=assets),
            # A page that is a picture of a page is read by the page-reading model.
            DocumentFormat.PDF: PDFExtractor(
                asset_store=assets, read_scan=vision.read_scanned_page,
                check_table=vision.is_a_table, workers=workers),
            DocumentFormat.PPTX: PowerPointExtractor(asset_store=assets),
            DocumentFormat.DOCX: DocxExtractor(asset_store=assets),
            DocumentFormat.EML: MailExtractor(),
        },
        "visual_binder": RenderedVisualBinder(renderer=renderer, asset_store=assets),
        "hierarchy_provider": RenderedHierarchyScopeProvider(
            renderer=renderer,
            vision=vision,
            asset_store=assets,
            readings=settings.hierarchy_readings,
            workers=workers,
            progress=progress,
            kept=readings,
        ),
        # Between the figures and the outline: what a figure swallowed is not a paragraph,
        # and an outline drawn over half a paragraph places half a paragraph.
        "unit_grouper": RenderedUnitGrouper(
            renderer=renderer, vision=vision, workers=workers, progress=progress,
            readings=readings),
        # Captions and named documents are read off the same rendering the outline is. A
        # named document stands as an empty node; which indexed document it is is said across
        # the corpus (`application/corpus_links.py`), whatever order they arrive in.
        "enricher": RenderedPageEnricher(
            renderer=renderer, vision=vision, asset_store=assets,
            workers=workers, progress=progress, readings=readings,
        ),
    }


def create_graph_builder(settings: Settings, **parts: Any) -> DocumentGraphBuilder:
    """A document into its graph -- the same reading the space and the demo get."""
    return DocumentGraphBuilder(**graph_parts(settings, **parts))


def create_graph_space(settings: Settings) -> Neo4jGraphSpace:
    """The one graph every document of a corpus is put in: the installed app's own Neo4j --
    started, and fetched first if need be -- or the one GRAPHME_NEO4J_URI names; held to the
    workspace `settings.workspace` names. Every workspace is in the home's one Neo4j."""
    if settings.local_neo4j is not None:
        uri = ensure_local_neo4j(settings.local_neo4j,
                                 (settings.neo4j_heap, settings.neo4j_pagecache))
        settings = settings.model_copy(update={
            "neo4j_uri": uri, "neo4j_user": USER,
            "neo4j_password": neo4j_password(settings.local_neo4j)})
    space = Neo4jGraphSpace.from_settings(settings)
    # A graph from before workspaces is the default workspace's, before anything reads it.
    move_home_graph(space.driver)
    return space


@contextmanager
def workspace_folder_graph(settings: Settings, folder: Path) -> Iterator[neo4j.Driver]:
    """The graph a workspace kept in its own folder before every workspace was in the home's
    one Neo4j (`folder/neo4j-data`), started once to be read and stopped after."""
    assert settings.local_neo4j is not None
    try:
        uri = ensure_local_neo4j(settings.local_neo4j,
                                 (settings.neo4j_heap, settings.neo4j_pagecache), graph=folder)
        secret = neo4j_password(folder)
        driver = neo4j.GraphDatabase.driver(uri, auth=(USER, secret) if secret else None,
                                            notifications_min_severity="OFF")
        try:
            driver.verify_connectivity()
            yield driver
        finally:
            driver.close()
    finally:
        stop_graph(folder)


def create_neo4j_admin(settings: Settings) -> LocalNeo4jAdmin:
    """`neo4j-admin` for a `.dump` and an Aura upload, from the app's own Neo4j -- fetched
    into the app's home first if it is not there (a checkout's export)."""
    return LocalNeo4jAdmin(install(settings.local_neo4j or app_home()))


def create_graph_rag(
    settings: Settings, space: Neo4jGraphSpace, *, client: httpx.Client | None = None
) -> GraphRag:
    """Questions over the graph space, on its own connection: the embedder's vectors to find
    passages by, and the same model endpoint every other call goes to for the answer."""
    embedder = KeptVectors(create_embedder(settings), settings.readings_dir / "passages",
                           model=settings.embedding_model,
                           address=settings.embedding_address,
                           dimensions=settings.embedding_dimensions)
    return GraphRag(
        space,
        embedder=embedder,
        endpoint=chat_endpoint(settings),
        client=client or httpx.Client(timeout=600.0),
        model=settings.embedding_model,
        dimensions=settings.embedding_dimensions,
        relevance_floor=settings.relevance_floor,
        dense_weight=settings.hybrid_dense_weight,
        rrf_k=settings.rrf_k,
        link_discount=settings.link_discount,
        assets=LocalAssetStore(settings.asset_dir),
        scope=space.scope,
        check_answers=settings.check_answers,
    )


def page_readings(settings: Settings) -> PageReadings:
    """What each page was answered, kept in the workspace's folder for this provider, model and
    number of readings a page takes: another of any reads every page afresh."""
    # The model named, not the endpoint: no key is asked for before the first call needs it.
    return PageReadings(settings.readings_dir, salt=canonical_json(
        [settings.provider, settings.model, settings.hierarchy_readings]))


def corpus_graph_builder(settings: Settings, client: httpx.Client,
                         renderer: PageRenderer | None = None) -> DocumentGraphBuilder:
    """The graph builder every document of a corpus is read with: rendered, its outline and
    paragraphs read off the page, its visuals described."""
    return create_graph_builder(
        settings,
        renderer=renderer or create_page_renderer(settings),
        vision=create_vision(settings, client),
        assets=LocalAssetStore(settings.asset_dir),
        readings=page_readings(settings),
    )


def build_corpus_graph(
    path: Path,
    *,
    client: httpx.Client,
    settings: Settings | None = None,
    on_step: StepListener | None = None,
    again: bool = False,
    space: Neo4jGraphSpace | None = None,
) -> BuildReport:
    """Every document at a path -- a folder's, or one file -- read in full, put in the graph
    space, and joined there.

    The graph only: nothing is embedded here, so a corpus is built without an embedding
    provider, and what retrieval needs is added to the space on its own afterwards. A
    `space` passed in is the caller's to close.
    """
    settings = settings or load_settings()
    documents = documents_at(path)
    renderer = create_page_renderer(settings)
    graph = corpus_graph_builder(settings, client, renderer)
    own = space is None
    space = space if space is not None else create_graph_space(settings)
    try:
        return build_graph(
            unpack_embedded(documents, settings.data_dir / "embedded"),
            process=lambda source: read_document(graph, renderer, source),
            space=space,
            on_step=on_step,
            again=again,
            readings=page_readings(settings),
        )
    finally:
        if own:
            space.close()
