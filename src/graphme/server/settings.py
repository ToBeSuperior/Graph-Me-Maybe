"""The keys and model the server runs with, as the settings page shows and changes them:
a secret only as set or not, a change tried before it is written to `.env`."""
from __future__ import annotations

import logging
import os
import threading
import urllib.error
import urllib.request
from collections.abc import Callable
from pathlib import Path
from typing import Any
from urllib.parse import urlsplit

from fastapi import Request

from graphme import context_menu, model_endpoint, runtime
from graphme.adapters.chat import auth_headers
from graphme.adapters.local_models import LocalModels
from graphme.config import ENV_FIELDS, LOOPBACK, Settings, app_home, read_dotenv, read_yaml
from graphme.server.jobs import BUILDING, Busy
from graphme.server.state import Demo


def _models(base_url: str, headers: dict[str, str]) -> str | None:
    """Why `base_url` would not serve these credentials -- "refused" or "unreachable" -- or
    None. Asks only for the model list: nothing is called, nothing is billed."""
    request = urllib.request.Request(f"{base_url}/models", headers=headers)
    try:
        urllib.request.urlopen(request, timeout=10).close()
    except urllib.error.HTTPError as error:
        return "refused" if error.code in (401, 403) else None
    except OSError:
        return "unreachable"
    return None


_CHOICES = (
    ("GRAPHME_PROVIDER", False),
    ("GRAPHME_EMBEDDING_PROVIDER", False),
    ("GRAPHME_MODEL_BASE_URL", False),
    ("GRAPHME_MODEL", False),
    ("GRAPHME_SUBSCRIPTION_ACCEPTED", False),
    ("GRAPHME_HIERARCHY_READINGS", False),
    ("GRAPHME_CHECK_ANSWERS", False),
    ("GRAPHME_PREVIEW_CACHE_MB", False),
    ("GRAPHME_BOX_CLIENT_ID", False),
    ("GRAPHME_BOX_CLIENT_SECRET", True),
)


def _any_key() -> set[str]:
    """Every provider's and embedder's key: a save switching provider brings the new one's."""
    return {row.key_env for row in model_endpoint.PROVIDERS.values()} | {
        row.key_env for row in model_endpoint.EMBEDDERS.values() if row.key_env}


def _choices(env: str) -> dict[str, str] | None:
    """What a provider setting can be, each with the key variable it reads -- so the page shows
    the chosen one's key at once, saved with the switch."""
    if env == "GRAPHME_PROVIDER":
        return {name: row.key_env for name, row in model_endpoint.PROVIDERS.items()}
    if env == "GRAPHME_EMBEDDING_PROVIDER":
        return {name: row.key_env for name, row in model_endpoint.EMBEDDERS.items()}
    return None


def editable(settings: Settings) -> tuple[tuple[str, bool], ...]:
    """What the settings page can change: the chosen provider's key, the embedder's key when
    it is another variable, and what the model is asked. Neo4j is not -- the server starts its
    own, and Aura is asked for only when exporting."""
    keys = [] if settings.provider == "subscription" else [
        model_endpoint.PROVIDERS[settings.provider].key_env]  # its key is the child's own
    if (row := model_endpoint.EMBEDDERS.get(settings.embedding_provider)) and row.key_env and \
            row.key_env not in keys:
        keys.append(row.key_env)
    return (*((key, True) for key in keys), *_CHOICES)


def _field(settings: Settings, env: str) -> str:
    """The settings field a variable fills: a key by the row that names it, the rest by
    `ENV_FIELDS`."""
    row = model_endpoint.EMBEDDERS.get(settings.embedding_provider)
    if row is not None and row.key_env and env == row.key_env:
        return "embedding_key"
    if env == model_endpoint.PROVIDERS[settings.provider].key_env:
        return "api_key"
    return ENV_FIELDS[env]


def home_of(settings: Settings) -> Path:
    """The app home the server runs on, as its settings name it (`.env` included) -- a
    checkout's own home, not the installed app's."""
    return settings.local_models or app_home()


def described(settings: Settings) -> dict[str, Any]:
    fields = []
    for env, secret in editable(settings):
        value = getattr(settings, _field(settings, env))
        text = None if value is None else str(value)
        fields.append({"env": env, "secret": secret, "set": bool(text),
                       "value": None if secret else text,
                       "hint": text[-4:] if secret and text and len(text) > 8 else None,
                       **({"choices": choices} if (choices := _choices(env)) else {})})
    if menu := context_menu.setting(home_of(settings)):  # not in .env: whether it is there
        fields.append(menu)
    return {"endpoint": settings.provider, "fields": fields, "problems": preflight(settings)}


def from_here(request: Request) -> bool:
    """A request this machine's page sent: to a loopback host (not a name rebound to it), and,
    when the browser says where from, from a loopback page."""
    host = urlsplit(f"//{request.headers.get('host', '')}").hostname or ""
    origin = request.headers.get("origin")
    return host in LOOPBACK and (origin is None or urlsplit(origin).hostname in LOOPBACK)


def _pinned(env_file: Path, names: set[str]) -> list[str]:
    """Which of `names` are set where this page cannot clear them: the shell, or the
    GRAPHME_CONFIG file."""
    pinned = sorted(name for name in names if os.environ.get(name))
    config = {**read_dotenv(env_file), **os.environ}.get("GRAPHME_CONFIG")
    try:
        written = read_yaml(Path(config).expanduser()) if config else {}
    except (OSError, ValueError):
        written = {}  # an unreadable file is refused when the settings are read
    return pinned + sorted(f"{name} (GRAPHME_CONFIG)" for name in names
                           if name not in pinned and written.get(ENV_FIELDS[name]))


def changed(
    demo: Demo,
    values: dict[str, str],
    env_file: Path,
    load: Callable[[dict[str, str]], Settings],
) -> Settings:
    """`values` tried, written to `env_file` and taken up by `demo` at once; the settings it
    runs with now. `load` reads settings from a set of variables, as the server started with
    them. Refused with `ValueError` -- nothing written -- for a name the page cannot change, a
    value that does not hold, or a key its server turns away; `Busy` while a build runs."""
    if demo.build.state in BUILDING:
        raise Busy("settings cannot change while a graph is being built")
    values = {k: v.strip() for k, v in values.items() if v.strip()}
    unknown = sorted(set(values) - _any_key() - {env for env, _ in _CHOICES})
    if unknown or any("\n" in v or "\r" in v for v in values.values()):
        raise ValueError(
            f"these settings cannot be changed: {', '.join(unknown) or 'a line break'}")
    if over := sorted(set(values) & set(os.environ)):
        raise ValueError(f"the environment variables {', '.join(over)} take precedence over"
                         " .env -- unset them in the shell and restart the server")
    dropped: set[str] = set()
    if values.get("GRAPHME_PROVIDER", demo.settings.provider) != demo.settings.provider:
        # The old provider's address and model would take the new provider's key there.
        dropped = {"GRAPHME_MODEL_BASE_URL", "GRAPHME_MODEL"} - set(values)
        if pinned := _pinned(env_file, dropped):
            raise ValueError(f"{', '.join(pinned)} is pinned to the previous provider's value "
                             "-- remove it and restart the server")
    stored = {k: v for k, v in read_dotenv(env_file).items() if k not in dropped}
    try:
        new = load({**stored, **os.environ, **values})
    except ValueError as error:
        raise ValueError(f"a setting is not valid: {error}") from error
    if new.provider == "subscription" and not new.subscription_accepted:
        raise Busy("subscription accounts need your acknowledgement first -- accept what they "
                   "mean (GRAPHME_SUBSCRIPTION_ACCEPTED) before choosing them")
    chat_key = model_endpoint.PROVIDERS[new.provider].key_env
    embed_row = model_endpoint.EMBEDDERS.get(new.embedding_provider)
    chat_headers = auth_headers(model_endpoint.PROVIDERS[new.provider].wire, new.api_key)
    checks: list[tuple[str, Callable[[], str | None]]] = [] if new.provider == "subscription" \
        else [
            (chat_key, lambda: _models(new.base_url, chat_headers)),
            ("GRAPHME_MODEL_BASE_URL", lambda: _models(new.base_url, chat_headers)),
        ]  # a subscription's address is the child's: nothing to try before it is saved
    if embed_row is not None and new.embedding_key:  # a test embedder has no key to try
        embed_headers = auth_headers("chat_completions", new.embedding_key)
        checks.insert(0, (embed_row.key_env, lambda: _models(embed_row.base_url, embed_headers)))
    for env, tried in checks:
        if env in values and tried() == "refused":
            raise ValueError(f"{env}: the server refused the key -- nothing was saved")
    write_env(env_file, values, drop=dropped)
    demo.reconfigure(new)
    return new


def write_env(path: Path, values: dict[str, str], drop: set[str] | None = None) -> None:
    """`values` into the `.env` at `path`, each in place of its line or added at the end; the
    lines of `drop` removed, every other line kept as it was. Readable by its owner only -- it
    holds keys."""
    lines = path.read_text(encoding="utf-8").splitlines() if path.is_file() else []
    if drop:
        lines = [line for line in lines if line.lstrip().startswith("#")
                 or line.strip().removeprefix("export ").partition("=")[0].strip() not in drop]
    left = dict(values)
    for at, line in enumerate(lines):
        name = line.strip().removeprefix("export ").partition("=")[0].strip()
        if name in left and not line.lstrip().startswith("#"):
            lines[at] = f"{name}={left.pop(name)}"
    lines += [f"{name}={value}" for name, value in left.items()]
    temporary = path.with_name(f".{path.name}.writing")
    temporary.write_text("\n".join(lines) + "\n", encoding="utf-8")
    temporary.chmod(0o600)
    temporary.replace(path)


def _start_subscription(settings: Settings) -> str:
    """The child started, off the request path; what is wrong with it, or ''."""
    if settings.provider != "subscription" or runtime.subscription_gap(settings):
        return ""
    try:
        runtime.subscription_gateway(settings).serve()
    except (OSError, RuntimeError, LookupError, ValueError) as error:
        return f"the subscription gateway does not start ({error})"
    return ""


def _subscription_problem(settings: Settings) -> str:
    """Why subscription accounts would not answer, or ''. Asks a child already running; it
    never starts one (a settings request must not wait for that)."""
    if gap := runtime.subscription_gap(settings):
        return gap
    try:
        offered = runtime.subscription_gateway(settings).models(10)
    except LookupError:
        return "the subscription gateway is not running -- it starts when a document is read"
    except (OSError, ValueError) as error:
        return f"the subscription gateway does not answer ({error})"
    if settings.model not in offered:
        return (f"the signed-in accounts do not offer {settings.model} -- choose another model"
                " or sign in an account that has it")
    return ""


def preflight_behind(settings: Settings) -> None:
    """`preflight` logged from a thread of its own: it asks the model and embedding servers,
    which can take seconds each, and the server is to answer from the moment it starts."""
    def said() -> None:
        if said_start := _start_subscription(settings):
            logging.warning("not ready: %s", said_start)
        for problem in preflight(settings):
            logging.warning("not ready: %s", problem)

    threading.Thread(target=said, daemon=True).start()


def preflight(settings: Settings) -> list[str]:
    """What keeps the server from building or answering, said before it starts rather than on
    the first question: the graph embedding key, the chat model's address and key, the viewer."""
    problems = []
    # Said by what the key is for: a variable's name read as asking for that one provider's
    # key, whichever was meant to answer.
    embed_row = model_endpoint.EMBEDDERS.get(settings.embedding_provider)
    if embed_row is None:  # a test embedder: no key to ask for
        pass
    elif embed_row.model_file is not None:  # run on this machine: no key, but its file
        if not LocalModels(settings.local_models or settings.data_dir).installed(
                embed_row.model_file):
            problems.append("The search model is not installed yet -- it is fetched on its own;"
                            " see Search model in Keys and model.")
    elif not settings.embedding_key:
        problems.append("The search API key is empty -- put in the key that embeds and searches"
                        f" the graph ({settings.embedding_provider}) in Keys and model.")
    elif _models(embed_row.base_url,
                 auth_headers("chat_completions", settings.embedding_key)) == "refused":
        problems.append(f"{settings.embedding_provider} refused the search API key -- check"
                        " that it is that provider's key.")
    chat = None if settings.provider == "subscription" else _models(
        settings.base_url,
        auth_headers(model_endpoint.PROVIDERS[settings.provider].wire, settings.api_key))
    if settings.provider == "subscription":
        if problem := _subscription_problem(settings):
            problems.append(problem[0].upper() + problem[1:] + ".")
    elif chat == "refused" and not settings.api_key:
        problems.append("The LLM API key is empty -- choose the provider that reads documents"
                        f" and answers ({settings.provider}) and put in its key in Keys and"
                        " model.")
    elif chat == "refused":
        problems.append(f"the model server ({settings.base_url}) refused the key -- check"
                        " the key in .env.")
    elif chat == "unreachable":
        problems.append(f"the model server ({settings.base_url}) cannot be reached -- check"
                        " that it is running.")
    if not (settings.viewer_directory / "dist").is_dir():
        problems.append(f"no viewer bundle in {settings.viewer_directory} -- to draw DOCX,"
                        " PPTX and XLSX, run src/graphme/adapters/rendering/viewer/setup.sh.")
    return problems
