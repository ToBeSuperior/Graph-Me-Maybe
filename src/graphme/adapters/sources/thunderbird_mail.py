"""Mail kept by the Thunderbird on this machine, read into a `MailStore` with no sign-in of the
app's own: Thunderbird signs in to Gmail, Outlook or any IMAP server, and keeps what it
downloads in its profile folder, an mbox file per folder. Read-only, newest first, resumable.

An account is a server in the profile's `prefs.js` (`mail.server.serverN.*`), its address the
first identity's (`mail.identity.idN.useremail`); Local Folders, news and feeds are not mail
accounts. A folder is a file with no suffix under the account's folder (subfolders under
`<name>.sbd/`); trash, junk, drafts and templates are left out. A message Thunderbird has
deleted stays in the file, flagged, until the folder is compacted: it is not read. Only what
Thunderbird has kept offline is there -- its default for IMAP is every folder.
"""
from __future__ import annotations

import configparser
import json
import mailbox
import os
import re
import sys
import threading
from collections.abc import Callable, Iterator
from dataclasses import dataclass
from datetime import date
from email.parser import BytesHeaderParser, BytesParser
from email.policy import default
from email.utils import parsedate_to_datetime
from pathlib import Path
from typing import Any

from graphme.adapters.extractors.mail import message_key
from graphme.adapters.sources.mail_store import (
    FolderState,
    MailCount,
    MailRefused,
    MailStore,
    SyncResult,
)
from graphme.domain.ids import sha256_bytes
from graphme.files import write_atomic

_LEFT_OUT = frozenset({
    "trash", "deleted", "deleted items", "deleted messages", "bin", "junk", "spam",
    "junk e-mail", "junk email", "bulk mail", "drafts", "templates",
    "휴지통", "지운편지함", "스팸", "스팸편지함", "스팸메일함", "임시보관함", "임시 보관함"})
"""Folder names whose mail is not read, as Thunderbird and the common servers name them."""
_EXPUNGED = 0x0008
"""`X-Mozilla-Status`: deleted, waiting for the folder to be compacted."""
_SEEN_FILE = "thunderbird.json"
_PREF = re.compile(r'user_pref\("([^"]+)",\s*"((?:[^"\\]|\\.)*)"\);')


def default_root() -> Path:
    """Where Thunderbird keeps its profiles on this system."""
    if sys.platform == "darwin":
        return Path.home() / "Library" / "Thunderbird"
    if sys.platform == "win32":
        return Path(os.environ.get("APPDATA", Path.home())) / "Thunderbird"
    return Path.home() / ".thunderbird"


@dataclass(frozen=True)
class ThunderbirdAccount:
    directory: Path
    address: str


def _prefs(profile: Path) -> dict[str, str]:
    try:
        text = (profile / "prefs.js").read_text(encoding="utf-8", errors="replace")
    except OSError:
        return {}
    return {key: value.replace('\\"', '"').replace("\\\\", "\\")
            for key, value in _PREF.findall(text)}


def thunderbird_accounts(root: Path | None = None) -> list[ThunderbirdAccount]:
    """Every mail account of every Thunderbird profile under `root` (this system's when
    None); none when Thunderbird has none, or is not here."""
    root = root or default_root()
    ini = configparser.ConfigParser(interpolation=None)
    try:
        ini.read(root / "profiles.ini", encoding="utf-8")
    except configparser.Error:
        return []
    found: list[ThunderbirdAccount] = []
    for section in ini.sections():
        if not section.startswith("Profile") or "Path" not in ini[section]:
            continue
        path = ini[section]["Path"]
        profile = root / path if ini[section].get("IsRelative", "1") == "1" else Path(path)
        prefs = _prefs(profile)
        identity_of = {prefs.get(f"mail.account.{a}.server"): prefs.get(
            f"mail.account.{a}.identities", "").split(",")[0]
            for a in {k.split(".")[2] for k in prefs if k.startswith("mail.account.")}}
        servers = sorted({k.split(".")[2] for k in prefs if k.startswith("mail.server.server")})
        for server in servers:
            at = f"mail.server.{server}."
            if prefs.get(at + "type") not in ("imap", "pop3"):
                continue
            rel = prefs.get(at + "directory-rel", "")
            directory = (profile / rel.removeprefix("[ProfD]") if rel.startswith("[ProfD]")
                         else Path(prefs.get(at + "directory", "")))
            if not directory.is_dir():
                continue
            address = (prefs.get(f"mail.identity.{identity_of.get(server)}.useremail")
                       or prefs.get(at + "userName") or directory.name)
            found.append(ThunderbirdAccount(directory, address))
    return found


def _uid(key: str) -> int:
    return int(sha256_bytes(key.encode())[:15], 16)


@dataclass(frozen=True)
class _Message:
    uid: int
    day: date | None
    raw: bytes


def _day(raw: bytes) -> date | None:
    try:
        return parsedate_to_datetime(
            str(BytesHeaderParser(policy=default).parsebytes(raw)["Date"])).date()
    except (TypeError, ValueError):
        return None


def _expunged(raw: bytes) -> bool:
    status = BytesHeaderParser(policy=default).parsebytes(raw)["X-Mozilla-Status"]
    try:
        return bool(int(str(status or "0"), 16) & _EXPUNGED)
    except ValueError:
        return False


class ThunderbirdMailbox:
    def __init__(self, directory: Path) -> None:
        self._directory = directory

    def check(self) -> None:
        if not self._directory.is_dir():
            raise MailRefused("Thunderbird no longer keeps this account's mail on this computer "
                              "-- connect it again")

    def _folders(self) -> dict[str, Path]:
        """Folder name -> its mbox file, but those left out."""
        self.check()
        found: dict[str, Path] = {}
        for path in sorted(self._directory.rglob("*")):
            if path.suffix or not path.is_file() or path.name.startswith("."):
                continue
            if path.name.casefold() in _LEFT_OUT:
                continue
            parts = path.relative_to(self._directory).parts
            found["/".join(p.removesuffix(".sbd") for p in parts)] = path
        return found

    def quiet_for(self, now: float) -> float:
        """Seconds since Thunderbird last wrote any of the account's folders: while it is
        downloading the mailbox for the first time, the files keep growing."""
        written = [path.stat().st_mtime for path in self._folders().values()]
        return now - max(written, default=0.0)

    def _messages(self, path: Path) -> Iterator[_Message]:
        # ponytail: an mbox is read whole each time it changed; Thunderbird's maildir store
        # (opt-in) is not read.
        box = mailbox.mbox(path, create=False)
        try:
            for key in box.iterkeys():
                raw = box.get_bytes(key)
                if not _expunged(raw):
                    yield _Message(_uid(message_key(raw)), _day(raw), raw)
        finally:
            box.close()

    def count(self, since: date | None = None,
              seen: Callable[[int], None] | None = None) -> MailCount:
        """How many messages, how many carry an attachment, their size and the oldest day;
        one message kept in two folders counts once."""
        counted: set[int] = set()
        attachments = size = 0
        oldest: date | None = None
        for path in self._folders().values():
            for message in self._messages(path):
                if message.uid in counted or (since and message.day and message.day < since):
                    continue
                counted.add(message.uid)
                parts = list(BytesParser(policy=default).parsebytes(
                    message.raw).iter_attachments())
                attachments += bool(parts)
                size += sum(len(p.get_payload(decode=True) or b"") for p in parts)
                if message.day and (oldest is None or message.day < oldest):
                    oldest = message.day
            if seen is not None:
                seen(len(counted))
        return MailCount(len(counted), attachments, size, oldest)

    def sync(self, store: MailStore, *, since: date | None = None,
             stop: threading.Event | None = None) -> SyncResult:
        """Bring the store level with what Thunderbird keeps: what a folder no longer holds
        goes, what it holds from `since` on is kept, newest first in each folder. A folder
        whose file has not changed since it was last read through, from the same `since`, is
        not read again."""
        added: list[Path] = []
        removed: list[Path] = []
        seen = _Seen(store.root / _SEEN_FILE)
        folders = self._folders()
        for gone in [name for name in seen.folders if name not in folders]:
            removed += [p for uid in sorted(store.state(gone).uids)
                        if (p := store.forget(gone, uid))]
            store.save_state(gone, FolderState(1))
            seen.drop(gone)
        for name, path in folders.items():
            if stop is not None and stop.is_set():
                break
            stamp: list[Any] = [path.stat().st_size, path.stat().st_mtime_ns,
                                 since.isoformat() if since else None]
            if seen.folders.get(name) == stamp:
                continue
            state = store.state(name)
            if state.uidvalidity != 1:
                state = FolderState(1)
            messages = list(self._messages(path))
            held = {m.uid for m in messages}
            removed += [p for uid in sorted(state.uids - held) if (p := store.forget(name, uid))]
            state.uids &= held
            wanted = sorted((m for m in messages if m.uid not in state.uids
                             and not (since and m.day and m.day < since)),
                            key=lambda m: m.day or date.min, reverse=True)
            try:
                for message in wanted:
                    if stop is not None and stop.is_set():
                        break
                    if (kept := store.put(message.raw, folder=name, uid=message.uid)) is not None:
                        added.append(kept)
                    state.uids.add(message.uid)
            finally:
                store.save_state(name, state)
            if not (stop is not None and stop.is_set()):
                seen.keep(name, stamp)  # read through: not again until it or `since` changes
        return SyncResult(added, removed)


class _Seen:
    """Each folder's file size and time, and the `since`, when it was last read through."""

    def __init__(self, file: Path) -> None:
        self._file = file
        self.folders: dict[str, Any] = (json.loads(file.read_text(encoding="utf-8"))
                                        if file.exists() else {})

    def keep(self, name: str, stamp: list[Any]) -> None:
        self.folders[name] = stamp
        self._save()

    def drop(self, name: str) -> None:
        self.folders.pop(name, None)
        self._save()

    def _save(self) -> None:
        write_atomic(self._file, json.dumps(self.folders).encode("utf-8"))
