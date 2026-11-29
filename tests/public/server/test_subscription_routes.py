"""The subscription accounts over `/v1/subscription`, with a gateway that starts nothing."""
from __future__ import annotations

from pathlib import Path
from typing import Any

import pytest
from fastapi.testclient import TestClient

from graphme import processes
from graphme.config import Settings
from graphme.server import create_app
from graphme.server.state import Demo
from tests.public.server.conftest import until


class FakeGateway:
    def __init__(self) -> None:
        self.is_installed = False
        self.address: tuple[str, str] | None = None
        self.names = [{"name": "claude-ana@example.test", "kind": "claude"}]
        self.stopped = 0
        self.removed = 0
        self.served = 0
        self.failure: Exception | None = None
        self.release: Any = None
        self.signed_in: list[str] = []
        self.offered = ["m-one"]

    def installed(self) -> bool:
        return self.is_installed

    def install(self, on_progress: Any = None) -> None:
        on_progress(5, 10)
        if self.failure is not None:
            raise self.failure
        if self.release is not None:
            self.release.wait(5)
        self.is_installed = True

    def serve(self) -> tuple[str, str]:
        self.served += 1
        raise AssertionError("a read of the page must not start the program")

    def running_address(self) -> tuple[str, str] | None:
        return self.address

    def models(self, timeout: float) -> list[str]:
        if self.running_address() is None:
            raise LookupError("not running")
        return list(self.offered)

    def stop(self) -> None:
        self.stopped += 1

    def accounts(self) -> list[dict[str, str]]:
        return list(self.names)

    def signing_in(self) -> str | None:
        return None

    def sign_in(self, kind: str) -> str:
        self.signed_in.append(kind)
        if self.failure is not None:
            raise self.failure
        return f"https://login.example.test/{kind}"

    def sign_out(self, name: str) -> None:
        if name not in {a["name"] for a in self.names}:
            raise LookupError(f"no account {name}")
        self.names = [a for a in self.names if a["name"] != name]

    def remove(self) -> None:
        self.removed += 1
        self.is_installed = False


@pytest.fixture
def gateway(demo: Demo) -> FakeGateway:
    fake = FakeGateway()
    demo.subscription.gateway = fake  # type: ignore[assignment]
    return fake


def accepted(demo: Demo, provider: str = "openai") -> None:
    demo.settings = demo.settings.model_copy(
        update={"subscription_accepted": True, "provider": provider})


def test_the_page_is_read_without_starting_the_program(
    client: TestClient, gateway: FakeGateway
) -> None:
    said = client.get("/v1/subscription")
    assert said.status_code == 200, said.text
    assert said.json() == {"accepted": False, "installed": False, "fetching": None,
                           "running": False, "accounts": gateway.names, "signing_in": None,
                           "models": [], "error": None}
    assert gateway.served == 0


def test_install_is_refused_until_accepted_then_fetched_behind(
    demo: Demo, client: TestClient, gateway: FakeGateway
) -> None:
    assert client.post("/v1/subscription/install").status_code == 409
    accepted(demo)
    import threading
    gateway.release = threading.Event()
    said = client.post("/v1/subscription/install")
    assert said.status_code == 202
    assert until(lambda: client.get("/v1/subscription").json()["fetching"]
                 == {"done": 5, "total": 10})
    gateway.release.set()
    assert until(lambda: client.get("/v1/subscription").json()["installed"])
    assert client.get("/v1/subscription").json()["fetching"] is None


def test_sign_in_opens_the_address_and_hands_it_back(
    demo: Demo, client: TestClient, gateway: FakeGateway, monkeypatch: pytest.MonkeyPatch
) -> None:
    accepted(demo)
    opened: list[str] = []
    monkeypatch.setattr(processes, "open_in_browser", opened.append)
    said = client.post("/v1/subscription/sign-in/chatgpt")
    assert said.json() == {"url": "https://login.example.test/chatgpt"}
    assert opened == ["https://login.example.test/chatgpt"]


def test_sign_in_of_an_unknown_kind_is_not_found_and_a_failure_is_a_conflict(
    demo: Demo, client: TestClient, gateway: FakeGateway
) -> None:
    accepted(demo)
    assert client.post("/v1/subscription/sign-in/nope").status_code == 404
    gateway.failure = RuntimeError("a sign-in is already under way")
    said = client.post("/v1/subscription/sign-in/claude")
    assert said.status_code == 409 and said.json()["detail"] == "a sign-in is already under way"


def test_an_account_is_signed_out_and_an_unknown_one_is_not_found(
    client: TestClient, gateway: FakeGateway
) -> None:
    assert client.delete("/v1/subscription/accounts/other").status_code == 404
    said = client.delete("/v1/subscription/accounts/claude-ana@example.test")
    assert said.status_code == 200 and said.json()["accounts"] == []


def test_the_program_is_removed_unless_it_is_the_provider(
    demo: Demo, client: TestClient, gateway: FakeGateway
) -> None:
    accepted(demo, provider="subscription")
    assert client.delete("/v1/subscription").status_code == 409
    assert gateway.removed == 0
    accepted(demo)
    assert client.delete("/v1/subscription").status_code == 200
    assert gateway.removed == 1


def test_a_running_program_lists_its_models(client: TestClient, gateway: FakeGateway) -> None:
    gateway.address = ("http://127.0.0.1:1/v1", "k")
    said = client.get("/v1/subscription").json()
    assert said["running"] is True and said["models"] == ["m-one"]


@pytest.mark.parametrize("headers", [{"origin": "https://evil.example"}, {"host": "evil.example"}])
@pytest.mark.parametrize("method,path", [
    ("post", "/v1/subscription/install"), ("post", "/v1/subscription/sign-in/claude"),
    ("delete", "/v1/subscription/accounts/x"), ("delete", "/v1/subscription")])
def test_only_this_machines_page_may_change_them(
    client: TestClient, gateway: FakeGateway, headers: dict[str, str], method: str, path: str
) -> None:
    assert client.request(method, path, headers=headers).status_code == 403
    assert gateway.removed == 0 and gateway.names


@pytest.fixture
def page(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Any:
    monkeypatch.chdir(tmp_path)
    for name in ("GRAPHME_PROVIDER", "GRAPHME_SUBSCRIPTION_ACCEPTED", "GRAPHME_API_KEY",
                 "GRAPHME_CONFIG"):
        monkeypatch.delenv(name, raising=False)
    (tmp_path / ".env").write_text("GRAPHME_SUBSCRIPTION_ACCEPTED=true\n")
    demo = Demo(Settings(subscription_accepted=True), renderer=None,  # type: ignore[arg-type]
                root=tmp_path / "server")
    demo.subscription.gateway = FakeGateway()  # type: ignore[assignment]
    return TestClient(create_app(demo), base_url="http://127.0.0.1:8765"), demo


def test_taking_the_acknowledgement_back_stops_the_program(page: Any) -> None:
    client, demo = page
    said = client.put("/v1/settings", json={"values": {"GRAPHME_SUBSCRIPTION_ACCEPTED": "false"}})
    assert said.status_code == 200, said.text
    assert demo.subscription.gateway.stopped == 1
    assert demo.subscription.gateway.names  # the accounts stay


def test_subscription_cannot_be_chosen_without_the_acknowledgement(page: Any) -> None:
    client, demo = page
    said = client.put("/v1/settings", json={"values": {
        "GRAPHME_PROVIDER": "subscription", "GRAPHME_SUBSCRIPTION_ACCEPTED": "false"}})
    assert said.status_code == 409 and "acknowledgement" in said.json()["detail"]
    assert demo.settings.provider != "subscription"


def test_sign_in_is_refused_until_accepted(client: TestClient, gateway: FakeGateway) -> None:
    gateway.is_installed = True
    said = client.post("/v1/subscription/sign-in/claude")
    assert said.status_code == 409 and "accept" in said.json()["detail"]
    assert gateway.signed_in == []


def test_the_program_is_not_removed_while_it_is_fetched(
    demo: Demo, client: TestClient, gateway: FakeGateway
) -> None:
    import threading
    accepted(demo)
    gateway.release = threading.Event()
    client.post("/v1/subscription/install")
    assert until(lambda: client.get("/v1/subscription").json()["fetching"] is not None)
    assert client.delete("/v1/subscription").status_code == 409
    assert gateway.removed == 0
    gateway.release.set()


def test_the_running_address_is_read_once(client: TestClient, gateway: FakeGateway) -> None:
    calls: list[int] = []
    gateway.running_address = lambda: calls.append(1)  # type: ignore[method-assign]
    client.get("/v1/subscription")
    assert len(calls) == 1


def test_a_failed_install_says_why_until_the_next_one(
    demo: Demo, client: TestClient, gateway: FakeGateway
) -> None:
    accepted(demo)
    gateway.failure = RuntimeError("a.tar.gz: checksum does not match -- not installed")
    assert client.post("/v1/subscription/install").status_code == 202
    assert until(lambda: client.get("/v1/subscription").json()["error"]
                 == "a.tar.gz: checksum does not match -- not installed")
    gateway.failure = None
    client.post("/v1/subscription/install")
    assert until(lambda: client.get("/v1/subscription").json()["installed"])
    assert client.get("/v1/subscription").json()["error"] is None


def test_choosing_subscription_starts_the_program_behind(page: Any) -> None:
    client, demo = page
    fake = demo.subscription.gateway
    fake.serve = lambda: (setattr(fake, "served", fake.served + 1), ("http://x/v1", "k"))[1]
    said = client.put("/v1/settings", json={"values": {"GRAPHME_PROVIDER": "subscription"}})
    assert said.status_code == 200, said.text
    assert until(lambda: fake.served == 1)
