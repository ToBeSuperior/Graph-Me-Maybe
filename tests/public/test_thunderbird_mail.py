"""Mail read from the Thunderbird on this machine: its accounts found from the profile's
`prefs.js`, each folder's mbox read into a `MailStore` with no sign-in of the app's own.
Trash, junk and drafts are left out, a message Thunderbird has deleted but not yet compacted
away is not read, and one message kept in two folders is kept once. An invented profile."""
from __future__ import annotations

import os
import threading
from datetime import date
from pathlib import Path

import pytest

from graphme.adapters.sources.mail_store import MailRefused, MailStore
from graphme.adapters.sources.thunderbird_mail import ThunderbirdMailbox, thunderbird_accounts

_DAYS = {1: "Thu, 01 Jan 2026", 2: "Wed, 02 Sep 2026", 3: "Sat, 03 Oct 2026",
         4: "Sun, 04 Oct 2026", 5: "Mon, 05 Oct 2026"}


def _message(n: int, *, status: str = "0001", attachment: bytes | None = None) -> str:
    head = (f"X-Mozilla-Status: {status}\nMessage-ID: <t{n}@invented.test>\n"
            f"From: lee@invented.test\nTo: kim@invented.test\nSubject: Invented {n}\n"
            f"Date: {_DAYS[n]} 09:00:00 +0900\n")
    if attachment is None:
        return head + f"Content-Type: text/plain\n\nBody {n}.\n"
    return (head + 'Content-Type: multipart/mixed; boundary="b"\n\n--b\n'
            f"Content-Type: text/plain\n\nBody {n}.\n--b\n"
            'Content-Type: application/octet-stream\nContent-Disposition: attachment; '
            f'filename="part{n}.bin"\nContent-Transfer-Encoding: 7bit\n\n'
            f"{attachment.decode()}\n--b--\n")


def _mbox(path: Path, *messages: str) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text("".join(f"From - Mon Oct 05 09:00:00 2026\n{m}\n" for m in messages))


def profile(root: Path) -> Path:
    """A Thunderbird home holding one profile: an IMAP account and Local Folders."""
    root.mkdir(parents=True, exist_ok=True)
    (root / "profiles.ini").write_text(
        "[Profile0]\nName=default-release\nIsRelative=1\nPath=Profiles/ab12.default-release\n")
    prof = root / "Profiles" / "ab12.default-release"
    prof.mkdir(parents=True)
    (prof / "prefs.js").write_text("\n".join([
        'user_pref("mail.account.account1.identities", "id1");',
        'user_pref("mail.account.account1.server", "server1");',
        'user_pref("mail.account.account2.server", "server2");',
        'user_pref("mail.identity.id1.useremail", "kim@invented.test");',
        'user_pref("mail.server.server1.directory-rel", "[ProfD]ImapMail/imap.invented.test");',
        'user_pref("mail.server.server1.type", "imap");',
        'user_pref("mail.server.server1.userName", "kim");',
        'user_pref("mail.server.server2.directory-rel", "[ProfD]Mail/Local Folders");',
        'user_pref("mail.server.server2.type", "none");']))
    box = prof / "ImapMail" / "imap.invented.test"
    _mbox(box / "INBOX", _message(1), _message(4, attachment=b"x" * 40),
          _message(5, status="0009"))  # 5: deleted, not compacted away yet
    _mbox(box / "Sent", _message(2))
    _mbox(box / "Trash", _message(3))
    _mbox(box / "[Gmail].sbd" / "All Mail", _message(1), _message(2))
    for name in ("INBOX", "Sent", "Trash"):
        (box / f"{name}.msf").write_text("// mork")
    _mbox(prof / "Mail" / "Local Folders" / "Inbox", _message(3))
    return box


@pytest.fixture
def box(tmp_path: Path) -> Path:
    return profile(tmp_path / "Thunderbird")


def _subjects(store: MailStore) -> list[str]:
    return sorted(p.read_text().split("Subject: ")[1].split("\n")[0]
                  for p in (store.root / "messages").glob("*.eml"))


def test_the_accounts_are_found_and_local_folders_are_not_one(tmp_path: Path, box: Path) -> None:
    [found] = thunderbird_accounts(tmp_path / "Thunderbird")

    assert found.address == "kim@invented.test"
    assert found.directory == box


def test_no_thunderbird_finds_nothing(tmp_path: Path) -> None:
    assert thunderbird_accounts(tmp_path / "none") == []


def test_reading_takes_every_folder_but_trash_once_each(tmp_path: Path, box: Path) -> None:
    store = MailStore(tmp_path / "store")

    result = ThunderbirdMailbox(box).sync(store)

    assert _subjects(store) == ["Invented 1", "Invented 2", "Invented 4"]
    assert len(result.added) == 3 and result.removed == []


def test_since_leaves_older_mail_unread(tmp_path: Path, box: Path) -> None:
    store = MailStore(tmp_path / "store")

    ThunderbirdMailbox(box).sync(store, since=date(2026, 9, 1))

    assert _subjects(store) == ["Invented 2", "Invented 4"]


def test_reading_earlier_mail_reads_a_folder_again(tmp_path: Path, box: Path) -> None:
    store = MailStore(tmp_path / "store")
    mailbox = ThunderbirdMailbox(box)
    mailbox.sync(store, since=date(2026, 9, 1))
    mailbox.sync(store, since=date(2026, 9, 1))  # nothing changed: nothing read

    assert [p.name.split(".")[0] for p in mailbox.sync(store).added] == ["Invented 1"]


def test_a_message_deleted_in_thunderbird_goes(tmp_path: Path, box: Path) -> None:
    store = MailStore(tmp_path / "store")
    mailbox = ThunderbirdMailbox(box)
    mailbox.sync(store)

    _mbox(box / "INBOX", _message(1), _message(4, status="0009", attachment=b"x" * 40))
    result = mailbox.sync(store)

    assert _subjects(store) == ["Invented 1", "Invented 2"]
    assert len(result.removed) == 1 and result.added == []


def test_a_folder_unchanged_on_disk_is_not_read_again(tmp_path: Path, box: Path) -> None:
    store = MailStore(tmp_path / "store")
    mailbox = ThunderbirdMailbox(box)
    mailbox.sync(store)
    inbox = box / "INBOX"
    seen = inbox.stat()
    inbox.write_bytes(b"\0" * seen.st_size)  # unreadable, but same size and time
    os.utime(inbox, ns=(seen.st_atime_ns, seen.st_mtime_ns))

    assert mailbox.sync(store).removed == []
    assert _subjects(store) == ["Invented 1", "Invented 2", "Invented 4"]


def test_counting_reads_nothing(tmp_path: Path, box: Path) -> None:
    seen: list[int] = []

    counted = ThunderbirdMailbox(box).count(seen=seen.append)

    assert (counted.messages, counted.attachments, counted.oldest) == (3, 1, date(2026, 1, 1))
    assert counted.attachment_bytes is not None and counted.attachment_bytes >= 40
    assert not (tmp_path / "store").exists()


def test_a_stopped_reading_reads_on_later(tmp_path: Path, box: Path) -> None:
    store = MailStore(tmp_path / "store")
    stop = threading.Event()
    stop.set()
    mailbox = ThunderbirdMailbox(box)

    assert mailbox.sync(store, stop=stop).added == []
    assert len(mailbox.sync(store).added) == 3


def test_an_account_gone_from_thunderbird_is_refused(tmp_path: Path) -> None:
    with pytest.raises(MailRefused):
        ThunderbirdMailbox(tmp_path / "gone").check()
