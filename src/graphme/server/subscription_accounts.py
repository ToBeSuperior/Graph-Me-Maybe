"""The subscription accounts, as the settings page lists and changes them: the program
fetched behind (with how far), the accounts signed in, and what the running program offers."""
from __future__ import annotations

import logging
import threading
from typing import TYPE_CHECKING, Any

from graphme import runtime
from graphme.adapters.subscription import Gateway
from graphme.server.jobs import Busy

if TYPE_CHECKING:
    from graphme.server.state import Demo

_log = logging.getLogger(__name__)
ASK_SECONDS = 2


class SubscriptionAccounts:
    """The subscription gateway of one server."""

    def __init__(self, demo: Demo) -> None:
        self.demo = demo
        self._gateway: Gateway | None = None
        self._lock = threading.Lock()
        self._fetching: dict[str, int] | None = None
        self._error: str | None = None

    @property
    def gateway(self) -> Gateway:
        if self._gateway is None:
            self._gateway = runtime.subscription_gateway(self.demo.settings)
        return self._gateway

    @gateway.setter
    def gateway(self, value: Gateway) -> None:
        self._gateway = value

    def listed(self) -> dict[str, Any]:
        with self._lock:
            fetching = dict(self._fetching) if self._fetching is not None else None
            error = self._error
        try:  # what the running program offers; none when it is not running or not answering
            models, running = self.gateway.models(ASK_SECONDS), True
        except LookupError:
            models, running = [], False
        except (OSError, ValueError):
            models, running = [], True
        return {"accepted": self.demo.settings.subscription_accepted,
                "installed": self.gateway.installed(), "fetching": fetching,
                "running": running,
                "accounts": self.gateway.accounts(), "signing_in": self.gateway.signing_in(),
                "models": models, "error": error}

    def install(self) -> None:
        """The program fetched behind; refused until the acknowledgement is given."""
        if not self.demo.settings.subscription_accepted:
            raise Busy("accept what subscription accounts mean first")
        with self._lock:
            if self._fetching is not None:
                return
            self._fetching, self._error = {"done": 0, "total": 0}, None
        threading.Thread(target=self._fetch, daemon=True).start()

    def _fetch(self) -> None:
        def progress(done: int, total: int) -> None:
            with self._lock:
                self._fetching = {"done": done, "total": total}

        try:
            self.gateway.install(progress)
        except Exception as error:  # noqa: BLE001 -- the page shows why
            _log.warning("the subscription gateway could not be installed: %s", error)
            with self._lock:
                self._error = str(error)
        finally:
            with self._lock:
                self._fetching = None

    def start_behind(self) -> None:
        """The program started off the request path, so what it offers shows once it is up."""
        def start() -> None:
            try:
                self.gateway.serve()
            except (OSError, RuntimeError, LookupError, ValueError) as error:
                _log.warning("the subscription gateway does not start: %s", error)

        threading.Thread(target=start, daemon=True).start()

    def sign_in(self, kind: str) -> str:
        """The address a sign-in continues at; refused until the acknowledgement is given."""
        if not self.demo.settings.subscription_accepted:
            raise Busy("accept what subscription accounts mean first")
        return self.gateway.sign_in(kind)

    def remove(self) -> None:
        """The program and every account deleted -- never while subscription answers, nor
        while the program is being fetched."""
        with self._lock:
            if self._fetching is not None:
                raise Busy("the subscription gateway is being installed")
        if self.demo.settings.provider == "subscription":
            raise Busy("subscription accounts are in use -- choose another provider first")
        self.gateway.remove()
