import io
import json
import os
import stat
import subprocess
import sys
import tarfile
import time
from hashlib import sha256

import pytest

from graphme.adapters import subscription
from graphme.adapters.local_models import ServerBuild
from graphme.adapters.subscription import Gateway, cliproxy_build


class Child:
    pid = 4242

    def poll(self):
        return None

    def terminate(self):
        pass

    def wait(self, timeout=None):
        pass


def make(root, **kw):
    spawned = []

    def popen(args, **options):
        spawned.append(args)
        return Child()

    gateway = Gateway(root, popen=popen, healthy=lambda port, key: True,
                      stop_pid=kw.pop("stop_pid", lambda pid: None),
                      image=kw.pop("image", lambda pid: "cli-proxy-api"), platform="linux", **kw)
    return gateway, spawned


def installed(root):
    (root / "bin").mkdir(parents=True)
    (root / "bin" / "cli-proxy-api").write_bytes(b"x")


def test_a_wrong_digest_is_refused_and_nothing_is_kept(tmp_path):
    def fetch(url, target, progress):
        target.write_bytes(b"invented")

    gateway = Gateway(tmp_path / "sub", fetch=fetch, platform="linux",
                      build=ServerBuild(url="https://x.invalid/a.tar.gz", sha256="0" * 64))
    with pytest.raises(RuntimeError, match="checksum"):
        gateway.install()
    assert not gateway.installed()


def test_install_takes_the_program_by_name_or_names_the_archive(tmp_path):
    def archive_of(*names):
        buffer = io.BytesIO()
        with tarfile.open(fileobj=buffer, mode="w:gz") as tarred:
            for name in names:
                info = tarfile.TarInfo(name)
                info.size = 3
                tarred.addfile(info, io.BytesIO(b"abc"))
        return buffer.getvalue()

    for names, ok in ((("README.md", "cli-proxy-api"), True), (("README.md",), False)):
        data = archive_of(*names)
        gateway = Gateway(tmp_path / str(ok), platform="linux",
                          fetch=lambda url, target, progress, d=data: target.write_bytes(d),
                          build=ServerBuild(url="https://x.invalid/a.tar.gz",
                                            sha256=sha256(data).hexdigest()))
        if ok:
            gateway.install()
            assert gateway.installed()
        else:
            with pytest.raises(RuntimeError, match="a.tar.gz"):
                gateway.install()


def test_every_platform_has_a_pinned_build():
    for platform in ("darwin", "linux", "win32"):
        for machine in ("arm64", "x86_64"):
            assert cliproxy_build(platform, machine).url.endswith(("tar.gz", "zip"))


def test_the_child_listens_on_loopback_with_a_key_and_no_management(tmp_path):
    root = tmp_path / "sub"
    installed(root)
    gateway, spawned = make(root)
    url, key = gateway.serve()
    config = json.loads((root / "config.yaml").read_text(encoding="utf-8"))
    assert config["server"]["host"] == "127.0.0.1"
    assert config["management"]["secret-key"] == ""
    assert config["management"]["disable-control-panel"] is True
    assert config["access"]["api-keys"] == [key] and len(key) == 32
    assert url == f"http://127.0.0.1:{config['server']['port']}/v1"
    assert gateway.serve() == (url, key) and len(spawned) == 1


def test_the_key_is_kept_across_starts(tmp_path):
    root = tmp_path / "sub"
    installed(root)
    first, _ = make(root)
    key = first.serve()[1]
    first.stop()
    second, _ = make(root)
    assert second.serve()[1] == key


def test_a_home_with_spaces_and_hangul_works(tmp_path):
    root = tmp_path / "내 앱 home" / "subscription"
    installed(root)
    gateway, spawned = make(root)
    gateway.serve()
    config = json.loads((root / "config.yaml").read_text(encoding="utf-8"))
    assert config["oauth"]["auth-dir"] == str(root / "auth")
    assert spawned[0][-1] == str(root / "config.yaml")


def test_a_child_left_by_an_earlier_run_is_stopped_first(tmp_path):
    root = tmp_path / "sub"
    installed(root)
    (root / "child.pid").write_text("777", encoding="utf-8")
    ended = []
    gateway, _ = make(root, stop_pid=ended.append)
    gateway.serve()
    assert ended == [777]
    assert (root / "child.pid").read_text(encoding="utf-8") == "4242"


def test_a_recorded_pid_that_is_not_our_program_is_not_killed(tmp_path):
    root = tmp_path / "sub"
    installed(root)
    (root / "child.pid").write_text("777", encoding="utf-8")
    ended = []
    gateway, _ = make(root, stop_pid=ended.append, image=lambda pid: "python.exe")
    gateway.serve()
    assert ended == []


@pytest.mark.parametrize("exits", [True, False])
def test_a_failed_start_leaves_no_pid_behind(tmp_path, monkeypatch, exits):
    root = tmp_path / "sub"
    installed(root)
    monkeypatch.setattr(subscription, "WAIT_SECONDS", 1)
    monkeypatch.setattr(subscription.time, "sleep", lambda s: None)

    class Dying(Child):
        def poll(self):
            return 1 if exits else None

    gateway = Gateway(root, popen=lambda args, **o: Dying(), healthy=lambda p, k: False,
                      image=lambda pid: "cli-proxy-api", platform="linux")
    with pytest.raises(RuntimeError):
        gateway.serve()
    assert not (root / "child.pid").exists()


@pytest.mark.skipif(os.name == "nt", reason="POSIX modes")
def test_the_key_and_the_accounts_are_private(tmp_path):
    root = tmp_path / "sub"
    installed(root)
    gateway, _ = make(root)
    gateway.serve()
    assert stat.S_IMODE((root / "config.yaml").stat().st_mode) == 0o600
    assert stat.S_IMODE((root / "auth").stat().st_mode) == 0o700


def test_accounts_name_their_kind_and_never_their_content(tmp_path):
    root = tmp_path / "sub"
    (root / "auth").mkdir(parents=True)
    (root / "auth" / "claude-a@example.invalid.json").write_text("secret", encoding="utf-8")
    (root / "auth" / "codex-b@example.invalid.json").write_text("secret", encoding="utf-8")
    (root / "auth" / "notes.json").write_text("secret", encoding="utf-8")
    gateway, _ = make(root)
    assert gateway.accounts() == [
        {"name": "claude-a@example.invalid", "kind": "claude"},
        {"name": "codex-b@example.invalid", "kind": "chatgpt"}]


def test_sign_out_takes_only_a_listed_account(tmp_path):
    root = tmp_path / "sub"
    (root / "auth").mkdir(parents=True)
    (root / "auth" / "claude-a@example.invalid.json").write_text("s", encoding="utf-8")
    (root / "x.json").write_text("s", encoding="utf-8")
    gateway, _ = make(root)
    with pytest.raises(LookupError):
        gateway.sign_out("../x")
    assert (root / "x.json").exists()
    gateway.sign_out("claude-a@example.invalid")
    assert gateway.accounts() == []


# Sign-in ------------------------------------------------------------------------------------

LOGIN = '''
import sys, time
mode = sys.argv[1]
if mode == "url":
    print("Visit the following URL to continue authentication:", flush=True)
    print("https://sign-in.example.invalid/x", flush=True)
    print("token=invented-secret", flush=True)
    time.sleep(30)
elif mode == "exit":
    print("[error] invented failure", flush=True)
'''


def signer(tmp_path, mode):
    """A Gateway whose login program is a script printing as `mode` says."""
    script = tmp_path / "login.py"
    script.write_text(LOGIN, encoding="utf-8")
    root = tmp_path / "sub"
    installed(root)

    def popen(args, **options):
        return subprocess.Popen([sys.executable, str(script), mode], **options)

    return Gateway(root, popen=popen, platform="linux")


def test_sign_in_returns_the_url_the_login_prints(tmp_path):
    gateway = signer(tmp_path, "url")
    try:
        assert gateway.sign_in("claude") == "https://sign-in.example.invalid/x"
        assert gateway.signing_in() == "claude"
    finally:
        gateway._login.kill()


def test_a_second_sign_in_waits_for_the_first(tmp_path):
    gateway = signer(tmp_path, "url")
    try:
        gateway.sign_in("claude")
        with pytest.raises(RuntimeError, match="already under way"):
            gateway.sign_in("gemini")
    finally:
        gateway._login.kill()


def test_a_sign_in_left_open_ends_after_its_time(tmp_path):
    gateway = signer(tmp_path, "url")
    gateway.sign_in("chatgpt", timeout=0.5)
    assert gateway.signing_in() == "chatgpt"
    time.sleep(1.5)
    assert gateway.signing_in() is None


def test_a_taken_callback_port_is_said(tmp_path):
    gateway = signer(tmp_path, "exit")
    with pytest.raises(RuntimeError, match="port 1455 is in use") as caught:
        gateway.sign_in("chatgpt")
    assert "invented failure" not in str(caught.value)
    assert gateway.signing_in() is None


def test_a_late_exit_without_a_url_is_a_start_failure(tmp_path, monkeypatch):
    monkeypatch.setattr(subscription, "PORT_EXIT_SECONDS", 0)
    gateway = signer(tmp_path, "exit")
    with pytest.raises(RuntimeError, match="could not start") as caught:
        gateway.sign_in("claude")
    assert "invented failure" not in str(caught.value)


def test_an_unknown_kind_is_refused(tmp_path):
    with pytest.raises(LookupError):
        signer(tmp_path, "url").sign_in("nobody")


def test_sign_in_needs_the_program(tmp_path):
    with pytest.raises(RuntimeError, match="not installed"):
        Gateway(tmp_path / "sub", platform="linux").sign_in("claude")


def test_running_address_starts_nothing(tmp_path):
    gateway, spawned = make(tmp_path / "sub")
    installed(tmp_path / "sub")

    assert gateway.running_address() is None and spawned == []
    url, key = gateway.serve()
    assert gateway.running_address() == (url, key)


def test_stopping_the_app_ends_a_sign_in_under_way(tmp_path):
    gateway = signer(tmp_path, "url")
    gateway.sign_in("claude")
    login = gateway._login
    try:
        gateway.stop()
        assert login.poll() is not None
        assert gateway.signing_in() is None
    finally:
        login.kill()


def test_removing_ends_a_sign_in_before_deleting(tmp_path):
    gateway = signer(tmp_path, "url")
    gateway.sign_in("claude")
    login = gateway._login
    try:
        gateway.remove()
        assert login.poll() is not None
        assert not gateway.root.exists()
    finally:
        login.kill()


@pytest.mark.skipif(os.name == "nt", reason="POSIX modes")
def test_the_accounts_folder_is_private_from_the_first_sign_in(tmp_path):
    gateway = signer(tmp_path, "url")
    try:
        gateway.sign_in("claude")
        assert stat.S_IMODE((gateway.root / "auth").stat().st_mode) == 0o700
    finally:
        gateway._login.kill()


def test_the_running_address_is_read_while_the_child_starts(tmp_path):
    import threading

    root = tmp_path / "sub"
    installed(root)
    starting, release = threading.Event(), threading.Event()

    def healthy(port, key):
        starting.set()
        return release.wait(5)

    gateway = Gateway(root, popen=lambda args, **o: Child(), healthy=healthy,
                      image=lambda pid: "", platform="linux")
    threading.Thread(target=gateway.serve, daemon=True).start()
    assert starting.wait(5)
    read = []
    reader = threading.Thread(target=lambda: read.append(gateway.running_address()), daemon=True)
    reader.start()
    reader.join(1)
    release.set()
    assert read == [None]


def test_the_models_are_asked_of_the_running_child_only(tmp_path, monkeypatch):
    root = tmp_path / "sub"
    installed(root)
    gateway, spawned = make(root)
    with pytest.raises(LookupError):
        gateway.models(1)
    url, key = gateway.serve()
    asked = []

    def urlopen(request, timeout):
        asked.append((request.full_url, request.headers["Authorization"], timeout))
        return io.BytesIO(json.dumps({"data": [{"id": "m-one"}, {"id": "m-two"}]}).encode())

    monkeypatch.setattr(subscription.urllib.request, "urlopen", urlopen)
    assert gateway.models(3) == ["m-one", "m-two"]
    assert asked == [(f"{url}/models", f"Bearer {key}", 3)]
