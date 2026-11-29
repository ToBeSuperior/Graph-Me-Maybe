from __future__ import annotations

from pathlib import Path
from typing import Any

import httpx
import pytest

from graphme import doctor, runtime
from graphme.adapters import chat
from graphme.config import Settings, load_settings
from graphme.server import settings as server_settings


class FakeGateway:
    """Stands for the child: no binary, no network."""

    made: list[Path] = []

    def __init__(self, root: Path) -> None:
        self.root = root
        self.is_installed = True
        self.named: list[dict[str, str]] = [{"name": "invented", "kind": "claude"}]
        self.served = 0
        self.fail: Exception | None = None
        self.url = "http://127.0.0.1:9/v1"
        self.running = True
        self.offered = ["claude-haiku-5-5"]
        FakeGateway.made.append(root)

    def running_address(self) -> tuple[str, str] | None:
        return (self.url, "client-key") if self.running else None

    def installed(self) -> bool:
        return self.is_installed

    def models(self, timeout: float) -> list[str]:
        if not self.running:
            raise LookupError("not running")
        return self.offered

    def accounts(self) -> list[dict[str, str]]:
        return self.named

    def serve(self) -> tuple[str, str]:
        self.served += 1
        if self.fail:
            raise self.fail
        return self.url, "client-key"


@pytest.fixture
def gateway(monkeypatch: pytest.MonkeyPatch) -> dict[Path, FakeGateway]:
    made: dict[Path, FakeGateway] = {}
    monkeypatch.setattr(runtime, "_subscriptions", made)
    monkeypatch.setattr(runtime, "Gateway", FakeGateway)
    monkeypatch.setattr(chat, "RESTARTS", {})
    return made


def _settings(tmp_path: Path, accepted: bool = True, **env: str) -> Settings:
    values = {"GRAPHME_HOME": str(tmp_path), "GRAPHME_PROVIDER": "subscription", **env}
    if accepted:
        values["GRAPHME_SUBSCRIPTION_ACCEPTED"] = "1"
    return load_settings(environ=values)


def test_the_provider_is_refused_without_the_acknowledgement(
    tmp_path: Path, gateway: dict[Path, FakeGateway],
) -> None:
    with pytest.raises(ValueError, match="acknowledg"):
        runtime.chat_endpoint(_settings(tmp_path, accepted=False))
    assert not gateway


def test_the_endpoint_is_the_running_child(
    tmp_path: Path, gateway: dict[Path, FakeGateway],
) -> None:
    endpoint = runtime.chat_endpoint(_settings(tmp_path))

    assert endpoint.wire == "chat_completions"
    assert endpoint.base_url != "http://127.0.0.1:9/v1"  # a stand-in, resolved at each call
    assert endpoint.model == "claude-haiku-5-5"
    assert list(gateway) == [tmp_path / "subscription"]  # one per home, under <home>/subscription



def test_the_endpoint_starts_nothing_until_a_model_is_called(
    tmp_path: Path, gateway: dict[Path, FakeGateway],
) -> None:
    settings = _settings(tmp_path)
    runtime.chat_endpoint(settings)  # a search makes one and may never call the model
    fake = gateway[tmp_path / "subscription"]
    assert fake.served == 0

    fake.is_installed = False
    with pytest.raises(LookupError, match="not installed"):
        runtime.chat_endpoint(settings)


def _hosts(fake: FakeGateway, answers: dict[int, int]) -> tuple[httpx.Client, list[int]]:
    """A client whose requests are recorded by port; `answers` maps a port to a status, a
    missing port refuses the connection."""
    seen: list[int] = []

    def handler(request: httpx.Request) -> httpx.Response:
        seen.append(request.url.port or 0)
        if request.url.port not in answers:
            raise httpx.ConnectError("gone", request=request)
        return httpx.Response(answers[request.url.port], json={"choices": [
            {"message": {"content": "ok"}, "finish_reason": "stop"}]})

    return httpx.Client(transport=httpx.MockTransport(handler)), seen


def test_a_child_that_died_is_started_again(
    tmp_path: Path, gateway: dict[Path, FakeGateway],
) -> None:
    endpoint = runtime.chat_endpoint(_settings(tmp_path))
    fake = gateway[tmp_path / "subscription"]
    client, seen = _hosts(fake, {10: 200})
    original = fake.serve

    def serve() -> tuple[str, str]:  # the first call finds the child dead and starts a new one
        if seen == [9]:
            fake.url = "http://127.0.0.1:10/v1"
        return original()

    chat.RESTARTS[endpoint.base_url] = serve
    fake.url = "http://127.0.0.1:9/v1"
    seen_before = fake.served
    assert chat.complete(client, endpoint, system="s", content="c") == "ok"
    assert seen_before < fake.served


def test_after_a_restart_no_request_reaches_the_old_address(
    tmp_path: Path, gateway: dict[Path, FakeGateway],
) -> None:
    endpoint = runtime.chat_endpoint(_settings(tmp_path))
    fake = gateway[tmp_path / "subscription"]
    client, seen = _hosts(fake, {9: 200, 10: 200})
    assert chat.complete(client, endpoint, system="s", content="c") == "ok"

    fake.url = "http://127.0.0.1:10/v1"  # the child came back on another port
    assert chat.complete(client, endpoint, system="s", content="c") == "ok"
    fake.url = "http://127.0.0.1:11/v1"
    client2, seen2 = _hosts(fake, {11: 400})  # a 4xx is an answer, not a restart
    with pytest.raises(httpx.HTTPStatusError):
        chat.complete(client2, endpoint, system="s", content="c")

    assert seen == [9, 10] and seen2 == [11]


def test_another_provider_s_refused_connection_is_not_retried() -> None:
    other = chat.Endpoint("chat_completions", "http://127.0.0.1:9/v1", "m")
    client, _ = _hosts(FakeGateway(Path(".")), {})
    with pytest.raises(httpx.ConnectError):
        chat.complete(client, other, system="s", content="c")


def test_the_settings_request_does_not_start_the_child(
    tmp_path: Path, gateway: dict[Path, FakeGateway], monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setattr(server_settings, "_models", lambda url, headers: None)
    settings = _settings(tmp_path)
    fake = runtime.subscription_gateway(settings)
    assert isinstance(fake, FakeGateway)
    fake.running = False

    said = server_settings.preflight(settings)

    assert fake.served == 0
    assert any("not running" in p for p in said)


def test_preflight_says_what_is_missing_and_nothing_stops_the_server(
    tmp_path: Path, gateway: dict[Path, FakeGateway], monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setattr(server_settings, "_models", lambda url, headers: None)
    said = server_settings.preflight(_settings(tmp_path, accepted=False))
    assert any("acknowledg" in p for p in said)

    settings = _settings(tmp_path)
    fake = runtime.subscription_gateway(settings)
    assert isinstance(fake, FakeGateway)
    fake.is_installed = False
    assert any("not installed" in p for p in server_settings.preflight(settings))

    fake.is_installed = True
    fake.named = []
    assert any("account" in p for p in server_settings.preflight(settings))

    fake.named = [{"name": "invented", "kind": "claude"}]
    fake.fail = RuntimeError("the subscription gateway did not start")
    assert any("did not start" in p for p in [server_settings._start_subscription(settings)])


def test_a_model_the_accounts_do_not_offer_is_said(
    tmp_path: Path, gateway: dict[Path, FakeGateway], monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setattr(server_settings, "_models", lambda url, headers: None)
    settings = _settings(tmp_path)
    runtime.subscription_gateway(settings).offered = ["claude-other-1"]  # type: ignore[attr-defined]
    said = server_settings.preflight(settings)
    assert any("claude-haiku-5-5" in p for p in said)

    runtime.subscription_gateway(settings).offered = ["claude-haiku-5-5"]  # type: ignore[attr-defined]
    assert not any("claude-haiku-5-5" in p for p in server_settings.preflight(settings))


def test_the_settings_page_shows_no_key_for_it(tmp_path: Path) -> None:
    envs = {env for env, _ in server_settings.editable(_settings(tmp_path))}

    assert "GRAPHME_SUBSCRIPTION_KEY" not in envs
    assert ("GRAPHME_SUBSCRIPTION_ACCEPTED", False) in server_settings.editable(
        _settings(tmp_path))


def test_the_doctor_names_the_same_gap(
    tmp_path: Path, gateway: dict[Path, FakeGateway],
) -> None:
    found: Any = {c.name: c for c in doctor.checks(
        tmp_path, _settings(tmp_path, accepted=False), user_home=tmp_path, platform="darwin",
        environ={"HOME": str(tmp_path)})}
    assert "acknowledg" in found["model key"].problem
