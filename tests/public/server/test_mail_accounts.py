"""Mail accounts through the server: each connected from Thunderbird into a workspace of its own,
counted before anything is read. An invented Thunderbird profile, messages and addresses."""
# ruff: noqa: F811 -- the workspace fixtures are test_workspaces's, used by name
from __future__ import annotations

import json
import mailbox
import shutil
from collections.abc import Callable
from datetime import UTC, date, datetime
from email.message import EmailMessage
from email.utils import format_datetime
from pathlib import Path
from typing import Any

import pytest
from fastapi.testclient import TestClient

from graphme.adapters.sources.mail_store import MailRefused, MailStore
from graphme.adapters.sources.sign_in import FileVault
from graphme.server import create_app
from graphme.server.jobs import CorpusBuild
from graphme.server.mail_accounts import MailAccounts
from graphme.server.state import Demo
from graphme.server.workspaces import FIRST, Workspaces
from tests.public.server.conftest import read_as, until
from tests.public.server.test_workspaces import BASE, home, workspace_demo  # noqa: F401

ADDRESS = "kim@invented.test"
OTHER = "park@invented.test"


def _raw(identifier: str, day: date) -> bytes:
    message = EmailMessage()
    message["From"] = "Lee <lee@invented.test>"
    message["Subject"] = f"견적 {identifier}"
    message["Message-ID"] = f"<{identifier}@invented.test>"
    message["Date"] = format_datetime(datetime(day.year, day.month, day.day, 9,
                                               tzinfo=UTC))
    message.set_content("본문입니다.")
    return message.as_bytes()


class Box:
    """One Thunderbird account's INBOX, its mbox file written again whole at each change, as
    Thunderbird writes it when mail comes or is compacted away."""

    def __init__(self, directory: Path) -> None:
        self.directory = directory
        self.messages: list[bytes] = []
        directory.mkdir(parents=True, exist_ok=True)
        self._write()

    def add(self, raw: bytes) -> None:
        self.messages.append(raw)
        self._write()

    def remove(self, identifier: str) -> None:
        self.messages = [m for m in self.messages if f"<{identifier}@".encode() not in m]
        self._write()

    def _write(self) -> None:
        inbox = self.directory / "INBOX"
        inbox.unlink(missing_ok=True)
        written = mailbox.mbox(inbox)
        for raw in self.messages:
            written.add(raw)
        written.close()


def thunderbird_profile(root: Path) -> dict[str, Box]:
    """A Thunderbird home with two IMAP accounts, by address."""
    root.mkdir(parents=True, exist_ok=True)
    (root / "profiles.ini").write_text(
        "[Profile0]\nName=default-release\nIsRelative=1\nPath=Profiles/cd34.default-release\n")
    profile = root / "Profiles" / "cd34.default-release"
    prefs: list[str] = []
    boxes: dict[str, Box] = {}
    for n, (address, host) in enumerate([(ADDRESS, "imap.invented.test"),
                                         (OTHER, "mail.invented.test")], start=1):
        prefs += [f'user_pref("mail.account.account{n}.identities", "id{n}");',
                  f'user_pref("mail.account.account{n}.server", "server{n}");',
                  f'user_pref("mail.identity.id{n}.useremail", "{address}");',
                  f'user_pref("mail.server.server{n}.directory-rel", "[ProfD]ImapMail/{host}");',
                  f'user_pref("mail.server.server{n}.type", "imap");']
        boxes[address] = Box(profile / "ImapMail" / host)
    (profile / "prefs.js").write_text("\n".join(prefs))
    return boxes


@pytest.fixture
def boxes(tmp_path: Path) -> dict[str, Box]:
    found = thunderbird_profile(tmp_path / "Thunderbird")
    for each in found.values():
        each.add(_raw("old", date(2025, 1, 5)))
        each.add(_raw("new", date(2026, 3, 1)))
    return found


@pytest.fixture
def box(boxes: dict[str, Box]) -> Box:
    return boxes[ADDRESS]


@pytest.fixture
def mail(workspace_demo: Demo, boxes: dict[str, Box], home: Path,
         tmp_path: Path) -> TestClient:
    workspace_demo._mail = MailAccounts(  # type: ignore[attr-defined]
        home, workspace_demo.workspace_registry(), lambda fallback, account: FileVault(fallback),
        thunderbird=tmp_path / "Thunderbird")
    workspace_demo._run = read_as("a", "m.eml")  # type: ignore[method-assign]
    return TestClient(create_app(workspace_demo), base_url=BASE)


def connect(mail: TestClient, address: str = ADDRESS, **headers: str) -> Any:
    """`address`'s account connected from Thunderbird: the answer, as it came."""
    directory = next(a["directory"] for a in mail.get("/v1/mail/thunderbird").json()
                     if a["address"] == address)
    return mail.post("/v1/mail/thunderbird", json={"directory": directory}, headers=headers)


def _counted(mail: TestClient, made: dict[str, Any]) -> dict[str, Any]:
    """The account `made` once its count is done."""
    def now() -> dict[str, Any]:
        return dict(next(a for a in mail.get("/v1/mail/accounts").json()
                         if a["id"] == made["id"]))
    assert until(lambda: now()["state"] != "counting")
    return now()


def _connected(mail: TestClient, address: str = ADDRESS) -> dict[str, Any]:
    """An account connected, once its count is done."""
    return _counted(mail, connect(mail, address).json())


def _kept(demo: Demo, account: str) -> list[str]:
    """The Message-IDs of the messages read into the account's store."""
    return sorted(next(line for line in p.read_text().splitlines()
                       if line.startswith("Message-ID"))
                  for p in demo.mail_accounts().messages(account).glob("*.eml"))


def _done(mail: TestClient, job: dict[str, Any], state: str = "done") -> bool:
    return until(lambda: mail.get(f"/v1/jobs/{job['id']}").json()["state"] == state)


def _read(mail: TestClient, account: dict[str, Any], since: str | None = None) -> None:
    job = mail.post(f"/v1/mail/accounts/{account['id']}/read", json={"since": since})
    assert job.status_code == 202, job.text
    assert _done(mail, job.json()), mail.get(f"/v1/jobs/{job.json()['id']}").json()


def test_connecting_makes_a_mail_workspace_and_counts_without_reading(
    mail: TestClient, workspace_demo: Demo
) -> None:
    made = connect(mail)

    assert made.status_code == 200
    assert made.json()["state"] == "counting" and made.json()["count"] is None
    account = _counted(mail, made.json())
    assert account["state"] == "counted" and account["count"]["messages"] == 2
    assert account["count"]["oldest"] == "2025-01-05"
    workspaces = mail.get("/v1/workspaces").json()
    assert {"id": account["workspace"], "name": ADDRESS, "mcp": False, "kind": "mail",
            "account": account["id"]} in workspaces["items"]
    assert workspaces["active"] == FIRST  # made, not opened
    assert _kept(workspace_demo, account["id"]) == []
    assert mail.get("/v1/mail/accounts").json() == [account]


def test_a_small_mailbox_is_read_at_once(
    mail: TestClient, monkeypatch: pytest.MonkeyPatch
) -> None:
    from graphme.server import mail_accounts
    monkeypatch.setattr(mail_accounts, "ASK_ABOVE_MESSAGES", 2)

    account = _connected(mail)

    assert until(lambda: mail.get("/v1/mail/accounts").json()[0]["state"] == "current")
    assert mail.get("/v1/workspaces").json()["active"] == account["workspace"]


def test_a_mailbox_with_many_attachments_is_asked_about(
    mail: TestClient, box: Box, monkeypatch: pytest.MonkeyPatch
) -> None:
    from graphme.server import mail_accounts
    monkeypatch.setattr(mail_accounts, "ASK_ABOVE_ATTACHMENTS", 0)
    with_file = EmailMessage()
    with_file["Message-ID"] = "<file@invented.test>"
    with_file["Date"] = "Mon, 02 Mar 2026 09:00:00 +0000"
    with_file.set_content("첨부합니다.")
    with_file.add_attachment(b"invented", maintype="application", subtype="pdf",
                             filename="견적.pdf")
    box.add(with_file.as_bytes())
    monkeypatch.setattr(mail_accounts, "ASK_ABOVE_MESSAGES", 3)

    account = _connected(mail)

    assert account["state"] == "counted"
    assert mail.get("/v1/workspaces").json()["active"] == FIRST


def test_reading_since_a_date_reads_nothing_older(mail: TestClient, workspace_demo: Demo) -> None:
    account = _connected(mail)

    _read(mail, account, "2026-01-01")

    assert _kept(workspace_demo, account["id"]) == ["Message-ID: <new@invented.test>"]


def test_a_read_cancelled_half_way_leaves_the_account_to_read_on(
    mail: TestClient, box: Box, workspace_demo: Demo, monkeypatch: pytest.MonkeyPatch
) -> None:
    box.add(_raw("third", date(2026, 4, 1)))
    account = _connected(mail)
    put: list[str] = []
    real: Callable[..., Path | None] = MailStore.put

    def putting(store: MailStore, raw: bytes, **where: Any) -> Path | None:
        put.append(raw.split(b"<")[-1].split(b"@")[0].decode())
        kept = real(store, raw, **where)
        if put == ["third"]:
            workspace_demo.cancel_build()  # the user's Cancel, after one message came
        return kept

    monkeypatch.setattr(MailStore, "put", putting)
    job = mail.post(f"/v1/mail/accounts/{account['id']}/read", json={"since": None}).json()
    assert _done(mail, job, "cancelled")

    accounts = workspace_demo.mail_accounts()
    kept = accounts.get(account["id"])
    assert kept["state"] == "counted" and kept["error"] is None  # not left "reading"
    assert put == ["third"] and len(accounts.store(account["id"]).state("INBOX").uids) == 1
    put.clear()
    _read(mail, account)
    assert put == ["new", "old"]  # on from where it stopped, nothing read twice
    assert accounts.get(account["id"])["state"] == "current"
    assert len(_kept(workspace_demo, account["id"])) == 3


def test_reading_since_a_date_then_earlier(mail: TestClient, home: Path) -> None:
    account = _connected(mail)
    messages = home / "workspaces" / account["workspace"] / "mail" / "messages"

    _read(mail, account, "2026-01-01")

    assert mail.get("/v1/workspaces").json()["active"] == account["workspace"]
    assert len(list(messages.glob("*.eml"))) == 1
    kept = mail.get("/v1/mail/accounts").json()[0]
    assert kept["state"] == "current" and kept["read_since"] == "2026-01-01"

    second = mail.post(f"/v1/mail/accounts/{account['id']}/earlier")
    assert second.status_code == 202, second.text
    assert _done(mail, second.json())
    assert len(list(messages.glob("*.eml"))) == 2
    assert mail.get("/v1/mail/accounts").json()[0]["read_since"] is None


def test_a_mailbox_gone_from_thunderbird_says_so_in_the_account_and_the_job(
    mail: TestClient, box: Box
) -> None:
    account = _connected(mail)
    shutil.rmtree(box.directory)

    job = mail.post(f"/v1/mail/accounts/{account['id']}/read", json={"since": None}).json()

    assert _done(mail, job, "error")
    kept = mail.get("/v1/mail/accounts").json()[0]
    assert kept["state"] == "error" and "connect it again" in kept["error"]


def test_a_mail_workspace_follows_its_mailbox_alone(mail: TestClient, tmp_path: Path) -> None:
    """Nothing is added or taken out by hand: the mailbox says what is in the graph."""
    account = _connected(mail)
    _read(mail, account)
    folder = tmp_path / "docs"
    folder.mkdir()

    answers = [
        mail.post("/v1/jobs/build", json={"folder": str(folder)}),
        mail.post("/v1/files", files={"file": ("a.pdf", b"x")}),
        mail.post("/v1/cloud/box/build"),
        mail.get("/v1/drives/onedrive/folders"),
        mail.delete("/v1/documents/doc-invented"),
        mail.post("/v1/graph/reset", json={"confirm": True}),
    ]

    assert [a.status_code for a in answers] == [409] * 6
    assert all("its own mailbox only" in a.json()["detail"] for a in answers)


def test_disconnecting_forgets_the_account_and_offers_the_workspace(
    mail: TestClient, home: Path
) -> None:
    first = _connected(mail)
    second = connect(mail, OTHER).json()
    mail.post(f"/v1/mail/accounts/{first['id']}/read", json={"since": None})  # opens it
    assert until(lambda: mail.get("/v1/workspaces").json()["active"] == first["workspace"])
    assert until(lambda: mail.get("/v1/jobs").json()[0]["state"] == "done")

    open_one = mail.delete(f"/v1/mail/accounts/{first['id']}?workspace=delete")
    deleted = mail.delete(f"/v1/mail/accounts/{second['id']}?workspace=delete")
    kept = mail.delete(f"/v1/mail/accounts/{first['id']}?workspace=keep")

    assert open_one.status_code == 409  # open: nothing forgotten
    assert deleted.status_code == 200
    assert kept.json() == []
    items = {i["id"]: i for i in mail.get("/v1/workspaces").json()["items"]}
    assert second["workspace"] not in items
    assert not (home / "workspaces" / second["workspace"]).exists()
    assert items[first["workspace"]]["kind"] == "documents"
    assert not any(a["connected"] for a in mail.get("/v1/mail/thunderbird").json())


def test_a_workspace_kept_on_disconnecting_keeps_its_messages_to_open(
    mail: TestClient, home: Path
) -> None:
    # Its graph names each message by its file: the files go with the account only when the
    # workspace goes too, or a kept message's original no longer opens.
    account = _connected(mail)
    mail.post(f"/v1/mail/accounts/{account['id']}/read", json={"since": None})
    assert until(lambda: mail.get("/v1/jobs").json()[0]["state"] == "done")
    mail.post("/v1/workspaces/default/open", headers={"origin": BASE})
    messages = home / "workspaces" / account["workspace"] / "mail" / "messages"
    held = sorted(p.name for p in messages.glob("*.eml"))

    mail.delete(f"/v1/mail/accounts/{account['id']}?workspace=keep")

    assert len(held) == 2 and sorted(p.name for p in messages.glob("*.eml")) == held
    assert mail.get("/v1/mail/accounts").json() == []


def test_workspaces_written_before_kind_read_as_documents(home: Path) -> None:
    home.mkdir()
    (home / "workspaces.json").write_text(json.dumps({
        "active": "w1", "items": [{"id": "w1", "name": "Old", "mcp": True}]}), encoding="utf-8")

    item = Workspaces(home).item("w1")

    assert item["kind"] == "documents" and item["account"] is None


def test_another_sites_page_cannot_connect(mail: TestClient) -> None:
    refused = connect(mail, origin="https://elsewhere.invented")

    assert refused.status_code == 403
    assert mail.get("/v1/mail/accounts").json() == []


def _running(demo: Demo) -> None:
    """A build under way, as the jobs record it."""
    demo.build = CorpusBuild(id="running", state="reading")


def test_deleting_a_mail_workspace_the_generic_way_forgets_its_account(
    mail: TestClient
) -> None:
    account = _connected(mail)

    deleted = mail.delete(f"/v1/workspaces/{account['workspace']}")

    assert deleted.status_code == 200
    assert mail.get("/v1/mail/accounts").json() == []


def test_disconnecting_an_account_whose_workspace_is_already_gone_still_forgets_it(
    mail: TestClient, workspace_demo: Demo
) -> None:
    account = _connected(mail)
    workspace_demo.workspace_registry().delete(account["workspace"])  # not through the app

    gone = mail.delete(f"/v1/mail/accounts/{account['id']}?workspace=delete")

    assert gone.status_code == 200 and gone.json() == []


def test_a_read_refused_because_a_build_runs_leaves_the_account_as_it_was(
    mail: TestClient, workspace_demo: Demo
) -> None:
    account = _connected(mail)
    mail.post(f"/v1/workspaces/{account['workspace']}/open")
    _running(workspace_demo)

    refused = mail.post(f"/v1/mail/accounts/{account['id']}/read", json={"since": "2026-01-01"})

    assert refused.status_code == 409
    assert mail.get("/v1/mail/accounts").json() == [account]


def test_a_failure_of_any_kind_is_kept_in_the_account(
    mail: TestClient, workspace_demo: Demo, box: Box, monkeypatch: pytest.MonkeyPatch
) -> None:
    account = _connected(mail)
    mail.post(f"/v1/mail/accounts/{account['id']}/read", json={"since": None})
    assert until(lambda: mail.get("/v1/mail/accounts").json()[0]["state"] == "current")
    box.add(_raw("later", date(2026, 4, 1)))

    def full(*_: object, **__: object) -> None:
        raise RuntimeError("no space left on device")

    monkeypatch.setattr(MailStore, "put", full)
    with pytest.raises(RuntimeError):
        workspace_demo.mail_accounts().sync(account["id"])

    kept = mail.get("/v1/mail/accounts").json()[0]
    assert kept["state"] == "error" and "no space left" in kept["error"]


def test_an_account_is_not_disconnected_while_its_workspace_builds(
    mail: TestClient, workspace_demo: Demo
) -> None:
    account = _connected(mail)
    mail.post(f"/v1/workspaces/{account['workspace']}/open")
    _running(workspace_demo)

    refused = mail.delete(f"/v1/mail/accounts/{account['id']}?workspace=keep")

    assert refused.status_code == 409
    assert [a["id"] for a in mail.get("/v1/mail/accounts").json()] == [account["id"]]


def test_an_account_connected_before_thunderbird_asks_to_be_connected_again(
    mail: TestClient, workspace_demo: Demo, home: Path
) -> None:
    spaces = workspace_demo.workspace_registry()
    old = []
    for account, kind, host in [("old-imap", "imap", "imap.invented.test"),
                                ("old-gmail", "gmail", "gmail.invented.test")]:
        workspace = spaces.create(f"{account}@invented.test", kind="mail",
                                  account=account)["id"]
        old.append({"id": account, "kind": kind, "host": host, "port": 993,
                    "address": f"{account}@invented.test", "workspace": workspace,
                    "state": "current", "count": {"messages": 1, "attachments": 0,
                                                  "attachment_bytes": 0, "oldest": None},
                    "read_since": None, "last_checked": None, "error": None,
                    "mode": "on_change", "at": None})
    (home / "mail_accounts.json").write_text(json.dumps({"accounts": old}), encoding="utf-8")
    password = home / ".graphme" / "mail" / "old-imap"
    FileVault(password).put("invented-app-password")
    accounts = workspace_demo.mail_accounts()

    with pytest.raises(MailRefused):
        accounts.count("old-imap")
    workspace_demo.mail_sync.tick()  # the agent's pass: the Gmail one fails the same way

    listed = {a["id"]: a for a in mail.get("/v1/mail/accounts").json()}
    for account in ("old-imap", "old-gmail"):
        assert listed[account]["state"] == "error"
        assert "connect it again through Thunderbird" in listed[account]["error"]
    gone = mail.delete("/v1/mail/accounts/old-imap?workspace=delete")
    assert gone.status_code == 200 and [a["id"] for a in gone.json()] == ["old-gmail"]
    assert not password.exists()  # its old password is cleared too
