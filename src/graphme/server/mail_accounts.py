"""The mail accounts connected, each read into a workspace of its own.

Mail is read from the Thunderbird on this machine, which signed in already: no secret is kept.
`<home>/mail_accounts.json` keeps the account's folder, address, workspace and how far it has
been read. Each account's messages are kept under its workspace's graph folder (`MailStore`), so
deleting the workspace deletes them.
"""
from __future__ import annotations

import json
import shutil
import threading
import time
import uuid
from collections.abc import Callable
from dataclasses import asdict
from datetime import date, datetime
from pathlib import Path
from typing import Any

from graphme.adapters.sources.mail_store import MailCount, MailRefused, MailStore, SyncResult
from graphme.adapters.sources.sign_in import Vault, vault
from graphme.adapters.sources.thunderbird_mail import ThunderbirdMailbox, thunderbird_accounts
from graphme.files import write_atomic
from graphme.server.workspaces import Workspaces

ASK_ABOVE_MESSAGES = 1_000
ASK_ABOVE_ATTACHMENTS = 100
"""A mailbox holding more messages, or more attachments, than these is asked about before
anything is read -- all of it, or only the last months -- since reading it takes long and each
attachment is read by the model. A smaller one is read whole as soon as it is connected."""


THUNDERBIRD_QUIET_SECONDS = 60.0
"""How long Thunderbird has written nothing to an account's folders before it is counted: an
account just added keeps downloading its mailbox, and one counted then is counted short."""
THUNDERBIRD_LOOK_SECONDS = 10.0
"""How often a downloading account is looked at again."""


def asks_first(count: dict[str, Any]) -> bool:
    """Whether a mailbox so counted is asked about before it is read."""
    return bool(count["messages"] > ASK_ABOVE_MESSAGES
            or count["attachments"] > ASK_ABOVE_ATTACHMENTS)


class MailAccounts:
    def __init__(
        self, home: Path, workspaces: Workspaces,
        vault_for: Callable[[Path, str], Vault] = vault, *, thunderbird: Path | None = None,
    ) -> None:
        self._home = home
        self._file = home / "mail_accounts.json"
        self._workspaces = workspaces
        self._vault_for = vault_for
        self._thunderbird = thunderbird
        self._lock = threading.Lock()

    def listed(self) -> list[dict[str, Any]]:
        with self._lock:
            return self._read()

    def get(self, account: str) -> dict[str, Any]:
        found = next((a for a in self.listed() if a["id"] == account), None)
        if found is None:
            raise LookupError(f"no such mail account: {account}")
        return found

    def thunderbird(self) -> list[dict[str, Any]]:
        """The accounts the Thunderbird on this machine keeps mail for, each saying whether it
        is connected."""
        held = {a["host"] for a in self.listed() if a.get("kind") == "thunderbird"}
        return [{"directory": str(found.directory), "address": found.address,
                 "connected": str(found.directory) in held}
                for found in thunderbird_accounts(self._thunderbird)]

    def add_thunderbird(self, directory: str) -> dict[str, Any]:
        """One of `thunderbird()`'s accounts kept in a workspace of its own, to be counted:
        Thunderbird signed in already, so no secret is kept. ValueError for a folder that is
        not one of them, or is connected already."""
        found = next((a for a in self.thunderbird() if a["directory"] == directory), None)
        if found is None:
            raise ValueError("Thunderbird keeps no mail account in that folder")
        if found["connected"]:
            raise ValueError(f"{found['address']} from Thunderbird is connected already")
        # New mail read as Thunderbird receives it: the account has nothing to sign in again.
        return self._keep({"kind": "thunderbird", "host": directory, "port": 0,
                           "address": found["address"], "mode": "on_change"})

    def _keep(self, where: dict[str, Any]) -> dict[str, Any]:
        account = uuid.uuid4().hex[:12]
        workspace = self._workspaces.create(where["address"], kind="mail",
                                            account=account)["id"]
        item = {"id": account, **where, "workspace": workspace, "state": "counting",
                "counting": 0, "count": None, "read_since": None, "last_checked": _now(),
                "error": None, "mode": "manual", "at": None, **where}
        with self._lock:
            self._write([*self._read(), item])
        return item

    def count(self, account: str) -> dict[str, Any]:
        """Count what the mailbox holds -- nothing is read -- saying how far it has got in
        `counting` as it goes; then the account is `counted`. A failure is kept in `error`,
        the account left uncounted: the agent never reads one that was not counted."""
        item = self.get(account)
        try:
            mailbox = _mailbox(item)
            while mailbox.quiet_for(time.time()) < THUNDERBIRD_QUIET_SECONDS:
                self._change(account, state="waiting")  # Thunderbird is downloading it
                time.sleep(THUNDERBIRD_LOOK_SECONDS)
            self._change(account, state="counting")
            counted = mailbox.count(
                seen=lambda so_far: self._change(account, counting=so_far))
        except Exception as error:
            self._change(account, state="error", error=str(error) or type(error).__name__)
            raise
        self._change(account, state="counted", count=_counted(counted), counting=None)
        return self.get(account)

    def start_reading(self, account: str, since: date | None) -> None:
        """Mail older than `since` is left out (None: none is); `sync` reads by this."""
        self._change(account, state="reading", read_since=since.isoformat() if since else None,
                     error=None)

    def sync(self, account: str, stop: threading.Event | None = None) -> SyncResult:
        """The account's store brought level with its mailbox, newest first, as far back as
        `read_since`. The one way mail is fetched: the first reading and the agent's checks
        both come here. A failure is kept in the account's `error` and raised again."""
        item = self.get(account)
        try:
            since = date.fromisoformat(item["read_since"]) if item["read_since"] else None
            result = _mailbox(item).sync(self.store(account), since=since, stop=stop)
        except Exception as error:  # noqa: BLE001 -- any failure is kept, or "reading" stays
            self._change(account, state="error", error=str(error), last_checked=_now())
            raise
        # A stopped sync is not "current": the rest is read when asked again.
        stopped = stop is not None and stop.is_set()
        self._change(account, state="counted" if stopped else "current", error=None,
                     last_checked=_now())
        return result

    def hold(self, account: str, pending: list[str], gone: list[str]) -> None:
        """Files read in and files removed that the graph has not taken yet (its workspace is
        closed, or a build was running): taken when the workspace is open and idle."""
        self._change(account, pending=pending, gone=gone)

    def set_mode(self, account: str, mode: str, at: str | None) -> None:
        """How new mail is fetched (`watch.MODES`): `manual` only when asked. An account with
        no mode fetches by itself."""
        self.get(account)
        self._change(account, mode=mode, at=at)

    def set_state(self, account: str, state: str) -> None:
        self._change(account, state=state)

    def fail(self, account: str, error: str) -> None:
        self._change(account, state="error", error=error)

    def store(self, account: str) -> MailStore:
        return MailStore(self.messages(account).parent)

    def messages(self, account: str) -> Path:
        """Where the account's messages are kept, as `.eml` files."""
        graph = self._workspaces.graph(self.get(account)["workspace"])
        assert graph is not None  # a mail workspace is never the home's own
        return graph / "mail" / "messages"

    def forget(self, account: str, *, keep_messages: bool = False) -> None:
        """The account and the messages kept are gone; the workspace is the caller's to keep
        or delete. A workspace kept keeps its messages too (`keep_messages`): its graph opens
        each message from its file."""
        item = self.get(account)
        if item.get("kind") != "thunderbird":  # connected before Thunderbird: its password too
            self._vault_for(self._home / ".graphme" / "mail" / account,
                            f"mail-{account}").clear()
        if not keep_messages:
            shutil.rmtree(self.messages(account).parent, ignore_errors=True)
        with self._lock:
            self._write([a for a in self._read() if a["id"] != item["id"]])

    def _change(self, account: str, **fields: Any) -> None:
        with self._lock:
            items = self._read()
            for item in items:
                if item["id"] == account:
                    item.update(fields)
            self._write(items)

    def _read(self) -> list[dict[str, Any]]:
        try:
            said = json.loads(self._file.read_text(encoding="utf-8"))
            return [dict(a) for a in said["accounts"]]
        except (OSError, ValueError, KeyError, TypeError):
            return []

    def _write(self, items: list[dict[str, Any]]) -> None:
        write_atomic(self._file, json.dumps({"accounts": items}, ensure_ascii=False, indent=1))


def _mailbox(item: dict[str, Any]) -> ThunderbirdMailbox:
    if item.get("kind") != "thunderbird":
        raise MailRefused(f"{item['address']} was connected a way the app no longer reads "
                          "-- connect it again through Thunderbird")
    return ThunderbirdMailbox(Path(item["host"]))


def _counted(count: MailCount) -> dict[str, Any]:
    return {**asdict(count), "oldest": count.oldest.isoformat() if count.oldest else None}


def _now() -> str:
    return datetime.now().astimezone().isoformat(timespec="seconds")
